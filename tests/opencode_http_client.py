from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import requests
import shutil
import socket
import subprocess
import threading
import time
from typing import Any, Iterator


def find_opencode_executable() -> str | None:
    for candidate in (
        os.environ.get("OPENCODE_BIN"),
        shutil.which("opencode"),
        str(Path.home() / ".opencode" / "bin" / "opencode"),
    ):
        if candidate and Path(candidate).exists():
            return candidate
    return None


def find_free_port(default: int = 4096) -> int:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            return int(sock.getsockname()[1])
    except OSError:
        return int(os.environ.get("OPENCODE_HTTP_TEST_PORT", default))


@dataclass
class SseEvent:
    event: str
    data: Any


class OpencodeHttpClient:
    def __init__(
        self,
        base_url: str,
        *,
        directory: str | Path | None = None,
        username: str | None = None,
        password: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.directory = str(directory) if directory else None
        self.timeout = timeout
        self.session = requests.Session()
        if password:
            self.session.auth = (username or "opencode", password)

    def health(self) -> dict[str, Any]:
        return self._get("/global/health", include_directory=False)

    def list_agents(self) -> list[dict[str, Any]]:
        return self._get("/agent")

    def create_session(self, title: str, parent_id: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"title": title}
        if parent_id:
            payload["parentID"] = parent_id
        return self._post("/session", payload)

    def send_message(
        self,
        session_id: str,
        text: str,
        *,
        agent: str | None = None,
        no_reply: bool | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "parts": [{"type": "text", "text": text}],
        }
        if agent:
            payload["agent"] = agent
        if no_reply is not None:
            payload["noReply"] = no_reply
        return self._post(f"/session/{session_id}/message", payload)

    def run_shell(self, session_id: str, *, agent: str, command: str) -> dict[str, Any]:
        return self._post(
            f"/session/{session_id}/shell",
            {
                "agent": agent,
                "command": command,
            },
        )

    def get_message(self, session_id: str, message_id: str) -> dict[str, Any]:
        return self._get(f"/session/{session_id}/message/{message_id}")

    def iter_events(self) -> Iterator[SseEvent]:
        response = self.session.get(
            self._url("/event"),
            params=self._params(),
            headers={"Accept": "text/event-stream"},
            stream=True,
            timeout=(5.0, 60.0),
        )
        response.raise_for_status()
        try:
            event_name: str | None = None
            data_lines: list[str] = []
            for raw_line in response.iter_lines(decode_unicode=True):
                if raw_line is None:
                    continue
                line = raw_line.rstrip("\r")
                if not line:
                    if data_lines:
                        payload = "\n".join(data_lines)
                        try:
                            data = json.loads(payload)
                        except json.JSONDecodeError:
                            data = payload
                        yield SseEvent(event=event_name or "message", data=data)
                    event_name = None
                    data_lines = []
                    continue
                if line.startswith("event:"):
                    event_name = line.split(":", 1)[1].strip()
                    continue
                if line.startswith("data:"):
                    data_lines.append(line.split(":", 1)[1].lstrip())
        finally:
            response.close()

    def _get(self, path: str, *, include_directory: bool = True) -> Any:
        response = self.session.get(
            self._url(path),
            params=self._params() if include_directory else None,
            timeout=self.timeout,
        )
        response.raise_for_status()
        return response.json()

    def _post(self, path: str, payload: dict[str, Any]) -> Any:
        response = self.session.post(
            self._url(path),
            params=self._params(),
            json=payload,
            timeout=self.timeout,
        )
        response.raise_for_status()
        return response.json()

    def _params(self) -> dict[str, str] | None:
        if not self.directory:
            return None
        return {"directory": self.directory}

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"


class OpencodeServerProcess:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.executable = find_opencode_executable()
        self.port = find_free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.output_lines: list[str] = []
        self.process: subprocess.Popen[str] | None = None
        self._reader: threading.Thread | None = None

    def start(self) -> None:
        if not self.executable:
            raise RuntimeError("opencode executable was not found.")

        self.process = subprocess.Popen(
            [
                self.executable,
                "serve",
                "--hostname=127.0.0.1",
                f"--port={self.port}",
            ],
            cwd=self.directory,
            env=os.environ.copy(),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        self._reader = threading.Thread(target=self._read_output, daemon=True)
        self._reader.start()

    def wait_until_ready(self, client: OpencodeHttpClient, timeout: float = 20.0) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.process and self.process.poll() is not None:
                raise RuntimeError(f"opencode server exited early:\n{self.output}")
            try:
                health = client.health()
                if health.get("healthy") is True:
                    return
            except requests.RequestException:
                pass
            time.sleep(0.2)
        raise RuntimeError(f"Timed out waiting for opencode server startup.\n{self.output}")

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
        if self._reader:
            self._reader.join(timeout=2)

    @property
    def output(self) -> str:
        return "\n".join(self.output_lines)

    def _read_output(self) -> None:
        assert self.process is not None
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self.output_lines.append(line.rstrip())
