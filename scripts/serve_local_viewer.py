#!/usr/bin/env python3
"""Máy chủ HTTP cục bộ thuần thư viện chuẩn để chạy Dalat 3D Simulation v2.0 offline 1-click."""

from __future__ import annotations

import argparse
import functools
import http.server
import mimetypes
import os
import pathlib
import re
import socket
import socketserver
import threading
import webbrowser

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent

# Đảm bảo đúng MIME type cho GLB, JS module, JSON trên Windows Registry cũ
mimetypes.add_type("model/gltf-binary", ".glb")
mimetypes.add_type("model/gltf+json", ".gltf")
mimetypes.add_type("application/javascript; charset=utf-8", ".js")
mimetypes.add_type("application/json; charset=utf-8", ".json")
mimetypes.add_type("text/css; charset=utf-8", ".css")
mimetypes.add_type("image/webp", ".webp")


class OfflineRangeHTTPHandler(http.server.SimpleHTTPRequestHandler):
    """Hỗ trợ HTTP Range (206 Partial Content) và tắt log ồn ào khi streaming hàng trăm tile GLB."""

    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:
        return

    def end_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def send_head(self):
        path = self.translate_path(self.path)
        if os.path.isdir(path):
            return super().send_head()
        ctype = self.guess_type(path)
        try:
            f = open(path, "rb")
        except OSError:
            self.send_error(404, "File not found")
            return None

        try:
            fs = os.fstat(f.fileno())
            size = fs.st_size
            range_hdr = self.headers.get("Range")
            if range_hdr:
                m = re.match(r"bytes=(\d+)-(\d*)", range_hdr)
                if m:
                    start = int(m.group(1))
                    end = int(m.group(2)) if m.group(2) else size - 1
                    end = min(end, size - 1)
                    if start <= end and start < size:
                        length = end - start + 1
                        self.send_response(206)
                        self.send_header("Content-Type", ctype)
                        self.send_header("Accept-Ranges", "bytes")
                        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                        self.send_header("Content-Length", str(length))
                        self.end_headers()
                        f.seek(start)
                        return _LimitedFile(f, length)

            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(size))
            self.end_headers()
            return f
        except Exception:
            f.close()
            raise


class _LimitedFile:
    def __init__(self, f, remaining: int) -> None:
        self._f = f
        self._remaining = remaining

    def read(self, n: int = -1) -> bytes:
        if self._remaining <= 0:
            return b""
        to_read = self._remaining if (n is None or n < 0) else min(n, self._remaining)
        data = self._f.read(to_read)
        self._remaining -= len(data)
        return data

    def close(self) -> None:
        self._f.close()


class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def find_available_port(preferred: int = 8088, attempts: int = 12) -> int:
    for p in range(preferred, preferred + attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Chạy máy chủ Dalat 3D Simulation v2.0 offline")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8088)
    ap.add_argument("--no-browser", action="store_true", help="Không tự mở trình duyệt mặc định")
    ap.add_argument("--check-only", action="store_true", help="Khởi tạo thử rồi thoát ngay (dùng cho smoke test)")
    args = ap.parse_args()

    port = find_available_port(args.port)
    handler = functools.partial(OfflineRangeHTTPHandler, directory=str(REPO_ROOT))
    server = ThreadingHTTPServer((args.host, port), handler)
    actual_port = server.server_address[1]
    url = f"http://{args.host}:{actual_port}/"

    print("============================================================")
    print("  DALAT 3D SIMULATION v2.0 - MAY CHU VIEWER OFFLINE")
    print(f"  Thu muc goc : {REPO_ROOT}")
    print(f"  Dia chi web : {url}")
    print("  Nhan Ctrl+C trong cua so nay de tat may chu.")
    print("============================================================", flush=True)

    if args.check_only:
        server.server_close()
        return 0

    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDang dong may chu Dalat 3D...", flush=True)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
