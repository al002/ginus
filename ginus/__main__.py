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

from ginus.api.app import PROTOCOL_VERSION, create_app


async def run(args):
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform == "win32":
            # Windows SO_REUSEADDR permits multiple listeners on the same address.
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            # Allow prompt restarts when closed connections remain in TIME_WAIT.
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((args.host, args.port))
    except OSError as error:
        listener.close()
        if error.errno == errno.EADDRINUSE:
            raise RuntimeError(
                f"地址 {args.host}:{args.port} 无法绑定，可能已有服务正在监听或连接尚未完全关闭"
            ) from error
        raise
    listener.listen(128)
    listener.setblocking(False)
    port = listener.getsockname()[1]
    app = create_app(args.app_data, port)
    server = uvicorn.Server(
        uvicorn.Config(app, log_level="info", access_log=False, ws_max_size=65536)
    )
    loop = asyncio.get_running_loop()

    def watch_host():
        # 宿主关闭 stdin 或退出时，触发 server 正常关闭。
        for line in sys.stdin:
            if json.loads(line).get("type") == "shutdown":
                break
        loop.call_soon_threadsafe(setattr, server, "should_exit", True)

    threading.Thread(target=watch_host, daemon=True).start()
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--app-data", type=Path, required=True)
    parser.add_argument("--host", choices=["127.0.0.1"], default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    try:
        asyncio.run(run(args))
    except Exception as error:  # noqa: BLE001 - report startup failures to the host
        print(json.dumps({"type": "error", "message": str(error)}), flush=True)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
