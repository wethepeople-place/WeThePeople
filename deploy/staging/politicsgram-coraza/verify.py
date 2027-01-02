"""Verify the loopback Coraza stage against synthetic PoliticsGram requests."""

import base64
import hashlib
import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ORIGIN = "https://politicsgram.com"
UPLOAD_PATH = "/v1/discussions/123/video-summary-upload"
WEBHOOK_PATH = "/creator/videos/webhooks/cloudflare-stream"
WS_PATH = "/messages/ws"
MARKER = "PoliticsGram synthetic detection marker"


class ApiFixture(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def reply(self, status, headers=None, body=b""):
        self.send_response(status)
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self.reply(200, {"Content-Type": "application/json"}, b'{"ok":true}')
        elif self.path == "/auth/me":
            self.reply(401, {"Cache-Control": "no-store"})
        elif self.path == "/auth/oauth/google/start":
            self.reply(302, {"Location": "https://example.net/synthetic-oauth"})
        elif self.path == WS_PATH:
            key = self.headers["Sec-WebSocket-Key"]
            accept = hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
            self.reply(101, {
                "Connection": "Upgrade",
                "Upgrade": "websocket",
                "Sec-WebSocket-Accept": base64.b64encode(accept).decode(),
            }, b"\x81\x07fixture")
        else:
            self.reply(404)

    def do_OPTIONS(self):
        self.reply(200, {
            "Access-Control-Allow-Origin": ORIGIN,
            "Access-Control-Allow-Credentials": "true",
            "Access-Control-Allow-Headers": "content-type,x-wtp-browser-session",
        })

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        self.reply(204 if self.path == WEBHOOK_PATH else 200, {
            "X-Fixture-Body-Digest": hashlib.sha256(body).hexdigest(),
        })


def request(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request(method, path, body, headers or {})
        result = conn.getresponse()
        return result.status, {key.lower(): value for key, value in result.headers.items()}, result.read()
    finally:
        conn.close()


def wait_for_stage(process, port):
    for _ in range(80):
        if process.poll() is not None:
            raise RuntimeError("Coraza fixture proxy exited during startup")
        try:
            if request(port, "GET", "/health")[0] == 200:
                return
        except OSError:
            pass
        time.sleep(0.25)
    raise RuntimeError("Coraza fixture proxy never became ready")


def check_limit(port, path, length):
    with socket.create_connection(("127.0.0.1", port), timeout=5) as conn:
        conn.sendall((
            f"POST {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
            f"Content-Length: {length}\r\nExpect: 100-continue\r\nConnection: close\r\n\r\n"
        ).encode())
        with conn.makefile("rb") as stream:
            assert b" 413 " in stream.readline(256), f"{path} did not retain its body limit"


def check_body(port, path, content_type, body, status=200, headers=None):
    result, response_headers, _ = request(port, "POST", path, body, {
        "Content-Type": content_type,
        **(headers or {}),
    })
    assert result == status, f"{path}: expected {status}, got {result}"
    digest = hashlib.sha256(body).hexdigest()
    assert response_headers.get("x-fixture-body-digest") == digest, f"{path}: upstream body changed"


def check_websocket(port):
    key = base64.b64encode(os.urandom(16)).decode()
    with socket.create_connection(("127.0.0.1", port), timeout=5) as conn:
        conn.sendall((
            f"GET {WS_PATH} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
            "Connection: Upgrade\r\nUpgrade: websocket\r\n"
            f"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: {key}\r\n\r\n"
        ).encode())
        with conn.makefile("rb") as stream:
            assert b" 101 " in stream.readline(256), "WebSocket did not upgrade"
            while stream.readline(1024) not in (b"\r\n", b""):
                pass
            assert stream.read(9) == b"\x81\x07fixture", "WebSocket frame did not reach the client"


def verify_requests(port):
    assert request(port, "GET", "/health")[0] == 200
    status, headers, _ = request(port, "GET", "/auth/me")
    assert status == 401 and headers["cache-control"] == "no-store"
    status, headers, _ = request(port, "GET", "/auth/oauth/google/start")
    assert status == 302 and headers["location"] == "https://example.net/synthetic-oauth"
    status, headers, _ = request(port, "OPTIONS", "/auth/login", headers={
        "Origin": ORIGIN,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type,x-wtp-browser-session",
    })
    assert status == 200 and headers["access-control-allow-origin"] == ORIGIN

    check_body(port, "/auth/login", "application/json", b'{"email":"stage@example.net","password":"fixture"}')
    check_body(port, WEBHOOK_PATH, "application/json", b'{"fixture":"webhook"}', status=204)
    image = json.dumps({"image_base64": "YWFh" * 100_000}).encode()
    check_body(port, "/discussions/images", "application/json", image)
    boundary = "PoliticsGramFixture"
    upload = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="fixture.mp4"\r\n'
        'Content-Type: video/mp4\r\n\r\n'
    ).encode() + b"x" * 300_000 + f"\r\n--{boundary}--\r\n".encode()
    check_body(port, UPLOAD_PATH, f"multipart/form-data; boundary={boundary}", upload)
    check_limit(port, "/auth/login", 12_582_913)
    check_limit(port, UPLOAD_PATH, 117_440_513)
    check_websocket(port)

    header = {"X-PoliticsGram-WAF-Probe": "staging-check"}
    assert request(port, "GET", "/health", headers=header)[0] == 200
    check_body(port, UPLOAD_PATH, f"multipart/form-data; boundary={boundary}", upload, headers=header)


def main():
    binary = Path(sys.argv[1]).resolve()
    config = Path(__file__).with_name("Caddyfile").resolve()
    with ThreadingHTTPServer(("127.0.0.1", 0), ApiFixture) as fixture, tempfile.TemporaryDirectory() as work:
        threading.Thread(target=fixture.serve_forever, daemon=True).start()
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        env = {
            **os.environ,
            "PG_WAF_PORT": str(port),
            "PG_WAF_FIXTURE_PORT": str(fixture.server_port),
            "XDG_CONFIG_HOME": work,
            "XDG_DATA_HOME": work,
        }
        with tempfile.TemporaryFile() as stage_log:
            process = subprocess.Popen(
                [str(binary), "run", "--config", str(config), "--adapter", "caddyfile"],
                env=env, stdout=stage_log, stderr=subprocess.STDOUT,
            )
            try:
                wait_for_stage(process, port)
                verify_requests(port)
            finally:
                process.terminate()
                process.wait(timeout=10)
                fixture.shutdown()
            stage_log.seek(0)
            events = []
            for line in stage_log:
                try:
                    events.append(json.loads(line))
                except ValueError:
                    continue
            matches = sum(MARKER in event.get("msg", "") for event in events)
            assert matches == 2, f"Expected two detection-only marker matches, got {matches}"
    print("Coraza detected both synthetic markers without blocking either request.")
    print("Health, auth, OAuth redirect, CORS, webhook, WebSocket, large JSON, multipart, and body limits passed.")


if __name__ == "__main__":
    main()
