"""带代理的 HTTP 抓取工具（HLS/DASH 清单、代理连通性测试）。"""
from __future__ import annotations

import asyncio
import time
from typing import Optional

import httpx

from .config import DEFAULT_UA, ProxyInfo


def build_headers(url: str, extra: Optional[dict[str, str]] = None, ua: str = DEFAULT_UA) -> dict[str, str]:
    headers = {
        "User-Agent": ua,
        "Accept": "*/*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    if extra:
        for k, v in extra.items():
            if v is None:
                continue
            low = k.lower()
            if low in ("host", "content-length", "connection", "accept-encoding"):
                continue
            headers[k] = str(v)
    if not any(k.lower() == "referer" for k in headers):
        # 很多站点的分片校验 Referer，缺省用源站根地址
        try:
            from urllib.parse import urlparse

            p = urlparse(url)
            if p.scheme and p.netloc:
                headers["Referer"] = f"{p.scheme}://{p.netloc}/"
        except Exception:
            pass
    return headers


def _client(proxy: Optional[ProxyInfo], timeout: float = 20.0) -> httpx.AsyncClient:
    kwargs: dict = {
        "timeout": httpx.Timeout(timeout, connect=min(10.0, timeout)),
        "follow_redirects": True,
        "verify": False,
        "headers": {},
    }
    if proxy is not None:
        kwargs["proxy"] = proxy.httpx_url
        kwargs["transport"] = httpx.AsyncHTTPTransport(retries=1, verify=False, proxy=proxy.httpx_url)
    return httpx.AsyncClient(**kwargs)


async def fetch_text(
    url: str,
    headers: Optional[dict[str, str]] = None,
    proxy: Optional[ProxyInfo] = None,
    timeout: float = 20.0,
    retries: int = 2,
) -> tuple[str, str]:
    """返回 (文本, 最终 URL)。失败抛出最后一次异常。"""
    last_exc: Optional[Exception] = None
    for attempt in range(retries + 1):
        try:
            async with _client(proxy, timeout) as client:
                resp = await client.get(url, headers=build_headers(url, headers))
                resp.raise_for_status()
                return resp.text, str(resp.url)
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt < retries:
                await asyncio.sleep(0.4 * (attempt + 1))
    assert last_exc is not None
    raise last_exc


async def fetch_bytes(
    url: str,
    headers: Optional[dict[str, str]] = None,
    proxy: Optional[ProxyInfo] = None,
    timeout: float = 20.0,
) -> tuple[bytes, str, dict[str, str]]:
    async with _client(proxy, timeout) as client:
        resp = await client.get(url, headers=build_headers(url, headers))
        resp.raise_for_status()
        return resp.content, str(resp.url), dict(resp.headers)


async def test_proxy(proxy: Optional[ProxyInfo], timeout: float = 12.0) -> dict:
    """通过代理访问一个轻量回显服务，返回出口 IP 与耗时。"""
    started = time.perf_counter()
    try:
        async with _client(proxy, timeout) as client:
            if proxy is None:
                resp = await client.get("https://api.ipify.org?format=json")
            else:
                resp = await client.get("https://api.ipify.org?format=json")
            resp.raise_for_status()
            ip = ""
            try:
                ip = resp.json().get("ip", "")
            except Exception:
                ip = resp.text.strip()[:64]
        elapsed = int((time.perf_counter() - started) * 1000)
        return {"ok": True, "ip": ip, "latency_ms": elapsed, "proxy": proxy.display if proxy else "直连"}
    except Exception as exc:  # noqa: BLE001
        elapsed = int((time.perf_counter() - started) * 1000)
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}", "latency_ms": elapsed, "proxy": proxy.display if proxy else "直连"}
