"""全局配置、路径与代理设置解析。"""
from __future__ import annotations

import json
import os
import shutil
import threading
from typing import Any, Optional
from urllib.parse import unquote, urlparse

from pydantic import BaseModel, Field

DATA_DIR = os.environ.get("M3U8_DATA_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data"))
DOWNLOAD_DIR = os.environ.get("M3U8_DOWNLOAD_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "downloads"))
FRONTEND_DIST = os.environ.get("M3U8_FRONTEND_DIST", os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "frontend", "dist"))
ENGINE_BIN = os.environ.get("M3U8_ENGINE_BIN", "N_m3u8DL-RE")
FFMPEG_BIN = os.environ.get("M3U8_FFMPEG_BIN", "")

# 用户自己放的二进制目录（容器里就是挂载的 /data/bin）
BIN_DIR = os.environ.get("M3U8_BIN_DIR", os.path.join(DATA_DIR, "bin"))

IS_WINDOWS = os.name == "nt"


def _candidates(name: str) -> list[str]:
    return [name, name + ".exe"] if IS_WINDOWS else [name]


def _looks_executable(path: str) -> bool:
    return bool(path) and os.path.isfile(path) and os.access(path, os.X_OK)


def engine_bin() -> str:
    """查找 N_m3u8DL-RE：环境变量 → 挂载目录 /data/bin → 镜像内置（PATH）。"""
    env = os.environ.get("M3U8_ENGINE_BIN", "").strip()
    if env:
        if os.path.isabs(env):
            if os.path.exists(env):
                return env
        else:
            found = shutil.which(env)
            if found:
                return found
    for name in _candidates("N_m3u8DL-RE"):
        path = os.path.join(BIN_DIR, name)
        if _looks_executable(path) or os.path.isfile(path):
            return path
    return shutil.which("N_m3u8DL-RE") or ""


def ffmpeg_bin() -> str:
    """查找 ffmpeg：环境变量 → 挂载目录 /data/bin → 系统 PATH。"""
    env = os.environ.get("M3U8_FFMPEG_BIN", "").strip()
    if env:
        if os.path.isabs(env):
            if os.path.exists(env):
                return env
        else:
            found = shutil.which(env)
            if found:
                return found
    for name in _candidates("ffmpeg"):
        path = os.path.join(BIN_DIR, name)
        if _looks_executable(path) or os.path.isfile(path):
            return path
    return shutil.which("ffmpeg") or ""


def engine_source() -> str:
    """给前端/健康检查说明二进制是从哪来的。"""
    env = os.environ.get("M3U8_ENGINE_BIN", "").strip()
    if env:
        return "env"
    for name in _candidates("N_m3u8DL-RE"):
        if os.path.isfile(os.path.join(BIN_DIR, name)):
            return "mounted"
    return "bundled" if shutil.which("N_m3u8DL-RE") else "missing"

CONFIG_FILE = os.path.join(DATA_DIR, "config.json")
DB_FILE = os.path.join(DATA_DIR, "tasks.db")

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class EngineBinMissing(Exception):
    def __init__(self, path: str):
        super().__init__(f"N_m3u8DL-RE not found: {path}")


class ProxyConfig(BaseModel):
    enabled: bool = False
    # 支持 http:// https:// socks5:// socks5h:// ，可带 用户名:密码@
    url: str = ""


class Defaults(BaseModel):
    thread_count: int = Field(default=16, ge=1, le=64)
    retry_count: int = Field(default=3, ge=0, le=30)
    mux_format: str = "mp4"  # mp4 | mkv | ts | none
    auto_select: bool = True
    binary_merge: bool = False
    no_date_info: bool = False
    check_segments_count: bool = True


class AppConfig(BaseModel):
    proxy: ProxyConfig = ProxyConfig()
    download_dir: str = DOWNLOAD_DIR
    max_concurrent: int = Field(default=2, ge=1, le=8)
    defaults: Defaults = Defaults()
    token: str = ""
    user_agent: str = DEFAULT_UA
    keep_analyze_cache_minutes: int = Field(default=10, ge=0, le=240)


_lock = threading.Lock()
_cache: Optional[AppConfig] = None


def ensure_dirs() -> None:
    for d in (DATA_DIR, DOWNLOAD_DIR):
        os.makedirs(d, exist_ok=True)


def load_config() -> AppConfig:
    global _cache
    with _lock:
        if _cache is not None:
            return _cache
        cfg = AppConfig()
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                raw = json.load(f)
            cfg = AppConfig(**raw)
        except FileNotFoundError:
            pass
        except Exception:
            # 配置损坏时回退默认值，不阻塞启动
            cfg = AppConfig()
        if os.environ.get("M3U8_TOKEN"):
            cfg.token = os.environ["M3U8_TOKEN"]
        _cache = cfg
        return cfg


def save_config(cfg: AppConfig) -> AppConfig:
    global _cache
    ensure_dirs()
    with _lock:
        tmp = CONFIG_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg.model_dump(), f, ensure_ascii=False, indent=2)
        os.replace(tmp, CONFIG_FILE)
        _cache = cfg
    return cfg


class ProxyInfo(BaseModel):
    scheme: str
    host: str
    port: int
    username: str = ""
    password: str = ""

    @property
    def is_socks(self) -> bool:
        return self.scheme.startswith("socks")

    @property
    def httpx_url(self) -> str:
        auth = ""
        if self.username:
            auth = f"{self.username}:{self.password}@"
        scheme = "socks5" if self.scheme.startswith("socks") else self.scheme
        return f"{scheme}://{auth}{self.host}:{self.port}"

    @property
    def display(self) -> str:
        auth = f"{self.username}:***@" if self.username else ""
        return f"{self.scheme}://{auth}{self.host}:{self.port}"


def parse_proxy(url: str) -> Optional[ProxyInfo]:
    if not url or not url.strip():
        return None
    raw = url.strip()
    if "://" not in raw:
        raw = "http://" + raw
    p = urlparse(raw)
    if not p.hostname:
        return None
    scheme = (p.scheme or "http").lower()
    if scheme not in ("http", "https", "socks5", "socks5h", "socks4"):
        return None
    port = p.port or (1080 if scheme.startswith("socks") else 8080)
    return ProxyInfo(
        scheme=scheme,
        host=p.hostname,
        port=int(port),
        username=unquote(p.username or ""),
        password=unquote(p.password or ""),
    )


def resolve_proxy_strict(override: Optional[str]) -> Optional[ProxyInfo]:
    """override == "" 表示显式禁用代理；override is None 表示用全局。"""
    cfg = load_config()
    if override is None:
        return parse_proxy(cfg.proxy.url) if cfg.proxy.enabled else None
    if not override.strip() or override.strip().lower() in ("none", "off", "direct"):
        return None
    return parse_proxy(override)


def safe_join(base: str, rel: str) -> str:
    """把相对路径安全地拼到 base 下，阻止目录穿越。"""
    base_abs = os.path.realpath(base)
    target = os.path.realpath(os.path.join(base_abs, rel.lstrip("/\\")))
    if target != base_abs and not target.startswith(base_abs + os.sep):
        raise ValueError("非法路径")
    return target


def config_public(cfg: AppConfig) -> dict[str, Any]:
    data = cfg.model_dump()
    if data.get("token"):
        data["token_set"] = True
        data["token"] = "******"
    else:
        data["token_set"] = False
    return data
