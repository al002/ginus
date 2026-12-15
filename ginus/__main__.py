"""Sidecar entry point.

The desktop host spawns this process, reads one JSON ``ready`` line from
stdout with the bound port, and later writes ``{"type": "shutdown"}`` to stdin
(or simply exits, closing the pipe) to stop the service.
"""

import argparse
import asyncio
import errno
import json
import logging
import socket
import sys
import threading
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from ginus.api.app import PROTOCOL_VERSION, create_app
from ginus.api.websocket.schemas import MAX_MESSAGE_CHARS


class SidecarServer(uvicorn.Server):
    async def shutdown(self, sockets=None) -> None:
        if isinstance(self.config.app, FastAPI):
            self.config.app.state.ready = False
        await super().shutdown(sockets=sockets)


async def run(args):
    listener = _bind_listener(args.host, args.port)
    port = listener.getsockname()[1]
    app = create_app(args.app_data, port)
    server = SidecarServer(
        uvicorn.Config(
            app,
            log_level="info",
            access_log=False,
            ws_max_size=MAX_MESSAGE_CHARS * 12 + 1024,
        )
    )
    loop = asyncio.get_running_loop()
    threading.Thread(
        target=_watch_stdin, args=(loop, server), name="ginus-host-watch", daemon=True
    ).start()
    task = asyncio.create_task(server.serve(sockets=[listener]))
    try:
        while not server.started:
            if task.done():
                await task
                raise RuntimeError("Server exited before ready")
            await asyncio.sleep(0.05)
        print(
            json.dumps(
                {
                    "type": "ready",
                    "port": port,
                    "protocol_version": PROTOCOL_VERSION,
                }
            ),
            flush=True,
        )
        await task
    finally:
        listener.close()


def _bind_listener(host: str, port: int) -> socket.socket:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform == "win32":
            # Windows SO_REUSEADDR permits multiple listeners on one address.
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            # Allow prompt restarts while closed connections sit in TIME_WAIT.
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((host, port))
    except OSError as error:
        listener.close()
        if error.errno == errno.EADDRINUSE:
            raise RuntimeError(
                f"地址 {host}:{port} 无法绑定，可能已有服务正在监听或连接尚未完全关闭"
            ) from error
        raise
    listener.listen(128)
    listener.setblocking(False)
    return listener


def _watch_stdin(loop: asyncio.AbstractEventLoop, server: uvicorn.Server) -> None:
    """Shut the server down on a ``shutdown`` line or stdin EOF."""
    try:
        for line in sys.stdin:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if isinstance(message, dict) and message.get("type") == "shutdown":
                break
    except (OSError, UnicodeError):
        pass
    finally:
        # EOF, a shutdown command and a broken pipe all mean the host is gone.
        loop.call_soon_threadsafe(setattr, server, "should_exit", True)


def main():
    parser = argparse.ArgumentParser(description="Ginus local sidecar service")
    parser.add_argument("--app-data", type=Path, required=True)
    parser.add_argument("--host", choices=["127.0.0.1"], default="127.0.0.1")
    parser.add_argument(
        "--port",
        type=int,
        default=8765,
        help="TCP port; pass 0 to let the OS choose and read it from the ready line",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    try:
        asyncio.run(run(args))
    except Exception as error:  # noqa: BLE001 - report startup failures to the host
        print(json.dumps({"type": "error", "message": str(error)}), flush=True)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
