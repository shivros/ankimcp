"""Socket-level regression tests for the legacy HTTP transport.

These cover requests that are answered before the handler would otherwise
read the body. Closing the connection with unread bytes makes the kernel send
a TCP reset, so the client can lose the response (observed on macOS as
``ConnectionResetError``). The server now drains a bounded body first.
"""

from __future__ import annotations

import json
import socket
from typing import Tuple

from ankimcp.simple_http_server import SimpleHTTPServer
from tests.test_utils import MockAnkiInterface

# Larger than the client send buffer below, so the request body cannot be
# buffered entirely in the kernel before the server answers.
BODY_SIZE = 256 * 1024


def _post(server: SimpleHTTPServer, path: str, body: bytes) -> bytes:
    assert server.server is not None
    port = int(server.server.server_address[1])
    request = (
        f"POST {path} HTTP/1.1\r\n"
        "Host: 127.0.0.1\r\n"
        "Content-Type: application/json\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Connection: close\r\n"
        "\r\n"
    ).encode("utf-8") + body

    sock = socket.create_connection(("127.0.0.1", port), timeout=10)
    try:
        # Keep the send buffer small so sendall has to wait for the server to
        # consume the body; without the drain this raises BrokenPipeError.
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
        sock.sendall(request)
        raw = b""
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            raw += chunk
        return raw
    finally:
        sock.close()


def _serve() -> SimpleHTTPServer:
    server = SimpleHTTPServer(MockAnkiInterface(), host="127.0.0.1", port=0)
    server.start()
    return server


def _status_and_payload(raw: bytes) -> Tuple[bytes, bytes]:
    headers, _, payload = raw.partition(b"\r\n\r\n")
    return headers.split(b"\r\n", 1)[0], payload


def test_invalid_session_with_large_body_returns_400() -> None:
    """An unknown session must get the JSON 400, not a connection reset."""
    server = _serve()
    try:
        raw = _post(server, "/messages?session_id=does-not-exist", b"x" * BODY_SIZE)
    finally:
        server.stop()

    status_line, payload = _status_and_payload(raw)
    assert b" 400 " in status_line
    assert json.loads(payload.decode("utf-8")) == {
        "jsonrpc": "2.0",
        "id": None,
        "error": {"code": -32600, "message": "Invalid or missing session_id"},
    }


def test_non_string_method_returns_invalid_request() -> None:
    server = _serve()
    try:
        raw = _post(server, "/mcp", b'{"jsonrpc":"2.0","method":[],"id":1}')
    finally:
        server.stop()

    status_line, payload = _status_and_payload(raw)
    assert b" 200 " in status_line
    assert json.loads(payload)["error"]["code"] == -32600


def test_unknown_path_with_large_body_returns_404() -> None:
    """An unknown POST path must get the 404 without resetting the socket."""
    server = _serve()
    try:
        raw = _post(server, "/not-a-route", b"x" * BODY_SIZE)
    finally:
        server.stop()

    status_line, _ = _status_and_payload(raw)
    assert b" 404 " in status_line
