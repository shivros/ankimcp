"""Real-Anki lifecycle helpers for the installed AnkiMCP add-on.

The harness provisions a disposable Anki base folder through Anki's own APIs
only: ``aqt.profiles.ProfileManager`` for the profile metadata and
``anki.collection.Collection`` for the collection and its decks. It never
writes collection SQLite directly.

It also holds the assertions reused by ``run_lifecycle.py`` and by the
``installed-addon-lifecycle`` CI job: the add-on load marker, the loopback-only
listener, the canonical MCP-over-HTTP discover/list/call flow, and the legacy
HTTP surfaces.
"""

from __future__ import annotations

import ast
import getpass
import ipaddress
import json
import os
import shutil
import signal
import socket
import subprocess
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Iterable, List, Optional, Tuple

import anki.lang
from anki.collection import Collection
from anki.utils import checksum

PROFILE_NAME = "User 1"
DEFAULT_DECKS = ("Lifecycle Alpha", "Lifecycle Beta")
HOST = "127.0.0.1"
PORT = 4473
BASE_URL = f"http://{HOST}:{PORT}"
ADDON_MODULE = "ankimcp"
ADDON_LOAD_MARKER = f"MCP server started on {HOST}:{PORT}"


class LifecycleError(RuntimeError):
    """Raised when a lifecycle assertion does not hold."""


def require(condition: bool, message: str) -> None:
    """Raise a lifecycle assertion error when ``condition`` is false."""
    if not condition:
        raise LifecycleError(message)


def provision_profile(base: Path, decks: Iterable[str] = DEFAULT_DECKS) -> List[str]:
    """Create the disposable profile and decks through Anki's own APIs."""
    from aqt.profiles import ProfileManager

    base.mkdir(parents=True, exist_ok=True)
    anki.lang.set_lang("en")
    manager = ProfileManager(base)
    manager.setupMeta()
    manager.create(PROFILE_NAME)
    manager.load(PROFILE_NAME)
    manager.setLang("en")

    collection_path = Path(manager.collectionPath())
    collection_path.parent.mkdir(parents=True, exist_ok=True)
    collection = Collection(str(collection_path))
    try:
        created: List[str] = []
        for name in decks:
            if collection.decks.id_for_name(name) is None:
                collection.decks.add_normal_deck_with_name(name)
                created.append(name)
        return created
    finally:
        collection.close()


def install_addon(archive: Path, base: Path) -> Path:
    """Unpack the built archive into addons21 and pin its loopback config."""
    require(archive.is_file(), f"add-on archive not found: {archive}")
    addon_dir = base / "addons21" / ADDON_MODULE
    if addon_dir.exists():
        shutil.rmtree(addon_dir)
    addon_dir.mkdir(parents=True)

    with zipfile.ZipFile(archive) as bundle:
        names = set(bundle.namelist())
        require("manifest.json" in names, "archive is missing manifest.json")
        require("__init__.py" in names, "archive is missing the add-on package")
        bundle.extractall(addon_dir)

    manifest = json.loads((addon_dir / "manifest.json").read_text(encoding="utf-8"))
    require(
        manifest.get("package") == ADDON_MODULE,
        f"unexpected manifest package: {manifest.get('package')!r}",
    )

    meta = {
        "name": "AnkiMCP",
        "mod": int(time.time()),
        "config": {"host": HOST, "port": PORT},
    }
    (addon_dir / "meta.json").write_text(
        json.dumps(meta, indent=2) + "\n", encoding="utf-8"
    )
    return addon_dir


def http_get(path: str, timeout: float = 5.0) -> Tuple[int, bytes]:
    """GET a path on the add-on server and return status and body."""
    with urllib.request.urlopen(BASE_URL + path, timeout=timeout) as response:
        return response.status, response.read()


def post_json(path: str, payload: object, timeout: float = 10.0) -> Tuple[int, dict]:
    """POST a JSON payload and return status and decoded body."""
    request = urllib.request.Request(
        BASE_URL + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.status, json.loads(response.read().decode("utf-8"))


def mcp_request(payload: dict) -> dict:
    """Send one stateless JSON-RPC request to ``POST /mcp``."""
    status, body = post_json("/mcp", payload)
    require(status == 200, f"POST /mcp returned HTTP {status}")
    require(body.get("jsonrpc") == "2.0", "POST /mcp did not return JSON-RPC 2.0")
    return body


def assert_mcp_contract(expected_decks: Iterable[str]) -> List[str]:
    """Run MCP initialize, tools/list and tools/call against the live server."""
    initialize = mcp_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "anki-lifecycle", "version": "0.0.0"},
            },
        }
    )
    result = initialize.get("result", {})
    server_info = result.get("serverInfo", {})
    require(
        server_info.get("name") == "ankimcp",
        f"unexpected MCP server info: {server_info!r}",
    )

    initialized = mcp_request({"jsonrpc": "2.0", "method": "initialized", "params": {}})
    require(initialized.get("id") is None, "initialized notification changed its id")

    listed = mcp_request(
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
    )
    tools = listed.get("result", {}).get("tools", [])
    tool_names = {tool.get("name") for tool in tools}
    require("list_decks" in tool_names, f"list_decks missing from tools/list: {tools}")

    called = mcp_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "list_decks", "arguments": {}},
        }
    )
    call_result = called.get("result", {})
    require(
        call_result.get("isError") is False,
        f"list_decks returned an error: {call_result!r}",
    )
    content = call_result.get("content", [])
    require(bool(content), "list_decks returned no content")
    decks = ast.literal_eval(content[0].get("text", ""))
    require(isinstance(decks, list), f"list_decks payload is not a list: {decks!r}")
    deck_names = {deck.get("name") for deck in decks if isinstance(deck, dict)}
    missing = set(expected_decks) - deck_names
    require(not missing, f"decks missing from list_decks: {sorted(missing)}")
    return sorted(name for name in deck_names if name is not None)


def _proc_local_address(raw: str, family: int) -> str:
    """Decode a /proc/net/tcp local address into a printable host address."""
    host_hex, _, port_hex = raw.partition(":")
    octets = bytes.fromhex(host_hex)
    if family == 4:
        address = str(ipaddress.IPv4Address(octets[::-1]))
        return f"{address}:{int(port_hex, 16)}"
    groups = [octets[index : index + 4][::-1] for index in range(0, 16, 4)]
    address = str(ipaddress.IPv6Address(b"".join(groups)))
    return f"[{address}]:{int(port_hex, 16)}"


def listeners_for_port(port: int = PORT) -> List[str]:
    """Return the local addresses listening on ``port`` from /proc."""
    listeners: List[str] = []
    for path, family in (("/proc/net/tcp", 4), ("/proc/net/tcp6", 6)):
        try:
            lines = Path(path).read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines[1:]:
            fields = line.split()
            if len(fields) < 4 or fields[3] != "0A":
                continue
            if ":" not in fields[1]:
                continue
            if int(fields[1].rpartition(":")[2], 16) != port:
                continue
            listeners.append(_proc_local_address(fields[1], family))
    return listeners


def assert_loopback_only(port: int = PORT) -> str:
    """Assert every listener on ``port`` is bound to 127.0.0.1."""
    listeners = listeners_for_port(port)
    require(bool(listeners), f"nothing is listening on port {port}")
    unexpected = [address for address in listeners if address != f"{HOST}:{port}"]
    require(
        not unexpected,
        f"port {port} is not loopback-only: {sorted(set(listeners))}",
    )
    return listeners[0]


def assert_legacy_surfaces() -> None:
    """Assert the legacy transport endpoints still answer."""
    status, body = http_get("/health")
    require(status == 200, f"GET /health returned HTTP {status}")
    require(
        json.loads(body).get("status") == "ok", f"unexpected /health body: {body!r}"
    )

    sse_request = urllib.request.Request(BASE_URL + "/sse")
    with urllib.request.urlopen(sse_request, timeout=10) as response:
        require(response.status == 200, f"GET /sse returned HTTP {response.status}")
        content_type = response.headers.get("Content-Type", "")
        require(
            "text/event-stream" in content_type, f"unexpected /sse type: {content_type}"
        )
        event_line = response.readline().decode("utf-8").strip()
        data_line = response.readline().decode("utf-8").strip()
        require(
            event_line == "event: endpoint", f"unexpected /sse event: {event_line!r}"
        )
        require("session_id=" in data_line, f"unexpected /sse data: {data_line!r}")
        session_id = data_line.split("session_id=", 1)[1]

        status, body = post_json(
            f"/messages?session_id={session_id}",
            {"jsonrpc": "2.0", "id": 7, "method": "ping"},
        )
        require(status == 202, f"POST /messages returned HTTP {status}")
        require(body.get("status") == "accepted", "unexpected /messages body")

    mcp_request({"jsonrpc": "2.0", "id": 8, "method": "ping", "params": {}})


def log_text(base: Path, log_path: Path) -> str:
    """Return the process log plus any Anki add-on log files."""
    chunks: List[str] = []
    try:
        chunks.append(log_path.read_text(encoding="utf-8", errors="replace"))
    except FileNotFoundError:
        pass
    logs_dir = base / "logs"
    if logs_dir.is_dir():
        for path in sorted(logs_dir.glob("*.log")):
            try:
                chunks.append(path.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
    return "\n".join(chunks)


def assert_addon_loaded(base: Path, log_path: Path) -> None:
    """Assert the profile lifecycle hook ran and the server announced itself."""
    text = log_text(base, log_path)
    require(
        ADDON_LOAD_MARKER in text,
        f"add-on load marker missing; log tail: {text[-4000:]}",
    )


SINGLETON_REUSE_MARKER = "Already running; reusing existing instance."
XVFB_START_TIMEOUT = 15.0


def singleton_key() -> str:
    """Return Anki's per-user single-instance key.

    ``AnkiApp.KEY`` in aqt is ``anki`` plus the SHA-1 of the login name, so
    every profile under the same user shares it; ``ANKI_BASE`` does not
    isolate it.
    """
    return f"anki{checksum(getpass.getuser())}"


def singleton_socket_path() -> Path:
    """Return the Unix socket path Qt derives from the singleton key."""
    return Path(os.environ.get("TMPDIR") or "/tmp") / singleton_key()


def singleton_in_use(timeout: float = 0.3) -> bool:
    """Return True when a live Anki instance holds the singleton key."""
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    probe.settimeout(timeout)
    try:
        probe.connect(str(singleton_socket_path()))
    except OSError:
        return False
    finally:
        probe.close()
    return True


def _terminate_process_group(process: subprocess.Popen, timeout: float) -> None:
    """Terminate a process group and wait, escalating to SIGKILL."""
    if process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=10)


def start_xvfb(base: Path) -> Tuple[subprocess.Popen, str, BinaryIO]:
    """Start a private Xvfb display for the next Anki instance."""
    executable = shutil.which("Xvfb")
    require(executable is not None, "Xvfb not found; install xvfb")
    logs_dir = base / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_handle = (logs_dir / "xvfb.log").open("wb")
    try:
        for number in range(90, 190):
            socket_file = Path(f"/tmp/.X11-unix/X{number}")
            if socket_file.exists():
                continue
            display = f":{number}"
            process = subprocess.Popen(
                [
                    executable,
                    display,
                    "-screen",
                    "0",
                    "1280x1024x24",
                    "-nolisten",
                    "tcp",
                    "-ac",
                ],
                stdout=log_handle,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            deadline = time.monotonic() + XVFB_START_TIMEOUT
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    break
                if socket_file.exists():
                    return process, display, log_handle
                time.sleep(0.1)
            if process.poll() is None:
                _terminate_process_group(process, 5)
        raise LifecycleError("could not start Xvfb on any display in :90-:189")
    except BaseException:
        log_handle.close()
        raise


@dataclass
class AnkiInstance:
    """A running Anki process and the private Xvfb display behind it."""

    process: subprocess.Popen
    log_handle: BinaryIO
    log_path: Path
    xvfb: subprocess.Popen
    xvfb_log_handle: BinaryIO
    display: str

    def log_tail(self, limit: int = 4000) -> str:
        """Return the tail of the Anki process log."""
        try:
            text = self.log_path.read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:
            return ""
        return text[-limit:]


def exited_message(context: str, instance: AnkiInstance) -> str:
    """Describe an unexpected Anki exit, naming the singleton race."""
    text = instance.log_tail()
    if SINGLETON_REUSE_MARKER in text:
        return (
            f"{context}: Anki attached to an existing instance instead of "
            f"starting a fresh one, so the single-instance key "
            f"{singleton_key()!r} was still held. log tail:\n{text}"
        )
    return (
        f"{context}: Anki exited with code {instance.process.returncode}. "
        f"log tail:\n{text}"
    )


def spawn_anki(
    base: Path, log_path: Path, anki_bin: Optional[str] = None
) -> AnkiInstance:
    """Start Anki headless on a private Xvfb display for the disposable base.

    Anki is launched directly (not through ``xvfb-run``) so its PID can be
    tracked and waited on. The per-user single-instance key is checked first:
    a leftover instance would otherwise answer "Already running" and the
    failure would look like an early Anki exit.
    """
    executable = anki_bin or os.environ.get("ANKI_BIN") or shutil.which("anki")
    require(executable is not None, "anki executable not found (set ANKI_BIN)")
    require(
        not singleton_in_use(),
        "Anki is already running under this user "
        f"(single-instance key {singleton_key()!r} at "
        f"{singleton_socket_path()}); close the other instance before "
        "running the lifecycle harness",
    )

    xvfb, display, xvfb_log_handle = start_xvfb(base)

    env = os.environ.copy()
    env["ANKI_BASE"] = str(base)
    env["DISPLAY"] = display
    env["QT_QPA_PLATFORM"] = "xcb"
    env.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
    env.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_handle = log_path.open("wb")
    command = [
        executable,
        "-b",
        str(base),
        "-p",
        PROFILE_NAME,
        "-l",
        "en",
    ]
    try:
        process = subprocess.Popen(
            command,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            env=env,
            start_new_session=True,
        )
    except BaseException:
        log_handle.close()
        _terminate_process_group(xvfb, 5)
        xvfb_log_handle.close()
        raise
    return AnkiInstance(
        process=process,
        log_handle=log_handle,
        log_path=log_path,
        xvfb=xvfb,
        xvfb_log_handle=xvfb_log_handle,
        display=display,
    )


def stop_anki(instance: AnkiInstance) -> None:
    """Terminate the tracked Anki process and its Xvfb display, then wait.

    The Anki PID is waited on directly, so its shutdown cannot outlive the
    call, and the per-user singleton socket is polled until it stops
    answering -- the condition the next ``spawn_anki`` needs.
    """
    _terminate_process_group(instance.process, 20)
    instance.log_handle.close()
    _terminate_process_group(instance.xvfb, 5)
    instance.xvfb_log_handle.close()

    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if not singleton_in_use():
            return
        time.sleep(0.2)


def wait_for_health(instance: AnkiInstance, timeout: float) -> None:
    """Wait until /health answers or the Anki process exits."""
    deadline = time.monotonic() + timeout
    last_error = ""
    while time.monotonic() < deadline:
        if instance.process.poll() is not None:
            raise LifecycleError(exited_message("Anki exited early", instance))
        try:
            status, body = http_get("/health", timeout=2)
        except (urllib.error.URLError, ConnectionError, OSError) as error:
            last_error = str(error)
        else:
            if status == 200 and json.loads(body).get("status") == "ok":
                return
            last_error = f"HTTP {status}: {body!r}"
        time.sleep(1)
    raise LifecycleError(f"/health did not answer within {timeout}s: {last_error}")


def assert_service_ready(
    instance: AnkiInstance, expected_decks: Iterable[str], timeout: float
) -> None:
    """Run the full positive assertion chain against a running Anki."""
    wait_for_health(instance, timeout)
    assert_loopback_only()
    assert_mcp_contract(expected_decks)


def assert_absent(instance: AnkiInstance, timeout: float) -> None:
    """Require the readiness assertion to fail while Anki itself stays up.

    This is the negative control: the same ``/health`` probe used by
    ``assert_service_ready`` must never answer when no add-on is installed,
    and the Anki process must still be running so the failure cannot be
    attributed to Anki being unable to start at all.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if instance.process.poll() is not None:
            raise LifecycleError(
                exited_message(
                    "Anki exited before the negative control completed", instance
                )
            )
        try:
            status, body = http_get("/health", timeout=2)
        except (urllib.error.URLError, ConnectionError, OSError):
            pass
        else:
            raise LifecycleError(
                "negative control failed: /health answered without the add-on "
                f"(HTTP {status}: {body!r})"
            )
        time.sleep(1)

    require(
        not listeners_for_port(),
        f"negative control failed: port {PORT} is listening without the add-on",
    )
