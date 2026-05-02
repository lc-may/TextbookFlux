from __future__ import annotations

import json
import os
from pathlib import Path
import threading
import time
import unittest
from typing import Any

from tests.opencode_http_client import OpencodeHttpClient, OpencodeServerProcess, SseEvent, find_opencode_executable


OPENCODE_HTTP_TEST_ENABLED = os.environ.get("OPENCODE_RUN_HTTP_TEST") == "1"
OPENCODE_HTTP_LLM_TEST_ENABLED = os.environ.get("OPENCODE_RUN_HTTP_LLM_TEST") == "1"
PROJECT_ROOT = Path(__file__).resolve().parents[1]


class _EventCollector:
    def __init__(self, client: OpencodeHttpClient) -> None:
        self._client = client
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self.events: list[SseEvent] = []
        self._thread.start()

    def _run(self) -> None:
        try:
            for event in self._client.iter_events():
                if self._stop.is_set():
                    return
                self.events.append(event)
        except Exception as exc:  # pragma: no cover - best-effort collection for live tests
            self.events.append(SseEvent(event="collector.error", data={"error": str(exc)}))

    def wait_for(self, predicate, timeout: float = 30.0) -> SseEvent:
        deadline = time.time() + timeout
        index = 0
        while time.time() < deadline:
            while index < len(self.events):
                event = self.events[index]
                index += 1
                if predicate(event):
                    return event
            time.sleep(0.1)
        raise AssertionError(
            "Timed out waiting for SSE event. "
            f"Recent events: {[event.data for event in self.events[-10:]]}"
        )

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2)


@unittest.skipUnless(
    OPENCODE_HTTP_TEST_ENABLED,
    "Set OPENCODE_RUN_HTTP_TEST=1 to run live opencode HTTP integration tests.",
)
@unittest.skipUnless(find_opencode_executable(), "opencode executable was not found.")
class OpencodeHttpServerTests(unittest.TestCase):
    def setUp(self) -> None:
        username = os.environ.get("OPENCODE_SERVER_USERNAME", "opencode")
        password = os.environ.get("OPENCODE_SERVER_PASSWORD")

        self.server = OpencodeServerProcess(PROJECT_ROOT)
        self.client = OpencodeHttpClient(
            self.server.base_url,
            directory=PROJECT_ROOT,
            username=username,
            password=password,
        )
        self.server.start()
        self.server.wait_until_ready(self.client)

    def tearDown(self) -> None:
        self.server.stop()

    def test_shell_round_trip_over_http_server(self) -> None:
        health = self.client.health()
        self.assertTrue(health["healthy"])

        session = self.client.create_session("Python HTTP shell demo")
        session_id = session["id"]
        agent_name = self._pick_primary_agent_name(self.client.list_agents())

        events = _EventCollector(self.client)
        try:
            response = self.client.run_shell(
                session_id,
                agent=agent_name,
                command="printf 'hello from python opencode client\\n'",
            )
            message_id = response["info"]["id"]

            events.wait_for(
                lambda event: self._event_type(event) == "message.part.updated"
                and self._event_message_id(event) == message_id
            )
            events.wait_for(
                lambda event: self._event_type(event) == "session.idle"
                and self._event_session_id(event) == session_id
            )
        finally:
            events.close()

        message = self.client.get_message(session_id, message_id)
        serialized_parts = json.dumps(message["parts"], ensure_ascii=False)
        self.assertIn("hello from python opencode client", serialized_parts)
        self.assertIn("printf", serialized_parts)

    @unittest.skipUnless(
        OPENCODE_HTTP_LLM_TEST_ENABLED,
        "Set OPENCODE_RUN_HTTP_LLM_TEST=1 to run the live prompt demo against your configured model provider.",
    )
    def test_prompt_round_trip_over_http_server(self) -> None:
        session = self.client.create_session("Python HTTP prompt demo")
        session_id = session["id"]

        events = _EventCollector(self.client)
        try:
            response = self.client.send_message(
                session_id,
                "Reply with only the single word PONG.",
            )
            message_id = response["info"]["id"]
            events.wait_for(
                lambda event: self._event_type(event) == "session.idle"
                and self._event_session_id(event) == session_id,
                timeout=60.0,
            )
        finally:
            events.close()

        message = self.client.get_message(session_id, message_id)
        text = "\n".join(
            part["text"] for part in message["parts"] if isinstance(part, dict) and part.get("type") == "text"
        )
        self.assertIn("pong", text.lower())

    @staticmethod
    def _pick_primary_agent_name(agents: list[dict[str, Any]]) -> str:
        for agent in agents:
            if agent.get("mode") in {"primary", "all"}:
                return str(agent["name"])
        raise AssertionError(f"No primary agent found in /agent response: {agents!r}")

    @staticmethod
    def _event_type(event: SseEvent) -> str | None:
        if isinstance(event.data, dict):
            return event.data.get("type")
        return None

    @staticmethod
    def _event_message_id(event: SseEvent) -> str | None:
        if not isinstance(event.data, dict):
            return None
        properties = event.data.get("properties")
        if not isinstance(properties, dict):
            return None
        part = properties.get("part")
        if not isinstance(part, dict):
            return None
        return part.get("messageID")

    @staticmethod
    def _event_session_id(event: SseEvent) -> str | None:
        if not isinstance(event.data, dict):
            return None
        properties = event.data.get("properties")
        if not isinstance(properties, dict):
            return None
        return properties.get("sessionID")


if __name__ == "__main__":
    unittest.main()
