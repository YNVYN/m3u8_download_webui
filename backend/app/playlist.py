"""HLS / DASH 清单解析：提取清晰度、码率、帧率、编码、时长与预计体积。

这是"看得懂资源"的核心：浏览插件与 Web UI 都复用同一套解析结果。
"""
from __future__ import annotations

import asyncio
import re
import time
import xml.etree.ElementTree as ET
from typing import Any, Optional
from urllib.parse import urljoin, urlparse

from .net import fetch_text

_ATTR_RE = re.compile(r'([A-Z0-9-]+)=("([^"]*)"|[^,]*)')
_SESSION_CACHE: dict[str, tuple[float, dict]] = {}


class ProbeError(Exception):
    pass


def parse_attrs(line: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, raw, quoted in _ATTR_RE.findall(line):
        value = quoted if quoted != "" else raw
        out[key] = value.strip()
    return out


def _int(value: Any) -> Optional[int]:
    try:
        return int(float(str(value).strip()))
    except Exception:
        return None


def _float(value: Any) -> Optional[float]:
    try:
        return float(str(value).strip())
    except Exception:
        return None


def parse_iso_duration(text: Optional[str]) -> Optional[float]:
    if not text:
        return None
    m = re.match(
        r"^P(?:(\d+)Y)?(?:(\d+)M)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$",
        text.strip(),
    )
    if not m:
        return None
    years, months, days, hours, minutes, seconds = m.groups()
    total = 0.0
    total += float(years or 0) * 365 * 86400
    total += float(months or 0) * 30 * 86400
    total += float(days or 0) * 86400
    total += float(hours or 0) * 3600
    total += float(minutes or 0) * 60
    total += float(seconds or 0)
    return total


def is_master_playlist(text: str) -> bool:
    return "#EXT-X-STREAM-INF" in text or "#EXT-X-MEDIA:" in text


def parse_hls_media(text: str) -> dict:
    duration = 0.0
    segments = 0
    target = 0.0
    is_live = "#EXT-X-ENDLIST" not in text
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#EXTINF:"):
            value = line.split(":", 1)[1].split(",", 1)[0]
            try:
                duration += float(value)
            except ValueError:
                pass
            segments += 1
        elif line.startswith("#EXT-X-TARGETDURATION:"):
            target = _float(line.split(":", 1)[1]) or 0.0
        elif line and not line.startswith("#"):
            # 有分片行但没有 EXTINF 的情况（极少见）
            pass
    if segments == 0:
        # 用分片 URL 行数兜底
        segments = sum(1 for line in text.splitlines() if line and not line.startswith("#"))
        if duration == 0 and target:
            duration = segments * target
    return {"duration": duration if duration > 0 else None, "segments": segments, "is_live": is_live}


def parse_hls_master(text: str, base_url: str) -> dict:
    lines = [ln.strip() for ln in text.splitlines()]
    variants: list[dict] = []
    medias: list[dict] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("#EXT-X-MEDIA:"):
            attrs = parse_attrs(line[len("#EXT-X-MEDIA:") :])
            if attrs.get("TYPE", "").upper() in ("AUDIO", "SUBTITLES", "CLOSED-CAPTIONS"):
                medias.append(
                    {
                        "type": attrs.get("TYPE", "").upper(),
                        "group_id": attrs.get("GROUP-ID", ""),
                        "name": attrs.get("NAME", ""),
                        "language": attrs.get("LANGUAGE", ""),
                        "default": attrs.get("DEFAULT", "").upper() == "YES",
                        "forced": attrs.get("FORCED", "").upper() == "YES",
                        "channels": attrs.get("CHANNELS", ""),
                        "uri": urljoin(base_url, attrs["URI"]) if attrs.get("URI") else "",
                    }
                )
        elif line.startswith("#EXT-X-STREAM-INF:"):
            attrs = parse_attrs(line[len("#EXT-X-STREAM-INF:") :])
            uri = ""
            j = i + 1
            while j < len(lines):
                if lines[j] and not lines[j].startswith("#"):
                    uri = lines[j]
                    break
                j += 1
            if uri:
                res = attrs.get("RESOLUTION", "")
                width = height = None
                if "x" in res:
                    try:
                        width, height = (int(x) for x in res.lower().split("x", 1))
                    except ValueError:
                        width = height = None
                codecs = attrs.get("CODECS", "")
                variants.append(
                    {
                        "kind": "video",
                        "width": width,
                        "height": height,
                        "resolution": res or (f"{width}x{height}" if width and height else ""),
                        "bandwidth": _int(attrs.get("BANDWIDTH")),
                        "average_bandwidth": _int(attrs.get("AVERAGE-BANDWIDTH")),
                        "frame_rate": _float(attrs.get("FRAME-RATE")),
                        "codecs": codecs,
                        "hdr": attrs.get("VIDEO-RANGE", "") or ("HDR" if "hdr" in codecs.lower() else ""),
                        "audio_group": attrs.get("AUDIO", ""),
                        "subtitle_group": attrs.get("SUBTITLES", ""),
                        "name": attrs.get("NAME", ""),
                        "uri": urljoin(base_url, uri),
                    }
                )
                i = j
        i += 1

    # 没有 STREAM-INF 但存在 EXT-X-MEDIA 时，仍视为 master（纯音频/多音轨场景）
    videos = variants
    audios = [m for m in medias if m["type"] == "AUDIO"]
    subtitles = [m for m in medias if m["type"] == "SUBTITLES"]
    return {"variants": videos, "audios": audios, "subtitles": subtitles, "medias": medias}


def _fmt_size(byte_count: Optional[float]) -> Optional[int]:
    if not byte_count or byte_count <= 0:
        return None
    return int(byte_count)


async def _fill_durations(variants: list[dict], headers: Optional[dict[str, str]], proxy, limit: int = 8) -> Optional[float]:
    """并发抓取各清晰度的媒体清单，得到时长与分片数。返回最大的时长。"""

    async def one(v: dict) -> Optional[float]:
        try:
            text, _ = await fetch_text(v["uri"], headers, proxy, timeout=15, retries=1)
            info = parse_hls_media(text)
            v["duration"] = info["duration"]
            v["segments"] = info["segments"]
            v["is_live"] = info["is_live"]
            if v.get("bandwidth") and info["duration"]:
                v["size_estimate"] = _fmt_size(v["bandwidth"] / 8 * info["duration"])
            return info["duration"]
        except Exception as exc:  # noqa: BLE001
            v["duration"] = None
            v["segments"] = None
            v["error"] = f"{type(exc).__name__}"
            return None

    # 按清晰度去重，避免抓取几十个变体
    picked: list[dict] = []
    seen: set[str] = set()
    for v in sorted(variants, key=lambda x: (x.get("height") or 0, x.get("bandwidth") or 0), reverse=True):
        key = v.get("resolution") or v.get("uri")
        if key in seen:
            continue
        seen.add(key)
        picked.append(v)
        if len(picked) >= limit:
            break
    if not picked:
        return None
    results = await asyncio.gather(*(one(v) for v in picked))
    durations = [d for d in results if d]
    return max(durations) if durations else None


def parse_dash_mpd(xml_text: str, base_url: str) -> dict:
    try:
        root = ET.fromstring(xml_text.encode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise ProbeError(f"MPD 解析失败: {exc}") from exc

    def tag(el) -> str:
        return el.tag.split("}")[-1]

    def find_all(el, name):
        return [c for c in el.iter() if tag(c) == name]

    mpd_duration = parse_iso_duration(root.get("mediaPresentationDuration"))
    mpd_type = (root.get("type") or "static").lower()
    is_live = mpd_type == "dynamic"

    variants: list[dict] = []
    audios: list[dict] = []
    subtitles: list[dict] = []
    period_durations: list[float] = []

    for period in find_all(root, "Period"):
        period_duration = parse_iso_duration(period.get("duration")) or mpd_duration
        if period_duration:
            period_durations.append(period_duration)
        for aset in find_all(period, "AdaptationSet"):
            mime = (aset.get("mimeType") or "").lower()
            content_type = (aset.get("contentType") or "").lower()
            lang = aset.get("lang") or ""
            reps = find_all(aset, "Representation")
            for rep in reps:
                rep_mime = (rep.get("mimeType") or mime).lower()
                is_video = content_type == "video" or rep_mime.startswith("video") or (rep.get("width") and rep.get("height"))
                is_audio = content_type == "audio" or rep_mime.startswith("audio")
                is_text = content_type == "text" or "ttml" in rep_mime or "vtt" in rep_mime or "stpp" in rep_mime
                width = _int(rep.get("width") or aset.get("width"))
                height = _int(rep.get("height") or aset.get("height"))
                bandwidth = _int(rep.get("bandwidth")) or _int(aset.get("bandwidth"))
                frame_rate = rep.get("frameRate") or aset.get("frameRate")
                fps = None
                if frame_rate:
                    fps = _float(str(frame_rate).split("/")[0]) if "/" not in str(frame_rate) else _float(str(frame_rate).split("/")[0]) / max(1.0, _float(str(frame_rate).split("/")[1]) or 1.0)
                item = {
                    "id": rep.get("id") or "",
                    "kind": "video" if is_video else ("audio" if is_audio else ("subtitle" if is_text else "other")),
                    "width": width,
                    "height": height,
                    "resolution": f"{width}x{height}" if width and height else "",
                    "bandwidth": bandwidth,
                    "frame_rate": fps,
                    "codecs": rep.get("codecs") or aset.get("codecs") or "",
                    "language": lang,
                    "name": rep.get("id") or "",
                    "audio_group": aset.get("id") or "",
                    "uri": base_url,
                    "dash_id": rep.get("id") or "",
                    "duration": period_duration,
                }
                if bandwidth and period_duration:
                    item["size_estimate"] = _fmt_size(bandwidth / 8 * period_duration)
                if item["kind"] == "video":
                    variants.append(item)
                elif item["kind"] == "audio":
                    audios.append(item)
                elif item["kind"] == "subtitle":
                    subtitles.append(item)

    duration = max(period_durations) if period_durations else mpd_duration
    variants.sort(key=lambda v: (v.get("height") or 0, v.get("bandwidth") or 0), reverse=True)
    return {
        "variants": variants,
        "audios": audios,
        "subtitles": subtitles,
        "medias": [],
        "duration": duration,
        "is_live": is_live,
    }


async def analyze(
    url: str,
    headers: Optional[dict[str, str]] = None,
    proxy=None,
    cache_minutes: int = 10,
    probe_duration: bool = True,
) -> dict:
    """抓取并解析资源清单，返回统一结构。"""
    cache_key = f"{url}|{proxy.httpx_url if proxy else 'direct'}"
    if cache_minutes > 0:
        hit = _SESSION_CACHE.get(cache_key)
        if hit and time.time() - hit[0] < cache_minutes * 60:
            cached = dict(hit[1])
            cached["cached"] = True
            return cached

    text, final_url = await fetch_text(url, headers, proxy, timeout=25, retries=2)
    head = text.lstrip()[:400].lower()
    if head.startswith("<!doctype") or head.startswith("<html"):
        raise ProbeError("返回的是网页而不是媒体清单，请确认链接是 .m3u8/.mpd 地址，或使用浏览器插件抓取真实地址")

    parsed: dict[str, Any]
    if "#EXTM3U" in text[:200] or text.lstrip().startswith("#EXTM3U"):
        if is_master_playlist(text):
            parsed = parse_hls_master(text, final_url)
            parsed["kind"] = "hls"
            parsed["duration"] = None
            parsed["is_live"] = False
            if probe_duration and parsed["variants"]:
                dur = await _fill_durations(parsed["variants"], headers, proxy)
                parsed["duration"] = dur
                parsed["is_live"] = any(v.get("is_live") for v in parsed["variants"])
            else:
                for v in parsed["variants"]:
                    v["duration"] = None
        else:
            info = parse_hls_media(text)
            parsed = {
                "kind": "hls_media",
                "variants": [
                    {
                        "kind": "video",
                        "resolution": "",
                        "width": None,
                        "height": None,
                        "bandwidth": None,
                        "frame_rate": None,
                        "codecs": "",
                        "uri": final_url,
                        "segments": info["segments"],
                        "duration": info["duration"],
                        "is_live": info["is_live"],
                    }
                ],
                "audios": [],
                "subtitles": [],
                "medias": [],
                "duration": info["duration"],
                "is_live": info["is_live"],
            }
    elif "<mpd" in text[:2000].lower():
        parsed = parse_dash_mpd(text, final_url)
        parsed["kind"] = "dash"
    else:
        # 直链文件
        parsed = {
            "kind": "direct",
            "variants": [
                {
                    "kind": "video",
                    "resolution": "",
                    "width": None,
                    "height": None,
                    "bandwidth": None,
                    "frame_rate": None,
                    "codecs": "",
                    "uri": final_url,
                    "segments": 1,
                    "duration": None,
                    "size_estimate": None,
                    "is_live": False,
                }
            ],
            "audios": [],
            "subtitles": [],
            "medias": [],
            "duration": None,
            "is_live": False,
        }

    for v in parsed["variants"]:
        v.setdefault("is_live", parsed.get("is_live", False))
        if v.get("bandwidth") and v.get("duration") and not v.get("size_estimate"):
            v["size_estimate"] = _fmt_size(v["bandwidth"] / 8 * v["duration"])

    parsed["url"] = final_url
    parsed["origin_url"] = url
    parsed["title"] = guess_title(final_url)
    parsed["fetched_at"] = int(time.time())
    parsed["warnings"] = []
    if parsed["kind"] == "hls" and not parsed["variants"]:
        parsed["warnings"].append("主清单中没有视频变体，可能只有音频或字幕")

    if cache_minutes > 0:
        _SESSION_CACHE[cache_key] = (time.time(), parsed)
    return parsed


def guess_title(url: str) -> str:
    path = urlparse(url).path
    name = path.rstrip("/").split("/")[-1] or urlparse(url).netloc
    name = re.sub(r"\.(m3u8|mpd|mp4|ts|mkv|webm|m4s)$", "", name, flags=re.I)
    name = re.sub(r"[?#].*$", "", name)
    return name or "未命名"
