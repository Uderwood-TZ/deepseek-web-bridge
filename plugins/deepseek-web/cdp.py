"""Small standard-library client for a loopback Chromium DevTools endpoint."""

import base64
import hashlib
import json
import os
import socket
import struct
import urllib.request
from urllib.parse import urlsplit


class CdpError(RuntimeError):
    pass


def get_json(port, path):
    # Do not use the user's configured HTTP proxy for the loopback service.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f"http://127.0.0.1:{port}{path}", timeout=5) as response:
        return json.load(response)


class WebSocket:
    def __init__(self, url):
        parsed = urlsplit(url)
        if parsed.scheme != "ws" or parsed.hostname not in ("127.0.0.1", "localhost"):
            raise CdpError("Refusing a non-loopback DevTools endpoint.")
        self.sock = socket.create_connection(("127.0.0.1", parsed.port), timeout=15)
        self.sock.settimeout(15)
        self.buffer = bytearray()
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        path = parsed.path + (("?" + parsed.query) if parsed.query else "")
        request = (
            f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{parsed.port}\r\n"
            f"Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        )
        try:
            self.sock.sendall(request.encode("ascii"))
            while b"\r\n\r\n" not in self.buffer:
                self._receive()
                if len(self.buffer) > 32_768:
                    raise CdpError("Oversized WebSocket handshake.")
            header, remaining = self.buffer.split(b"\r\n\r\n", 1)
            self.buffer = bytearray(remaining)
            lines = header.decode("iso-8859-1").split("\r\n")
            headers = dict(line.split(":", 1) for line in lines[1:] if ":" in line)
            expected = base64.b64encode(hashlib.sha1(
                (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")
            ).digest()).decode("ascii")
            if " 101 " not in lines[0] or next(
                (value.strip() for name, value in headers.items()
                 if name.lower() == "sec-websocket-accept"), None
            ) != expected:
                raise CdpError("DevTools WebSocket handshake was rejected.")
        except Exception:
            self.sock.close()
            raise

    def _receive(self):
        chunk = self.sock.recv(65536)
        if not chunk:
            raise CdpError("DevTools connection closed.")
        self.buffer.extend(chunk)

    def _read(self, size):
        while len(self.buffer) < size:
            self._receive()
        value = bytes(self.buffer[:size])
        del self.buffer[:size]
        return value

    def send(self, payload, opcode=1):
        if isinstance(payload, str):
            payload = payload.encode("utf-8")
        size = len(payload)
        if size < 126:
            header = bytes([0x80 | opcode, 0x80 | size])
        elif size < 65536:
            header = bytes([0x80 | opcode, 0xFE]) + struct.pack("!H", size)
        else:
            header = bytes([0x80 | opcode, 0xFF]) + struct.pack("!Q", size)
        mask = os.urandom(4)
        masked = bytes(value ^ mask[index % 4] for index, value in enumerate(payload))
        self.sock.sendall(header + mask + masked)

    def receive(self):
        chunks = []
        total = 0
        while True:
            first, second = self._read(2)
            final = bool(first & 0x80)
            opcode = first & 0x0F
            size = second & 0x7F
            if size == 126:
                size = struct.unpack("!H", self._read(2))[0]
            elif size == 127:
                size = struct.unpack("!Q", self._read(8))[0]
            if size > 8_000_000 or total + size > 8_000_000:
                raise CdpError("DevTools response too large.")
            if second & 0x80:
                mask = self._read(4)
                data = bytes(value ^ mask[index % 4] for index, value in enumerate(self._read(size)))
            else:
                data = self._read(size)
            if opcode == 8:
                raise CdpError("DevTools closed the connection.")
            if opcode == 9:
                self.send(data, 10)
                continue
            if opcode == 10:
                continue
            if opcode not in (0, 1):
                raise CdpError("Unexpected DevTools frame.")
            chunks.append(data)
            total += len(data)
            if final:
                return b"".join(chunks).decode("utf-8")

    def close(self):
        try:
            self.send(b"", 8)
        except OSError:
            pass
        finally:
            self.sock.close()


class CDP:
    def __init__(self, port):
        self.port = port
        pages = get_json(port, "/json/list")
        candidates = [
            page for page in pages if page.get("type") == "page"
            and urlsplit(page.get("url", "")).scheme == "https"
            and urlsplit(page.get("url", "")).hostname == "chat.deepseek.com"
        ]
        if len(candidates) != 1:
            raise CdpError("Expected exactly one official DeepSeek chat page.")
        self.socket = WebSocket(candidates[0]["webSocketDebuggerUrl"])
        self.counter = 0

    def request(self, method, params=None):
        self.counter += 1
        current = self.counter
        self.socket.send(json.dumps({"id": current, "method": method, "params": params or {}}))
        while True:
            result = json.loads(self.socket.receive())
            if result.get("id") != current:
                continue
            if "error" in result:
                raise CdpError(f"CDP {method}: {result['error'].get('message', 'failed')}")
            return result.get("result", {})

    def evaluate(self, expression):
        result = self.request("Runtime.evaluate", {
            "expression": """(() => {
                if (location.protocol !== "https:" ||
                    location.hostname !== "chat.deepseek.com")
                    throw new Error("Unexpected DeepSeek page origin");
                return (""" + expression + """);
            })()""",
            "returnByValue": True, "awaitPromise": True,
        })
        if "exceptionDetails" in result:
            raise CdpError("DeepSeek page verification or DOM action failed.")
        return result.get("result", {}).get("value")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.socket.close()
