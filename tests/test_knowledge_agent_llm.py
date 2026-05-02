from __future__ import annotations

import json
import unittest

from knowledge_agent.agent import _generate_causal_links
from knowledge_agent.llm_client import LLMClient
from knowledge_agent.llm_event_extractor import extract_events_with_llm
from knowledge_agent.models import HistoricalEvent, Section, SourceRef


class FakeJsonClient:
    def __init__(self, responses: list[dict]) -> None:
        self.responses = responses
        self.prompts: list[dict] = []

    def chat_json(self, system_prompt: str, user_prompt: str) -> dict:
        self.prompts.append(json.loads(user_prompt))
        return self.responses.pop(0)


class RepairingClient(LLMClient):
    def __init__(self) -> None:
        super().__init__(
            api_key="test",
            model="test-model",
            max_json_retries=2,
        )
        self.payloads: list[dict] = []

    def _request(self, payload: dict) -> dict:
        self.payloads.append(payload)
        if len(self.payloads) == 1:
            return {"choices": [{"message": {"content": "not json"}}]}
        return {"choices": [{"message": {"content": "{\"ok\": true}"}}]}


class KnowledgeAgentLLMTests(unittest.TestCase):
    def test_event_extraction_uses_full_lesson_text_and_source_refs(self) -> None:
        root = Section(title="中国历史 七年级上册", kind="book", level=0)
        lesson = Section(
            title="第9课 秦统一中国",
            kind="lesson",
            level=2,
            start_page=10,
            end_page=12,
            content=[
                "公元前221年，秦国完成统一大业，建立秦朝，定都咸阳。",
                "秦始皇推行郡县制，统一文字、货币和度量衡。",
            ],
        )
        root.children.append(lesson)
        client = FakeJsonClient(
            [
                {
                    "events": [
                        {
                            "title": "秦统一中国",
                            "time_label": "公元前221年",
                            "importance": "important",
                            "importance_reason": "教材连续说明统一过程和制度措施。",
                            "basic_description": "秦完成统一并建立秦朝。",
                            "people": ["秦始皇"],
                            "places": ["咸阳"],
                            "keywords": ["统一"],
                            "source_refs": [
                                {
                                    "section_title": "第9课 秦统一中国",
                                    "page_idx": 10,
                                    "quote": "公元前221年，秦国完成统一大业，建立秦朝，定都咸阳。",
                                }
                            ],
                        }
                    ]
                }
            ]
        )

        events = extract_events_with_llm(client, root, "system", max_chars_per_chunk=120_000)

        self.assertEqual(len(events), 1)
        self.assertIn("秦统一", client.prompts[0]["source"]["text"])
        self.assertEqual(events[0].title, "秦统一中国")
        self.assertEqual(events[0].source_refs[0].page_idx, 10)
        self.assertEqual(events[0].importance_reason, "教材连续说明统一过程和制度措施。")

    def test_strict_causality_filters_weak_links(self) -> None:
        events = [
            HistoricalEvent(
                id="event_001",
                title="商鞅变法",
                time_label="公元前356年",
                sort_key=-356,
                section_title="第7课 战国时期的社会变化",
                importance="important",
                basic_description="商鞅变法使秦国国力增强。",
                source_refs=[
                    SourceRef(
                        section_title="第7课 战国时期的社会变化",
                        page_idx=20,
                        quote="商鞅变法使秦国国力大为增强。",
                    )
                ],
            ),
            HistoricalEvent(
                id="event_002",
                title="秦统一中国",
                time_label="公元前221年",
                sort_key=-221,
                section_title="第9课 秦统一中国",
                importance="important",
                basic_description="秦完成统一大业。",
                source_refs=[
                    SourceRef(
                        section_title="第9课 秦统一中国",
                        page_idx=30,
                        quote="秦国具备统一六国的条件。",
                    )
                ],
            ),
        ]
        client = FakeJsonClient(
            [
                {
                    "causal_links": [
                        {
                            "source_event_id": "event_001",
                            "target_event_id": "event_002",
                            "relation_type": "direct_cause",
                            "certainty": "certain",
                            "evidence_type": "certain_historical_knowledge",
                            "evidence_quote": "",
                            "explanation": "商鞅变法增强秦国实力，是秦统一的重要直接条件。",
                        },
                        {
                            "source_event_id": "event_002",
                            "target_event_id": "event_001",
                            "relation_type": "background",
                            "certainty": "weak",
                            "evidence_type": "explicit_text",
                            "evidence_quote": "同一章节",
                            "explanation": "只是弱关联。",
                        },
                    ]
                }
            ]
        )

        links = _generate_causal_links(client, events)

        self.assertEqual(len(links), 1)
        self.assertEqual(links[0].certainty, "certain")
        self.assertEqual(links[0].relation_type, "direct_cause")

    def test_llm_client_retries_with_repair_prompt_for_invalid_json(self) -> None:
        client = RepairingClient()

        result = client.chat_json("system", "{\"task\": \"return json\"}")

        self.assertEqual(result, {"ok": True})
        self.assertEqual(len(client.payloads), 2)
        repaired_prompt = client.payloads[1]["messages"][1]["content"]
        self.assertIn("上一次回复不是合法 JSON", repaired_prompt)


if __name__ == "__main__":
    unittest.main()
