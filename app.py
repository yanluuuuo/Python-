"""Run the application on loopback; never expose the webcam API to the LAN."""

import argparse
import logging
import socket
import threading
import webbrowser
from pathlib import Path

from fitmirror.web import MAX_FRAME_BYTES, create_app


def main():
    parser = argparse.ArgumentParser(description="FitMirror 深蹲姿态训练助手")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("端口须在 1024 至 65535 之间")
    with socket.socket() as sock:
        if sock.connect_ex(("127.0.0.1", args.port)) == 0:
            print(f"端口 {args.port} 已被占用。请关闭旧窗口，或使用 --port 8766。")
            return 1
    data_dir = Path(__file__).resolve().parent / "data"
    data_dir.mkdir(exist_ok=True)
    logging.basicConfig(filename=data_dir / "application.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8")
    url = f"http://127.0.0.1:{args.port}"
    print(f"FitMirror 已启动：{url}\n请保持此窗口开启，按 Ctrl+C 退出。")
    if not args.no_browser:
        timer = threading.Timer(1.5, webbrowser.open, args=(url,))
        timer.daemon = True
        timer.start()
    from waitress import serve
    try:
        serve(create_app(data_dir), host="127.0.0.1", port=args.port, threads=4,
              # Waitress rejects >= its limit; Flask accepts exactly 1 MiB.
              max_request_body_size=MAX_FRAME_BYTES + 1, inbuf_overflow=MAX_FRAME_BYTES + 1)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
