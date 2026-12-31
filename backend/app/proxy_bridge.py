"""本地 HTTP 代理 → 上游 SOCKS5 桥接。

N_m3u8DL-RE 的 --custom-proxy 只接受 HTTP(S) 代理，无法直接使用 socks5。
这里在容器内起一个极小的 HTTP 代理（支持 CONNECT 隧道），把流量转发到上游 SOCKS5，
于是引擎只需连接 127.0.0.1:<port> 就能走 socks5 代理。
"""
from __future__ import annotations

import asyncio
import struct
from typing import Optional

from .config import ProxyInfo

BUF = 65536


async def _read_exact(reader: asyncio.StreamReader, n: int) -> bytes:
    data = await reader.readexactly(n)
    return data


async def socks5_open(proxy: ProxyInfo, host: str, port: int, timeout: float = 15.0) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    reader, writer = await asyncio.wait_for(asyncio.open_connection(proxy.host, proxy.port), timeout)

    methods = b"\x00\x02" if proxy.username else b"\x00"
    writer.write(b"\x05" + bytes([len(methods)]) + methods)
    await writer.drain()
    ver, method = await _read_exact(reader, 2)
    if ver != 5:
        raise OSError("上游不是 SOCKS5 服务")
    if method == 0x02:
        user = proxy.username.encode()
        pwd = proxy.password.encode()
        writer.write(b"\x01" + bytes([len(user)]) + user + bytes([len(pwd)]) + pwd)
        await writer.drain()
        _, status = await _read_exact(reader, 2)
        if status != 0x00:
            raise OSError("SOCKS5 认证失败")
    elif method != 0x00:
        raise OSError("上游 SOCKS5 不接受可用的认证方式")

    host_b = host.encode("idna") if host else b""
    try:
        host_b = host.encode("idna")
    except Exception:
        host_b = host.encode()
    writer.write(b"\x05\x01\x00\x03" + bytes([len(host_b)]) + host_b + struct.pack("!H", port))
    await writer.drain()
    ver, rep, _, atyp = await _read_exact(reader, 4)
    if ver != 5 or rep != 0:
        raise OSError(f"SOCKS5 连接失败 (code={rep})")
    if atyp == 0x01:
        await _read_exact(reader, 4 + 2)
    elif atyp == 0x03:
        length = (await _read_exact(reader, 1))[0]
        await _read_exact(reader, length + 2)
    elif atyp == 0x04:
        await _read_exact(reader, 16 + 2)
    return reader, writer


async def _pipe(src: asyncio.StreamReader, dst: asyncio.StreamWriter) -> None:
    try:
        while True:
            chunk = await src.read(BUF)
            if not chunk:
                break
            dst.write(chunk)
            await dst.drain()
    except Exception:
        pass
    finally:
        try:
            if dst.can_write_eof():
                dst.write_eof()
        except Exception:
            pass


async def _relay(a_reader, a_writer, b_reader, b_writer) -> None:
    t1 = asyncio.create_task(_pipe(a_reader, b_writer))
    t2 = asyncio.create_task(_pipe(b_reader, a_writer))
    done, pending = await asyncio.wait({t1, t2}, return_when=asyncio.FIRST_COMPLETED)
    for task in pending:
        task.cancel()
    for w in (a_writer, b_writer):
        try:
            w.close()
        except Exception:
            pass


class Socks5Bridge:
    """一次任务一个桥，进程内监听 127.0.0.1 随机端口。"""

    def __init__(self, upstream: ProxyInfo):
        self.upstream = upstream
        self._server: Optional[asyncio.AbstractServer] = None
        self.port: int = 0
        self._conns: set[asyncio.Task] = set()

    async def start(self) -> str:
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        sockets = self._server.sockets or []
        self.port = sockets[0].getsockname()[1]
        return f"http://127.0.0.1:{self.port}"

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            try:
                await self._server.wait_closed()
            except Exception:
                pass
            self._server = None
        for task in list(self._conns):
            task.cancel()

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        if task:
            self._conns.add(task)
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=30)
        except Exception:
            writer.close()
            return
        try:
            text = head.decode("latin-1")
            lines = text.split("\r\n")
            method, target, version = lines[0].split(" ", 2)
            if method.upper() == "CONNECT":
                host, _, port_s = target.rpartition(":")
                port = int(port_s)
                up_r, up_w = await socks5_open(self.upstream, host.strip("[]"), port)
                writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                await writer.drain()
                await _relay(reader, writer, up_r, up_w)
                return

            # 绝对 URI 形式的普通请求：改写请求行后隧道转发
            if not target.lower().startswith("http://"):
                writer.write(b"HTTP/1.1 400 Bad Request\r\n\r\n")
                await writer.drain()
                writer.close()
                return
            from urllib.parse import urlparse

            p = urlparse(target)
            host = p.hostname or ""
            port = p.port or 80
            path = p.path or "/"
            if p.query:
                path += "?" + p.query
            up_r, up_w = await socks5_open(self.upstream, host, port)
            new_head = "\r\n".join([f"{method} {path} {version}"] + [ln for ln in lines[1:] if ln and not ln.lower().startswith("proxy-connection")])
            up_w.write((new_head + "\r\n\r\n").encode("latin-1"))
            await up_w.drain()
            await _relay(reader, writer, up_r, up_w)
        except Exception:
            try:
                writer.write(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
                await writer.drain()
            except Exception:
                pass
            try:
                writer.close()
            except Exception:
                pass
        finally:
            if task:
                self._conns.discard(task)
