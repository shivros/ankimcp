"""In-process client helpers for the legacy AnkiMCP transports.

These helpers drive a real ``SimpleHTTPServer`` bound to an ephemeral loopback
port with the mock Anki interface used by the test suite. They are shared by
the fixture capture step and the contract replay tests so both exercise the
same client code.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import re
import socket
from typing import Any, Dict, Iterator, List, Tuple

from ankimcp.simple_http_server import SimpleHTTPServer
from tests.test_utils import MockAnkiInterface

SESSION_PATH = re.compile(r"^/messages\?session_id=(?P<session>[0-9a-f-]+)$")


@contextlib.contextmanager
def serve(anki: MockAnkiInterface) -> Iterator[int]:
    """Start the legacy HTTP server on an ephemeral port; yield the port."""
    server = SimpleHTTPServer(anki, host="127.0.0.1", port=0)
    server.start()
    assert server.server is not None
    port = int(server.server.server_address[1])
    try:
        yield port
    finally:
        server.stop()


def post_json(port: int, payload: Any, timeout: float = 10.0) -> Tuple[int, Any]:
    """POST a JSON (or raw string) payload to /mcp and return status/body."""
    body = payload if isinstance(payload, str) else json.dumps(payload)
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request(
            "POST",
            "/mcp",
            body=body.encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        response = conn.getresponse()
        raw = response.read().decode("utf-8")
        return response.status, json.loads(raw)
    finally:
        conn.close()


def get_json(port: int, path: str, timeout: float = 10.0) -> Tuple[int, Any]:
    """GET a JSON endpoint and return status/body."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        raw = response.read().decode("utf-8")
        return response.status, json.loads(raw)
    finally:
        conn.close()


def post_message(
    port: int, session_id: str, payload: Any, timeout: float = 10.0
) -> Tuple[int, Any]:
    """POST one JSON-RPC message to a legacy SSE session endpoint."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        body = json.dumps(payload)
        conn.request(
            "POST",
            f"/messages?session_id={session_id}",
            body=body.encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        response = conn.getresponse()
        raw = response.read().decode("utf-8")
        return response.status, json.loads(raw)
    finally:
        conn.close()


class SseClient:
    """Minimal legacy SSE client for one GET /sse session."""

    def __init__(self, port: int) -> None:
        self.port = port
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=10.0)
        self.buffer = b""
        self.endpoint_event = ""
        self.session_id = ""
        self._open()

    def _read_until(self, delimiter: bytes) -> bytes:
        while delimiter not in self.buffer:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("SSE connection closed unexpectedly")
            self.buffer += chunk
        head, self.buffer = self.buffer.split(delimiter, 1)
        return head

    def _open(self) -> None:
        request = (
            "GET /sse HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{self.port}\r\n"
            "Accept: text/event-stream\r\n\r\n"
        )
        self.sock.sendall(request.encode("utf-8"))

        # Consume the HTTP response headers, then the endpoint event frame.
        headers = self._read_until(b"\r\n\r\n").decode("utf-8")
        if " 200 " not in headers.split("\r\n", 1)[0]:
            raise RuntimeError(f"SSE handshake failed: {headers.splitlines()[0]}")
        frame = self._read_until(b"\n\n").decode("utf-8")
        self.endpoint_event = frame + "\n\n"
        data_line = [line for line in frame.splitlines() if line.startswith("data: ")][
            0
        ]
        path = data_line[len("data: ") :]
        match = SESSION_PATH.match(path)
        if not match:
            raise RuntimeError(f"Unexpected endpoint event: {frame!r}")
        self.session_id = match.group("session")

    def post(
        self, payload: Any, session_id: str = "", timeout: float = 10.0
    ) -> Tuple[int, Any]:
        """POST one JSON-RPC message and return the HTTP status/body."""
        return post_message(self.port, session_id or self.session_id, payload, timeout)

    def read_event(self) -> Dict[str, Any]:
        """Read one SSE message frame and return it as {event, data}."""
        frame = self._read_until(b"\n\n").decode("utf-8")
        lines = [line for line in frame.splitlines() if line]
        if not lines or not lines[0].startswith("event: "):
            raise RuntimeError(f"Unexpected SSE frame: {frame!r}")
        event = lines[0][len("event: ") :]
        data_line = [line for line in lines[1:] if line.startswith("data: ")][0]
        return {"event": event, "data": json.loads(data_line[len("data: ") :])}

    def close(self) -> None:
        self.sock.close()


@contextlib.contextmanager
def sse_session(port: int) -> Iterator[SseClient]:
    """Open a legacy SSE session; close it afterwards."""
    client = SseClient(port)
    try:
        yield client
    finally:
        client.close()


def normalize_endpoint(endpoint_event: str) -> str:
    """Replace the volatile session UUID with a stable placeholder."""
    return re.sub(r"session_id=[0-9a-f-]+", "session_id={session_id}", endpoint_event)


def collect_sse_events(client: SseClient, expected: int) -> List[Dict[str, Any]]:
    """Read exactly ``expected`` message frames from an SSE session."""
    events = []
    for _ in range(expected):
        events.append(client.read_event())
    return events
