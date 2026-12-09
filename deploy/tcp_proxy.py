"""Small stable TCP proxy used for zero-downtime Hetzner API releases.

The proxy owns the host's public backend port while release containers run on an
internal Docker network. Each new client connection reads TARGET_FILE, so an
atomic file rename switches new traffic without restarting the proxy or
interrupting connections already draining through the previous release.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
from pathlib import Path

TARGET_FILE = Path(os.getenv("WTP_PROXY_TARGET_FILE", "/run/wtp-api-proxy/target"))
TARGET_PORT = int(os.getenv("WTP_PROXY_TARGET_PORT", "8006"))
LISTEN_HOST = os.getenv("WTP_PROXY_LISTEN_HOST", "0.0.0.0")
LISTEN_PORT = int(os.getenv("WTP_PROXY_LISTEN_PORT", "8006"))
CONNECT_TIMEOUT_SECONDS = float(os.getenv("WTP_PROXY_CONNECT_TIMEOUT", "3"))


async def _copy(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(64 * 1024):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        with contextlib.suppress(Exception):
            writer.write_eof()


async def _handle(
    client_reader: asyncio.StreamReader,
    client_writer: asyncio.StreamWriter,
) -> None:
    backend_writer: asyncio.StreamWriter | None = None
    try:
        target = TARGET_FILE.read_text(encoding="utf-8").strip()
        if not target or any(character.isspace() for character in target):
            raise ValueError("invalid proxy target")
        backend_reader, backend_writer = await asyncio.wait_for(
            asyncio.open_connection(target, TARGET_PORT),
            timeout=CONNECT_TIMEOUT_SECONDS,
        )
        await asyncio.gather(
            _copy(client_reader, backend_writer),
            _copy(backend_reader, client_writer),
        )
    except Exception as exc:
        print(f"proxy connection failed: {exc}", flush=True)
        if backend_writer is None:
            body = b"Service temporarily unavailable\n"
            response = (
                b"HTTP/1.1 503 Service Unavailable\r\n"
                b"Content-Type: text/plain; charset=utf-8\r\n"
                b"Connection: close\r\n"
                b"Content-Length: "
                + str(len(body)).encode("ascii")
                + b"\r\n\r\n"
                + body
            )
            with contextlib.suppress(Exception):
                client_writer.write(response)
                await client_writer.drain()
    finally:
        if backend_writer is not None:
            backend_writer.close()
            with contextlib.suppress(Exception):
                await backend_writer.wait_closed()
        client_writer.close()
        with contextlib.suppress(Exception):
            await client_writer.wait_closed()


async def _main() -> None:
    server = await asyncio.start_server(_handle, LISTEN_HOST, LISTEN_PORT)
    addresses = ", ".join(str(sock.getsockname()) for sock in server.sockets or [])
    print(f"wtp api proxy listening on {addresses}", flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(_main())
