"""Start the real DeskFlow Flask server locally and capture screen_1/2/3.png via Chrome headless."""

import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app as deskflow_app

CHROME_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class SimpleCDPClient:
    """Minimal RFC 6455 WebSocket client for Chrome DevTools Protocol."""

    def __init__(self, ws_url: str):
        assert ws_url.startswith("ws://")
        rest = ws_url[5:]
        host_port, path = rest.split("/", 1)
        host, port_str = host_port.split(":")
        self.sock = socket.create_connection((host, int(port_str)), timeout=15)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET /{path} HTTP/1.1\r\n"
            f"Host: {host_port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode("ascii"))
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.sock.recv(4096)
        self.extra = buf.split(b"\r\n\r\n", 1)[1]
        self.msg_id = 0

    def _recv_exact(self, n: int) -> bytes:
        data = bytearray()
        if self.extra:
            take = min(n, len(self.extra))
            data.extend(self.extra[:take])
            self.extra = self.extra[take:]
        while len(data) < n:
            chunk = self.sock.recv(n - len(data))
            if not chunk:
                raise EOFError("WebSocket closed")
            data.extend(chunk)
        return bytes(data)

    def _send_frame(self, payload: bytes):
        mask = os.urandom(4)
        header = bytearray([0x81])
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def _recv_frame(self) -> str:
        while True:
            b1, b2 = self._recv_exact(2)
            opcode = b1 & 0x0F
            masked = bool(b2 & 0x80)
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._recv_exact(8))[0]
            mask = self._recv_exact(4) if masked else b""
            payload = self._recv_exact(length)
            if masked:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 0x8:
                raise EOFError("WebSocket close frame")
            if opcode in (0x1, 0x0):
                return payload.decode("utf-8")

    def call(self, method: str, params: dict = None) -> dict:
        self.msg_id += 1
        cid = self.msg_id
        msg = json.dumps({"id": cid, "method": method, "params": params or {}})
        self._send_frame(msg.encode("utf-8"))
        while True:
            raw = self._recv_frame()
            obj = json.loads(raw)
            if obj.get("id") == cid:
                if "error" in obj:
                    raise RuntimeError(f"CDP error for {method}: {obj['error']}")
                return obj.get("result", {})

    def eval_js(self, expr: str):
        res = self.call("Runtime.evaluate", {"expression": expr, "returnByValue": True})
        return res.get("result", {}).get("value")

    def close(self):
        self.sock.close()


def wait_for_ready(cdp: SimpleCDPClient, expected_substr: str, timeout: float = 10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        ready = cdp.eval_js("document.readyState")
        text = cdp.eval_js("document.body ? document.body.innerText : ''") or ""
        if ready == "complete" and expected_substr in text:
            return
        time.sleep(0.2)
    raise TimeoutError(f"Timed out waiting for '{expected_substr}'")


def save_screenshot(cdp: SimpleCDPClient, out_path: Path):
    res = cdp.call("Page.captureScreenshot", {"format": "png", "fromSurface": True})
    out_path.write_bytes(base64.b64decode(res["data"]))


def main():
    runtime_passcode = secrets.token_urlsafe(12)
    os.environ["DESKFLOW_DEMO_PASSCODE"] = runtime_passcode

    app_port = find_free_port()
    cdp_port = find_free_port()

    server = make_server("127.0.0.1", app_port, deskflow_app.app)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    user_data_dir = tempfile.mkdtemp(prefix="deskflow_chrome_")
    chrome_log = tempfile.NamedTemporaryFile(delete=False, suffix=".log")
    chrome_proc = subprocess.Popen(
        [
            CHROME_PATH,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--window-size=1280,920",
            f"--remote-debugging-port={cdp_port}",
            "--remote-debugging-address=127.0.0.1",
            "--remote-allow-origins=*",
            f"--user-data-dir={user_data_dir}",
            f"http://127.0.0.1:{app_port}/login",
        ],
        stdout=chrome_log,
        stderr=subprocess.STDOUT,
    )

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    try:
        ws_url = None
        last_err = None
        for _ in range(40):
            try:
                with opener.open(f"http://127.0.0.1:{cdp_port}/json", timeout=2) as r:
                    targets = json.loads(r.read().decode("utf-8"))
                page_targets = [t for t in targets if t.get("type") == "page"]
                if page_targets:
                    ws_url = page_targets[0]["webSocketDebuggerUrl"]
                    break
            except Exception as exc:
                last_err = exc
                time.sleep(0.25)

        if not ws_url:
            chrome_log.close()
            log_text = Path(chrome_log.name).read_text(errors="replace")
            raise RuntimeError(f"Could not connect to Chrome DevTools ({last_err}). Log: {log_text}")

        cdp = SimpleCDPClient(ws_url)
        try:
            cdp.call("Page.enable")
            cdp.call("Runtime.enable")
            cdp.call(
                "Emulation.setDeviceMetricsOverride",
                {"width": 1280, "height": 920, "deviceScaleFactor": 1, "mobile": False},
            )

            # Screen 1: Login page (leave fields blank or fill email? Capture clean Login screen)
            wait_for_ready(cdp, "Sign in to DeskFlow")
            save_screenshot(cdp, ROOT / "screen_1.png")
            print("Captured screen_1.png")

            # Log in as owner@a.example.com for Screen 2 (Owner queue with Private Code column)
            js_login = f"""
            (() => {{
              document.getElementById('email').value = 'owner@a.example.com';
              document.getElementById('passcode').value = {json.dumps(runtime_passcode)};
              document.querySelector('form').submit();
              return true;
            }})()
            """
            cdp.eval_js(js_login)
            wait_for_ready(cdp, "Maple Tutors – Request Desk")
            save_screenshot(cdp, ROOT / "screen_2.png")
            print("Captured screen_2.png")

            # Sign out and log in as staff@a.example.com for Screen 3 (Staff detail + AI Helper without Private Code)
            cdp.eval_js("document.querySelector('form[action=\"/logout\"]').submit();")
            wait_for_ready(cdp, "Sign in to DeskFlow")
            js_staff_login = f"""
            (() => {{
              document.getElementById('email').value = 'staff@a.example.com';
              document.getElementById('passcode').value = {json.dumps(runtime_passcode)};
              document.querySelector('form').submit();
              return true;
            }})()
            """
            cdp.eval_js(js_staff_login)
            wait_for_ready(cdp, "Maple Tutors – Request Desk")

            # Open record A-1 and run AI Helper for Screen 3
            cdp.eval_js("window.location.href = '/requests/A-1';")
            wait_for_ready(cdp, "Request A-1")
            cdp.eval_js("document.querySelector('form[action$=\"/ai-helper\"]').submit();")
            wait_for_ready(cdp, "Suggested Draft Reply")
            save_screenshot(cdp, ROOT / "screen_3.png")
            print("Captured screen_3.png")
        finally:
            cdp.close()
    finally:
        chrome_proc.terminate()
        try:
            chrome_proc.wait(timeout=5)
        except Exception:
            chrome_proc.kill()
        server.shutdown()
        shutil.rmtree(user_data_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
