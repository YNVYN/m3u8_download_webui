"""任务引擎：调用 N_m3u8DL-RE、解析进度、管理队列与产物。"""
from __future__ import annotations

import asyncio
import json
import os
import platform
import re
import shutil
import signal
import sys
import time
import uuid
from collections import deque
from typing import Any, Optional

from . import config as config_mod
from . import playlist
from .config import EngineBinMissing
from .proxy_bridge import Socks5Bridge

IS_WINDOWS = platform.system().lower().startswith("win")

STATUS_QUEUED = "queued"
STATUS_RUNNING = "running"
STATUS_PAUSED = "paused"
STATUS_DONE = "completed"
STATUS_FAILED = "failed"
STATUS_CANCELED = "canceled"

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
PCT_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%")
SPEED_RE = re.compile(r"([\d.]+)\s*([KMG]B)\s*ps\b|([\d.]+)\s*([KMG]B)/s", re.I)
SIZE_RE = re.compile(r"([\d.]+)\s*([KMG]B)\b", re.I)
SIZE_PAIR_RE = re.compile(r"([\d.]+)\s*([KMG]B)\s*/\s*([\d.]+)\s*([KMG]B)", re.I)
SEG_RE = re.compile(r"(\d+)\s*/\s*(\d+)\s+\d{1,3}(?:\.\d+)?\s*%")
PROGRESS_RE = re.compile(r"\d{1,3}(?:\.\d+)?\s*%|--{3,}")
DASH_SPLIT_RE = re.compile(r"-{6,}")
TS_SPLIT_RE = re.compile(r"(?=\d{2}:\d{2}:\d{2}\.\d{3}\s+(?:INFO|WARN|ERROR|DEBUG|TRACE)\s*:)")
TS_PREFIX_RE = re.compile(r"^\d{2}:\d{2}:\d{2}\.\d{3}\s+(?:INFO|WARN|ERROR|DEBUG|TRACE)\s*:")
PARTIAL_TS_RE = re.compile(r"\d{1,2}:\d{2}(?::\d{2}(?:\.\d{1,3})?)?$")
FATAL_RE = re.compile(r"^\d{2}:\d{2}:\d{2}\.\d{3}\s+ERROR\s*:|Mux failed|Download failed|Failed to", re.I)

UNIT = {"KB": 1024, "MB": 1024**2, "GB": 1024**3}


def now() -> float:
    return time.time()


class EngineError(Exception):
    pass


def sanitize_name(name: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", name or "").strip(" .")
    name = re.sub(r"\s+", " ", name)
    return name[:120] or f"video_{int(time.time())}"


def human_bytes(n: Optional[float]) -> str:
    if not n:
        return "0 B"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TB"


class TaskManager:
    def __init__(self) -> None:
        self.tasks: dict[str, dict] = {}
        self.logs: dict[str, deque[str]] = {}
        self.procs: dict[str, asyncio.subprocess.Process] = {}
        self.runners: dict[str, asyncio.Task] = {}
        self.subscribers: set[asyncio.Queue] = set()
        self._stop_flags: dict[str, str] = {}
        self._speed_samples: dict[str, list[tuple[float, float]]] = {}
        self._lock = asyncio.Lock()
        self._save_dirty = False
        self._saver_task: Optional[asyncio.Task] = None
        self.semaphore = asyncio.Semaphore(config_mod.load_config().max_concurrent)

    # ---------- 持久化 ----------
    @property
    def db_path(self) -> str:
        return os.path.join(config_mod.DATA_DIR, "tasks.json")

    def load(self) -> None:
        try:
            with open(self.db_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            for task in data.get("tasks", []):
                if task.get("status") in (STATUS_RUNNING, STATUS_QUEUED):
                    # 容器重启：把中断的任务挂成"已暂停"，可一键续传
                    task["status"] = STATUS_PAUSED
                    task["stage"] = "已中断，可续传"
                self.tasks[task["id"]] = task
        except FileNotFoundError:
            pass
        except Exception:
            pass

    async def _save_loop(self) -> None:
        while True:
            await asyncio.sleep(1.5)
            if self._save_dirty:
                self._save_dirty = False
                await self._flush()

    async def _flush(self) -> None:
        os.makedirs(config_mod.DATA_DIR, exist_ok=True)
        payload = {"tasks": list(self.tasks.values())}
        tmp = self.db_path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False)
            os.replace(tmp, self.db_path)
        except Exception:
            pass

    def mark_dirty(self) -> None:
        self._save_dirty = True

    async def startup(self) -> None:
        self.load()
        self._saver_task = asyncio.create_task(self._save_loop())

    async def shutdown(self) -> None:
        for task_id, proc in list(self.procs.items()):
            self._stop_flags[task_id] = STATUS_PAUSED
            await self._terminate(proc)
        if self._saver_task:
            self._saver_task.cancel()
        await self._flush()

    # ---------- 事件 ----------
    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=500)
        self.subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self.subscribers.discard(q)

    def emit(self, event: dict) -> None:
        for q in list(self.subscribers):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass

    def public_task(self, task: dict) -> dict:
        out = {k: v for k, v in task.items() if not k.startswith("_") and k != "log"}
        out["downloaded_human"] = human_bytes(task.get("downloaded"))
        out["total_human"] = human_bytes(task.get("total"))
        out["speed_human"] = human_bytes(task.get("speed")) + "/s" if task.get("speed") else ""
        return out

    def list_tasks(self) -> list[dict]:
        return sorted(
            (self.public_task(t) for t in self.tasks.values()),
            key=lambda t: t.get("created_at", 0),
            reverse=True,
        )

    # ---------- 任务创建 ----------
    def _unique_save_name(self, save_dir: str, name: str) -> str:
        """同名文件/在跑任务会自动加 (2)(3)，避免第二遍下载时混流失败。"""
        active = {
            t.get("save_name")
            for t in self.tasks.values()
            if t.get("status") in (STATUS_QUEUED, STATUS_RUNNING, STATUS_PAUSED)
        }
        exts = (".mp4", ".mkv", ".ts", ".m4a", ".flv", ".webm", ".mp3", ".aac", ".mov")

        def taken(candidate: str) -> bool:
            if candidate in active:
                return True
            for ext in exts:
                if os.path.exists(os.path.join(save_dir, candidate + ext)):
                    return True
            return False

        if not taken(name):
            return name
        for i in range(2, 200):
            candidate = f"{name} ({i})"
            if not taken(candidate):
                return candidate
        return f"{name} ({int(time.time())})"

    async def create(self, payload: dict) -> dict:
        cfg = config_mod.load_config()
        url = (payload.get("url") or "").strip()
        if not url:
            raise EngineError("缺少下载地址")
        title = payload.get("title") or payload.get("save_name") or playlist.guess_title(url)
        save_name = sanitize_name(payload.get("save_name") or title)
        if payload.get("unique_name", True):
            save_name = self._unique_save_name(cfg.download_dir, save_name)
        task_id = uuid.uuid4().hex[:12]
        task = {
            "id": task_id,
            "url": url,
            "title": title,
            "save_name": save_name,
            "status": STATUS_QUEUED,
            "progress": 0.0,
            "stage": "排队中",
            "speed": 0.0,
            "downloaded": 0,
            "total": 0,
            "create_at_human": time.strftime("%m-%d %H:%M", time.localtime()),
            "created_at": now(),
            "started_at": None,
            "finished_at": None,
            "output_path": None,
            "error": None,
            "headers": payload.get("headers") or {},
            "proxy_override": payload.get("proxy"),  # None=用全局, ""=直连
            "proxy_display": None,
            "variant": payload.get("variant") or None,
            "options": {
                "thread_count": int(payload.get("thread_count") or cfg.defaults.thread_count),
                "retry_count": int(payload.get("retry_count") or cfg.defaults.retry_count),
                "mux_format": payload.get("mux_format") or cfg.defaults.mux_format,
                "binary_merge": bool(payload.get("binary_merge", cfg.defaults.binary_merge)),
                "no_date_info": bool(payload.get("no_date_info", cfg.defaults.no_date_info)),
                "audio_only": bool(payload.get("audio_only", False)),
                "sub_only": bool(payload.get("sub_only", False)),
                "select_audio": payload.get("select_audio") or "",
                "select_subtitle": payload.get("select_subtitle") or "all",
                "auto_select": bool(payload.get("auto_select", cfg.defaults.auto_select)),
                "source": payload.get("source") or "web",
                "extra_args": payload.get("extra_args") or "",
            },
            "kind": payload.get("kind") or "",
            "duration": payload.get("duration"),
            "resolution": (payload.get("variant") or {}).get("resolution") or "",
        }
        self.tasks[task_id] = task
        self.logs[task_id] = deque(maxlen=800)
        self.mark_dirty()
        self.emit({"type": "task", "task": self.public_task(task)})
        self.runners[task_id] = asyncio.create_task(self._run(task_id))
        return self.public_task(task)

    # ---------- 参数构建 ----------
    def _build_args(self, task: dict, save_dir: str, tmp_dir: str) -> list[str]:
        engine = config_mod.engine_bin()
        if not engine:
            raise EngineBinMissing(config_mod.ENGINE_BIN)
        opts = task["options"]
        args: list[str] = [
            engine,
            task["url"],
            "--save-dir",
            save_dir,
            "--save-name",
            task["save_name"],
            "--tmp-dir",
            tmp_dir,
            "--thread-count",
            str(opts["thread_count"]),
            "--download-retry-count",
            str(opts["retry_count"]),
            "--no-log",
            "--no-ansi-color",
            "--disable-update-check",
            "--use-system-proxy",
            "false",
            "--ui-language",
            "en-US",
        ]
        mux = (opts.get("mux_format") or "none").lower()
        if mux in ("mp4", "mkv", "ts"):
            args += ["-M", f"format={mux}"]
        else:
            args += ["--skip-merge"]
        if opts.get("binary_merge"):
            args.append("--binary-merge")
        if opts.get("no_date_info"):
            args.append("--no-date-info")
        if opts.get("sub_only"):
            args += ["--sub-only"]

        headers = task.get("headers") or {}
        for key, value in headers.items():
            if str(key).lower() in ("host", "content-length", "connection"):
                continue
            args += ["-H", f"{key}: {value}"]

        variant = task.get("variant") or {}
        has_selector = False
        if opts.get("sub_only"):
            pass
        elif opts.get("audio_only"):
            args += ["-sv", "none", "-sa", opts.get("select_audio") or "best"]
            has_selector = True
        elif variant.get("resolution"):
            selector = f'res="{variant["resolution"]}"'
            if variant.get("codecs"):
                main_codec = str(variant["codecs"]).split(",")[0].strip()
                if main_codec:
                    selector += f":codecs={main_codec}"
            args += ["-sv", selector + ":for=best"]
            has_selector = True
            if opts.get("select_audio"):
                args += ["-sa", opts["select_audio"]]
            elif variant.get("audio_group"):
                args += ["-sa", "best"]
        if opts.get("select_subtitle") and opts["select_subtitle"] != "none":
            args += ["-ss", opts["select_subtitle"]]

        # --auto-select 会让引擎忽略显式选择器，只有没指定清晰度时才启用
        if opts.get("auto_select") and not has_selector:
            args.append("--auto-select")

        extra = (opts.get("extra_args") or "").strip()
        if extra:
            import shlex

            args += shlex.split(extra, posix=not IS_WINDOWS)

        ffmpeg = config_mod.ffmpeg_bin()
        if ffmpeg:
            args += ["--ffmpeg-binary-path", ffmpeg]
        return args

    # ---------- 运行 ----------
    async def _run(self, task_id: str) -> None:
        task = self.tasks.get(task_id)
        if not task:
            return
        cfg = config_mod.load_config()
        bridge: Optional[Socks5Bridge] = None
        try:
            async with self.semaphore:
                if task["status"] == STATUS_CANCELED:
                    return
                task["status"] = STATUS_RUNNING
                task["started_at"] = task.get("started_at") or now()
                task["finished_at"] = None
                task["stage"] = "启动引擎"
                task["error"] = None
                task["progress"] = 0.0
                task["speed"] = 0
                for key in ("_failed", "_last_error", "_size_ts", "_last_bytes", "_last_bytes_ts", "_prog_start", "eta", "segments_done", "segments_total"):
                    task.pop(key, None)
                self._speed_samples.pop(task_id, None)
                self.mark_dirty()
                self.emit({"type": "task", "task": self.public_task(task)})

                save_dir = cfg.download_dir
                os.makedirs(save_dir, exist_ok=True)
                tmp_dir = os.path.join(config_mod.DATA_DIR, "tmp", task["save_name"])
                os.makedirs(tmp_dir, exist_ok=True)

                proxy = config_mod.resolve_proxy_strict(task.get("proxy_override"))
                task["proxy_display"] = proxy.display if proxy else "直连"

                if proxy is not None and proxy.is_socks:
                    bridge = Socks5Bridge(proxy)
                    local_url = await bridge.start()
                    task["engine_proxy"] = local_url
                elif proxy is not None:
                    task["engine_proxy"] = proxy.httpx_url
                else:
                    task["engine_proxy"] = ""

                args = self._build_args(task, save_dir, tmp_dir)
                if task["engine_proxy"]:
                    args += ["--custom-proxy", task["engine_proxy"]]

                self._append_log(task_id, "$ " + " ".join(args))
                started = time.time()
                proc = await asyncio.create_subprocess_exec(
                    *args,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                    cwd=save_dir,
                    env={**os.environ, "PYTHONUNBUFFERED": "1"},
                    start_new_session=not IS_WINDOWS,
                )
                self.procs[task_id] = proc
                await self._pump(task_id, proc)

                code = await proc.wait()
                self.procs.pop(task_id, None)
                stop_reason = self._stop_flags.pop(task_id, "")

                if stop_reason == STATUS_CANCELED:
                    task["status"] = STATUS_CANCELED
                    task["stage"] = "已取消"
                elif stop_reason == STATUS_PAUSED:
                    task["status"] = STATUS_PAUSED
                    task["stage"] = "已暂停，可续传"
                elif code == 0 and not task.get("_failed"):
                    task["status"] = STATUS_DONE
                    task["progress"] = 100.0
                    task["stage"] = "已完成"
                    task["finished_at"] = now()
                    task["output_path"] = self._find_output(save_dir, task["save_name"], started, tmp_dir)
                    task["elapsed"] = round(time.time() - started, 1)
                    if not task["output_path"]:
                        task["stage"] = "已完成（未找到产物文件）"
                else:
                    task["status"] = STATUS_FAILED
                    task["stage"] = f"失败 (exit {code})" if code else "失败"
                    task["error"] = task.get("_last_error") or self._tail_error(task_id) or f"引擎退出码 {code}"
                    task["finished_at"] = now()
                task["speed"] = 0
        except EngineBinMissing:
            task["status"] = STATUS_FAILED
            task["stage"] = "引擎缺失"
            task["error"] = (
                "未找到 N_m3u8DL-RE 可执行文件。Docker 镜像内已内置；"
                "也可以把 linux 版放进 ./bin（容器内 /data/bin），或设置环境变量 M3U8_ENGINE_BIN。"
            )
        except PermissionError:
            task["status"] = STATUS_FAILED
            task["stage"] = "权限不足"
            task["error"] = "引擎或 ffmpeg 没有执行权限，请对 ./bin 下的文件执行 chmod +x"
        except asyncio.CancelledError:
            task["status"] = STATUS_CANCELED
            task["stage"] = "已取消"
        except Exception as exc:  # noqa: BLE001
            task["status"] = STATUS_FAILED
            task["stage"] = "启动失败"
            task["error"] = f"{type(exc).__name__}: {exc}"
            self._append_log(task_id, task["error"])
        finally:
            if bridge:
                try:
                    await bridge.stop()
                except Exception:
                    pass
            self.procs.pop(task_id, None)
            self.runners.pop(task_id, None)
            self._speed_samples.pop(task_id, None)
            self.mark_dirty()
            self.emit({"type": "task", "task": self.public_task(task)})

    async def _pump(self, task_id: str, proc: asyncio.subprocess.Process) -> None:
        assert proc.stdout is not None
        pending = ""
        last_emit = 0.0
        while True:
            chunk = await proc.stdout.read(8192)
            if not chunk:
                break
            pending += self._decode(chunk)
            if len(pending) > 16000:
                pending = pending[-8000:]
            pending = pending.replace("\r", "\n")
            # 引擎在重定向输出时会把多条日志挤在一行，按时间戳前缀强行断行
            pending = TS_SPLIT_RE.sub("\n", pending)
            parts = pending.split("\n")
            pending = parts.pop()  # 最后一段可能还没写完，留到下次
            for line in parts:
                self._handle_output(task_id, line)
            # 关键：进度条是用 \r 原地刷新的，很多时候根本等不到换行。
            # 不能把它留在缓冲里等下一行日志，否则只能看到 0% 和 100% 两个点。
            if pending and PROGRESS_RE.search(pending):
                self._handle_progress(task_id, pending)
                # 丢掉已解析的进度段，但保留可能被截断的时间戳前缀
                tail = PARTIAL_TS_RE.search(pending)
                pending = tail.group(0) if tail else ""
            now = time.time()
            if now - last_emit > 0.3:
                last_emit = now
                task = self.tasks.get(task_id)
                if task:
                    self.emit({"type": "task", "task": self.public_task(task)})
        if pending.strip():
            self._handle_output(task_id, pending)

    @staticmethod
    def _decode(chunk: bytes) -> str:
        text = chunk.decode("utf-8", errors="replace")
        if "\ufffd" in text:
            for enc in ("gb18030", "big5"):
                try:
                    return chunk.decode(enc)
                except Exception:
                    continue
        return text

    def _handle_output(self, task_id: str, raw_line: str) -> None:
        line = ANSI_RE.sub("", raw_line).strip()
        if not line:
            return
        task = self.tasks.get(task_id)
        if not task:
            return
        if TS_PREFIX_RE.match(line):
            self._append_log(task_id, line)
            self._handle_stage(task_id, line)
        elif PROGRESS_RE.search(line) or "----" in line:
            self._handle_progress(task_id, line)
        else:
            self._append_log(task_id, line)
            self._handle_stage(task_id, line)

    def _handle_stage(self, task_id: str, line: str) -> None:
        task = self.tasks.get(task_id)
        if not task:
            return
        low = line.lower()
        if FATAL_RE.search(line):
            task["_failed"] = True
            task["_last_error"] = self._clean_error(line)
            return
        if "start downloading" in low or "开始下载" in line:
            task["stage"] = "下载中"
        elif "binary merging..." in low or "二进制合并..." in line:
            task["stage"] = "合并分片"
            task["speed"] = 0
            task["eta"] = None
        elif "muxing to" in low or "混流封装" in line:
            task["stage"] = "混流封装"
            task["speed"] = 0
            task["eta"] = None
        elif "decrypting" in low or "解密中" in line:
            task["stage"] = "解密中"
        elif low.rstrip().endswith("done") or " : done" in low:
            task["stage"] = "收尾"
            task["speed"] = 0
            task["eta"] = None
        self.mark_dirty()

    def _handle_progress(self, task_id: str, line: str) -> None:
        task = self.tasks.get(task_id)
        if not task:
            return
        now_ts = time.time()
        changed = False

        # 一次读取里可能堆了好几次刷新，甚至混着不同流的进度条。
        # 进度条格式： <流名> ---- 27/30 90.00% 1.94MB/2.15MB1.94MBps00:00:00
        # 以连续短横线切成块，取最后一块，保证百分比和体积来自同一次刷新。
        blocks = DASH_SPLIT_RE.split(line)
        block = ""
        for candidate in reversed(blocks):
            if PCT_RE.search(candidate):
                block = candidate
                break
        if not block:
            block = line

        pcts = PCT_RE.findall(block)
        if pcts:
            value = float(pcts[-1])
            if 0 <= value <= 100:
                if value >= (task.get("progress") or 0) - 0.5:
                    task["progress"] = min(99.9, value) if task["status"] == STATUS_RUNNING else value
                    changed = True
                if task.get("stage") in ("启动引擎", "排队中"):
                    task["stage"] = "下载中"

        segs = SEG_RE.findall(block)
        if segs:
            done, total = segs[-1]
            task["segments_done"] = int(done)
            task["segments_total"] = int(total)

        pairs = SIZE_PAIR_RE.findall(block)
        if pairs:
            a, ua, b, ub = pairs[-1]
            task["downloaded"] = float(a) * UNIT.get(ua.upper(), 1)
            task["total"] = float(b) * UNIT.get(ub.upper(), 1)
            changed = True
        else:
            sizes = SIZE_RE.findall(block)
            if sizes:
                value, unit = sizes[-1]
                value = float(value) * UNIT.get(unit.upper(), 1)
                prev = task.get("downloaded") or 0
                prev_ts = task.get("_size_ts") or now_ts
                if value >= prev and now_ts - prev_ts > 0.2:
                    task["speed"] = max(0.0, (value - prev) / max(0.2, now_ts - prev_ts))
                    task["_size_ts"] = now_ts
                task["downloaded"] = max(prev, value)
                changed = True

        speeds = SPEED_RE.findall(block)
        if speeds:
            g1, g2, g3, g4 = speeds[-1]
            value = float(g1 or g3)
            unit = g2 or g4
            task["speed"] = value * UNIT.get(unit.upper(), 1)
            task["_size_ts"] = now_ts
            changed = True

        self._update_speed(task, now_ts)

        if changed:
            self.mark_dirty()

    def _update_speed(self, task: dict, now_ts: float) -> None:
        """引擎不一定输出速度：用 6 秒滑动窗口的已下载体积变化来算，并按进度推算剩余时间。"""
        task_id = task.get("id") or ""
        downloaded = float(task.get("downloaded") or 0)
        samples = self._speed_samples.setdefault(task_id, [])
        if not samples or now_ts - samples[-1][0] >= 0.4:
            samples.append((now_ts, downloaded))
            if len(samples) > 40:
                samples.pop(0)
        # 只保留最近 6 秒的采样，窗口外的一律丢掉
        while len(samples) > 2 and now_ts - samples[0][0] > 6:
            samples.pop(0)
        if len(samples) >= 2:
            span = samples[-1][0] - samples[0][0]
            delta = samples[-1][1] - samples[0][1]
            if span >= 1.0 and delta >= 0:
                task["speed"] = delta / span

        progress = float(task.get("progress") or 0)
        if progress > 0:
            task.setdefault("_prog_start", now_ts)
        speed = float(task.get("speed") or 0)
        eta: Optional[float] = None
        if speed > 0 and 0 < progress < 100:
            started = float(task.get("_prog_start") or now_ts)
            elapsed = now_ts - started
            if elapsed > 1:
                eta = elapsed * (100 - progress) / progress
            else:
                total = float(task.get("total") or 0)
                if total > downloaded > 0:
                    eta = (total - downloaded) / speed
        if eta is not None and (eta < 0 or eta > 86400 * 3):
            eta = None
        task["eta"] = round(eta, 1) if eta is not None else None

    def _append_log(self, task_id: str, line: str) -> None:
        buf = self.logs.setdefault(task_id, deque(maxlen=800))
        buf.append(line)
        self.emit({"type": "log", "id": task_id, "line": line})
        try:
            os.makedirs(os.path.join(config_mod.DATA_DIR, "logs"), exist_ok=True)
            with open(os.path.join(config_mod.DATA_DIR, "logs", f"{task_id}.log"), "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass

    def _tail_error(self, task_id: str) -> str:
        buf = list(self.logs.get(task_id, []))
        for line in reversed(buf[-25:]):
            low = line.lower()
            if "error" in low or "exception" in low or "失败" in line or "failed" in low:
                return self._clean_error(line)
        return self._clean_error(buf[-1]) if buf else ""

    @staticmethod
    def _clean_error(line: str) -> str:
        """去掉引擎日志的时间戳/级别前缀，失败提示更像人话。"""
        return re.sub(r"^\d{2}:\d{2}:\d{2}\.\d{3}\s+(?:ERROR|WARN|INFO|DEBUG|TRACE)\s*:\s*", "", line.strip())[:300]

    def _find_output(self, save_dir: str, save_name: str, started: float, tmp_dir: str) -> Optional[str]:
        exts = (".mp4", ".mkv", ".ts", ".m4a", ".flv", ".webm", ".mp3", ".aac", ".mov", ".srt", ".ass")
        tmp_abs = os.path.abspath(tmp_dir)
        best: Optional[tuple[int, float, str]] = None
        for root, _dirs, files in os.walk(save_dir):
            if os.path.abspath(root).startswith(tmp_abs):
                continue
            for name in files:
                if not name.startswith(save_name):
                    continue
                if name.lower().endswith((".json", ".txt", ".ttml", ".vtt", ".part", ".tmp")):
                    continue
                if ".MUX." in name or name.endswith(".mux.mp4"):
                    continue
                if not name.lower().endswith(exts):
                    continue
                path = os.path.join(root, name)
                try:
                    stat = os.stat(path)
                except OSError:
                    continue
                if stat.st_mtime < started - 10:
                    continue
                # 优先展示体积最大的成品（合并后的容器通常最大）
                score = (int(stat.st_size), stat.st_mtime, path)
                if best is None or score > best:
                    best = score
        if best:
            return os.path.relpath(best[2], save_dir).replace("\\", "/")
        return None

    async def _terminate(self, proc: asyncio.subprocess.Process) -> None:
        try:
            if IS_WINDOWS:
                proc.kill()
            else:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    # ---------- 操作 ----------
    async def pause(self, task_id: str) -> dict:
        task = self.tasks.get(task_id)
        if not task:
            raise EngineError("任务不存在")
        if task["status"] not in (STATUS_RUNNING, STATUS_QUEUED):
            raise EngineError("当前状态无法暂停")
        self._stop_flags[task_id] = STATUS_PAUSED
        runner = self.runners.get(task_id)
        proc = self.procs.get(task_id)
        if proc:
            await self._terminate(proc)
        elif runner and task["status"] == STATUS_QUEUED:
            runner.cancel()
            task["status"] = STATUS_PAUSED
            task["stage"] = "已暂停，可续传"
        self.mark_dirty()
        self.emit({"type": "task", "task": self.public_task(task)})
        return self.public_task(task)

    async def resume(self, task_id: str) -> dict:
        task = self.tasks.get(task_id)
        if not task:
            raise EngineError("任务不存在")
        if task["status"] not in (STATUS_PAUSED, STATUS_FAILED, STATUS_CANCELED):
            raise EngineError("当前状态无需续传")
        task["status"] = STATUS_QUEUED
        task["stage"] = "重新排队"
        task["error"] = None
        self._stop_flags.pop(task_id, None)
        self.mark_dirty()
        self.runners[task_id] = asyncio.create_task(self._run(task_id))
        self.emit({"type": "task", "task": self.public_task(task)})
        return self.public_task(task)

    async def cancel(self, task_id: str) -> dict:
        task = self.tasks.get(task_id)
        if not task:
            raise EngineError("任务不存在")
        if task["status"] in (STATUS_DONE, STATUS_CANCELED):
            return self.public_task(task)
        self._stop_flags[task_id] = STATUS_CANCELED
        proc = self.procs.get(task_id)
        if proc:
            await self._terminate(proc)
        runner = self.runners.get(task_id)
        if runner and not proc:
            runner.cancel()
            task["status"] = STATUS_CANCELED
            task["stage"] = "已取消"
        self.mark_dirty()
        self.emit({"type": "task", "task": self.public_task(task)})
        return self.public_task(task)

    def delete(self, task_id: str, delete_files: bool = False) -> None:
        task = self.tasks.get(task_id)
        if not task:
            raise EngineError("任务不存在")
        if task["status"] == STATUS_RUNNING:
            raise EngineError("请先停止任务")
        if delete_files and task.get("output_path"):
            try:
                full = os.path.join(config_mod.load_config().download_dir, task["output_path"])
                if os.path.isfile(full):
                    os.remove(full)
            except Exception:
                pass
        self.tasks.pop(task_id, None)
        self.logs.pop(task_id, None)
        try:
            os.remove(os.path.join(config_mod.DATA_DIR, "logs", f"{task_id}.log"))
        except Exception:
            pass
        self.mark_dirty()
        self.emit({"type": "removed", "id": task_id})

    def log_tail(self, task_id: str, limit: int = 400) -> list[str]:
        buf = list(self.logs.get(task_id, []))
        return buf[-limit:]

    def stats(self) -> dict:
        counts: dict[str, int] = {}
        for t in self.tasks.values():
            counts[t["status"]] = counts.get(t["status"], 0) + 1
        return {"total": len(self.tasks), "counts": counts}


manager = TaskManager()
