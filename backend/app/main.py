"""Web 服务入口：REST API + SSE + 静态前端。"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any, Optional

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import config as config_mod
from .config import AppConfig, ProxyConfig, Defaults, load_config, save_config, config_public, parse_proxy, safe_join
from .engine import EngineError, manager, STATUS_CANCELED, STATUS_DONE
from .net import test_proxy
from .playlist import ProbeError, analyze

APP_VERSION = "1.0.0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    config_mod.ensure_dirs()
    load_captures()
    await manager.startup()
    app.state.engine_info = probe_engine()
    yield
    await manager.shutdown()


app = FastAPI(title="N_m3u8DL-RE Web", version=APP_VERSION, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Range", "Accept-Ranges", "Content-Length"],
)


def probe_engine() -> dict:
    bin_path = config_mod.engine_bin()
    ff = config_mod.ffmpeg_bin()
    info = {
        "path": bin_path or config_mod.ENGINE_BIN,
        "resolved": bin_path,
        "found": bool(bin_path),
        "source": config_mod.engine_source(),
        "version": "",
        "ffmpeg": ff,
        "bin_dir": config_mod.BIN_DIR,
    }
    if bin_path:
        try:
            out = subprocess.run([bin_path, "--version"], capture_output=True, timeout=15, text=True)
            text = (out.stdout or out.stderr).strip()
            info["version"] = text.splitlines()[-1] if text else ""
        except Exception:
            pass
    return info


# ---------------- 鉴权 ----------------
@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    cfg = load_config()
    token = cfg.token.strip()
    path = request.url.path
    if token and path.startswith("/api/") and not path.startswith("/api/health"):
        supplied = request.headers.get("x-auth-token") or request.query_params.get("token") or ""
        if supplied != token:
            return JSONResponse({"detail": "未授权：请在设置中填写访问令牌"}, status_code=401)
    return await call_next(request)


# ---------------- 基础 ----------------
@app.get("/api/health")
async def health():
    return {
        "ok": True,
        "version": APP_VERSION,
        "time": int(time.time()),
        "engine": getattr(app.state, "engine_info", None) or probe_engine(),
        "stats": manager.stats(),
    }


@app.get("/api/config")
async def get_config():
    cfg = load_config()
    data = config_public(cfg)
    data["paths"] = {"download_dir": cfg.download_dir, "data_dir": config_mod.DATA_DIR}
    data["engine"] = getattr(app.state, "engine_info", None) or probe_engine()
    return data


@app.put("/api/config")
async def put_config(payload: dict = Body(...)):
    cfg = load_config()
    if "proxy" in payload:
        proxy = payload["proxy"] or {}
        cfg.proxy = ProxyConfig(
            enabled=bool(proxy.get("enabled", cfg.proxy.enabled)),
            url=str(proxy.get("url", cfg.proxy.url) or "").strip(),
        )
        if cfg.proxy.enabled and parse_proxy(cfg.proxy.url) is None:
            raise HTTPException(400, "代理地址无效，示例：socks5://user:pass@127.0.0.1:1080")
    if "defaults" in payload and payload["defaults"]:
        merged = cfg.defaults.model_dump()
        merged.update({k: v for k, v in payload["defaults"].items() if v is not None})
        cfg.defaults = Defaults(**merged)
    if "max_concurrent" in payload:
        cfg.max_concurrent = max(1, min(8, int(payload["max_concurrent"])))
        manager.semaphore = asyncio.Semaphore(cfg.max_concurrent)
    if "user_agent" in payload:
        cfg.user_agent = str(payload["user_agent"] or config_mod.DEFAULT_UA)
    if "token" in payload:
        raw = str(payload["token"] or "")
        if raw != "******":
            cfg.token = raw.strip()
    if "download_dir" in payload:
        raise HTTPException(400, "下载目录由容器挂载决定，请修改 docker-compose 的 volumes")
    save_config(cfg)
    return config_public(cfg)


@app.post("/api/proxy/test")
async def proxy_test(payload: dict = Body(default={})):
    raw = payload.get("url")
    if raw is None:
        cfg = load_config()
        proxy = parse_proxy(cfg.proxy.url) if cfg.proxy.enabled else None
    elif not str(raw).strip() or str(raw).strip().lower() in ("direct", "none", "off"):
        proxy = None
    else:
        proxy = parse_proxy(str(raw))
        if proxy is None:
            raise HTTPException(400, "代理地址无效")
    result = await test_proxy(proxy)
    return result


# ---------------- 解析 ----------------
@app.post("/api/analyze")
async def analyze_route(payload: dict = Body(...)):
    url = (payload.get("url") or "").strip()
    if not url.startswith(("http://", "https://")):
        raise HTTPException(400, "请输入 http(s) 开头的资源地址")
    try:
        proxy = config_mod.resolve_proxy_strict(payload.get("proxy"))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"代理配置有误：{exc}") from exc
    try:
        result = await analyze(
            url,
            payload.get("headers") or {},
            proxy,
            cache_minutes=load_config().keep_analyze_cache_minutes,
            probe_duration=bool(payload.get("probe_duration", True)),
        )
        result["proxy_used"] = proxy.display if proxy else "直连"
        return result
    except ProbeError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"抓取失败：{type(exc).__name__}: {exc}") from exc


# ---------------- 任务 ----------------
@app.get("/api/tasks")
async def list_tasks():
    return {"tasks": manager.list_tasks(), "stats": manager.stats()}


@app.post("/api/tasks")
async def create_task(payload: dict = Body(...)):
    try:
        proxy = config_mod.resolve_proxy_strict(payload.get("proxy"))
        task = await manager.create(payload)
        task["proxy_display"] = proxy.display if proxy else "直连"
        return task
    except EngineError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/tasks/{task_id}")
async def get_task(task_id: str):
    task = manager.tasks.get(task_id)
    if not task:
        raise HTTPException(404, "任务不存在")
    return manager.public_task(task)


@app.get("/api/tasks/{task_id}/log")
async def get_log(task_id: str, limit: int = Query(default=400, le=2000)):
    if task_id not in manager.tasks:
        raise HTTPException(404, "任务不存在")
    return {"lines": manager.log_tail(task_id, limit)}


@app.post("/api/tasks/{task_id}/action")
async def task_action(task_id: str, payload: dict = Body(...)):
    action = (payload.get("action") or "").lower()
    try:
        if action == "pause":
            return await manager.pause(task_id)
        if action == "resume":
            return await manager.resume(task_id)
        if action == "cancel":
            return await manager.cancel(task_id)
        raise HTTPException(400, f"未知操作：{action}")
    except EngineError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.delete("/api/tasks/{task_id}")
async def delete_task(task_id: str, delete_files: bool = False):
    try:
        manager.delete(task_id, delete_files)
        return {"ok": True}
    except EngineError as exc:
        raise HTTPException(400, str(exc)) from exc


# ---------------- SSE ----------------
@app.get("/api/events")
async def events(request: Request):
    q = manager.subscribe()

    async def gen():
        try:
            yield "retry: 3000\n\n"
            snapshot = {"type": "snapshot", "tasks": manager.list_tasks(), "stats": manager.stats()}
            yield f"data: {json.dumps(snapshot, ensure_ascii=False)}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(q.get(), timeout=15)
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            manager.unsubscribe(q)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )


# ---------------- 资源库 ----------------
def _file_url(rel: str) -> str:
    from urllib.parse import quote

    return "/api/media?path=" + quote(rel)


@app.get("/api/library")
async def library(path: str = ""):
    cfg = load_config()
    try:
        target = safe_join(cfg.download_dir, path)
    except ValueError as exc:
        raise HTTPException(400, "非法路径") from exc
    if not os.path.isdir(target):
        raise HTTPException(404, "目录不存在")
    items: list[dict] = []
    with os.scandir(target) as it:
        for entry in it:
            if entry.name.startswith("."):
                continue
            try:
                stat = entry.stat()
            except OSError:
                continue
            rel = os.path.relpath(entry.path, cfg.download_dir).replace("\\", "/")
            is_dir = entry.is_dir()
            items.append(
                {
                    "name": entry.name,
                    "path": rel,
                    "is_dir": is_dir,
                    "size": 0 if is_dir else stat.st_size,
                    "mtime": int(stat.st_mtime),
                    "url": "" if is_dir else _file_url(rel),
                    "ext": "" if is_dir else os.path.splitext(entry.name)[1].lower().lstrip("."),
                }
            )
    items.sort(key=lambda x: (not x["is_dir"], -x["mtime"]))
    crumbs = []
    acc = ""
    for part in [p for p in path.split("/") if p]:
        acc = f"{acc}/{part}" if acc else part
        crumbs.append({"name": part, "path": acc})
    return {"path": path, "crumbs": crumbs, "items": items}


@app.get("/api/media")
async def media(path: str):
    cfg = load_config()
    try:
        target = safe_join(cfg.download_dir, path)
    except ValueError as exc:
        raise HTTPException(400, "非法路径") from exc
    if not os.path.isfile(target):
        raise HTTPException(404, "文件不存在")
    return FileResponse(target, filename=os.path.basename(target), content_disposition_type="inline")


@app.delete("/api/library")
async def delete_file(path: str):
    cfg = load_config()
    try:
        target = safe_join(cfg.download_dir, path)
    except ValueError as exc:
        raise HTTPException(400, "非法路径") from exc
    if not os.path.exists(target):
        raise HTTPException(404, "文件不存在")
    try:
        if os.path.isdir(target):
            shutil.rmtree(target)
        else:
            os.remove(target)
    except OSError as exc:
        raise HTTPException(500, f"删除失败：{exc}") from exc
    return {"ok": True}


# ---------------- 插件捕获 ----------------
CAPTURE_FILE = os.path.join(config_mod.DATA_DIR, "captures.json")
captures: list[dict] = []
_capture_lock = asyncio.Lock()


def load_captures() -> None:
    global captures
    try:
        with open(CAPTURE_FILE, "r", encoding="utf-8") as f:
            captures = json.load(f).get("items", [])
    except Exception:
        captures = []


def save_captures() -> None:
    try:
        os.makedirs(config_mod.DATA_DIR, exist_ok=True)
        with open(CAPTURE_FILE, "w", encoding="utf-8") as f:
            json.dump({"items": captures[:80]}, f, ensure_ascii=False)
    except Exception:
        pass


async def _analyze_capture(cap_id: str) -> None:
    cap = next((c for c in captures if c["id"] == cap_id), None)
    if not cap:
        return
    cap["status"] = "analyzing"
    manager.emit({"type": "capture", "capture": cap})
    try:
        proxy = config_mod.resolve_proxy_strict(None)
        result = await analyze(cap["url"], cap.get("headers") or {}, proxy, cache_minutes=5)
        cap["kind"] = result.get("kind")
        cap["duration"] = result.get("duration")
        cap["is_live"] = result.get("is_live")
        cap["variants"] = result.get("variants") or []
        cap["audios"] = result.get("audios") or []
        cap["subtitles"] = result.get("subtitles") or []
        cap["status"] = "ready"
        cap["analyzed_at"] = int(time.time())
    except Exception as exc:  # noqa: BLE001
        cap["status"] = "error"
        cap["error"] = f"{type(exc).__name__}: {exc}"
    manager.emit({"type": "capture", "capture": cap})
    save_captures()


@app.post("/api/captures")
async def add_capture(payload: dict = Body(...)):
    url = (payload.get("url") or "").strip()
    if not url.startswith(("http://", "https://")):
        raise HTTPException(400, "无效的资源地址")
    async with _capture_lock:
        existing = next((c for c in captures if c["url"] == url and c.get("page_url") == payload.get("page_url")), None)
        if existing:
            return existing
        cap = {
            "id": uuid.uuid4().hex[:12],
            "url": url,
            "title": (payload.get("title") or "").strip() or "",
            "save_name": (payload.get("save_name") or payload.get("title") or "").strip(),
            "page_url": payload.get("page_url") or "",
            "page_title": payload.get("page_title") or "",
            "headers": payload.get("headers") or {},
            "kind": payload.get("kind") or "",
            "duration": payload.get("duration"),
            "is_live": payload.get("is_live"),
            "variants": payload.get("variants") or [],
            "status": "pending",
            "created_at": int(time.time()),
            "source": payload.get("source") or "extension",
        }
        captures.insert(0, cap)
        del captures[80:]
    save_captures()
    manager.emit({"type": "capture", "capture": cap})
    asyncio.create_task(_analyze_capture(cap["id"]))
    return cap


@app.get("/api/captures")
async def list_captures():
    return {"captures": captures}


@app.delete("/api/captures/{cap_id}")
async def delete_capture(cap_id: str):
    global captures
    captures = [c for c in captures if c["id"] != cap_id]
    save_captures()
    return {"ok": True}


@app.delete("/api/captures")
async def clear_captures():
    global captures
    captures = []
    save_captures()
    return {"ok": True}


# ---------------- 扩展打包下载 ----------------
EXTENSION_DIR = os.environ.get(
    "M3U8_EXTENSION_DIR",
    os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "extension"),
)


@app.get("/api/extension.zip")
async def extension_zip():
    import io
    import zipfile

    if not os.path.isdir(EXTENSION_DIR):
        raise HTTPException(404, "扩展目录不存在")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, _dirs, files in os.walk(EXTENSION_DIR):
            for name in files:
                if name.startswith(".") or name == "preview.html":
                    continue
                full = os.path.join(root, name)
                rel = os.path.relpath(full, EXTENSION_DIR)
                zf.write(full, os.path.join("m3u8-studio-catcher", rel))
    buf.seek(0)
    return Response(
        buf.read(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="m3u8-studio-catcher.zip"'},
    )


# ---------------- 静态资源 ----------------
def mount_frontend() -> None:
    dist = config_mod.FRONTEND_DIST
    index = os.path.join(dist, "index.html")
    if os.path.isfile(index):
        assets = os.path.join(dist, "assets")
        if os.path.isdir(assets):
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/{full_path:path}")
        async def spa(full_path: str):
            if full_path.startswith("api/"):
                raise HTTPException(404, "Not Found")
            candidate = os.path.join(dist, full_path)
            if full_path and os.path.isfile(candidate) and not full_path.endswith("index.html"):
                return FileResponse(candidate)
            return FileResponse(index)
    else:

        @app.get("/")
        async def placeholder():
            return {
                "message": "前端尚未构建。开发模式请运行 npm run dev（见 README），生产请使用 Docker 镜像。",
                "api": "/docs",
            }


mount_frontend()
