"""Prompts for the history content generation pipeline."""

from __future__ import annotations

import json
from typing import Any


SYSTEM_PROMPT = """你是严谨的中国古代史教材内容整理助手。
只能基于用户提供的教材结构化资料和可靠历史常识进行归纳。
不要联网，不要声称引用外部资料。输出必须严格符合用户要求的格式。"""


KNOWLEDGE_JSON_SCHEMA: dict[str, Any] = {
    "lesson_major_events": [
        {
            "title": "重大事件或核心知识点标题",
            "time": "时间，没有则为空字符串",
            "place_or_scope": "地点或范围，没有则为空字符串",
            "summary": "基于教材的简明完整说明",
            "source_text": "最关键的教材原文摘录",
            "exam_points": ["可能考点1", "可能考点2"],
            "related_history": [
                {
                    "title": "相关史事标题或概括",
                    "text": "相关史事原文或压缩摘录",
                    "relation": "它与重大事件的关联说明",
                }
            ],
            "cause_effect": {
                "causes": ["原因"],
                "effects": ["影响"],
                "links": [
                    {
                        "from": "原因或事件",
                        "to": "结果或影响",
                        "relation": "因果/推动/制约/相互影响",
                        "explanation": "简短解释",
                    }
                ],
            },
            "images": [
                {
                    "path": "images/example.jpg",
                    "caption": "图片说明",
                    "why_relevant": "为什么适合配这个事件",
                }
            ],
        }
    ],
    "question_thinking": [
        {
            "question": "问题思考原题",
            "answer": "你的答案",
            "exam_hint": "考点提示",
        }
    ],
}


PPT_OUTLINE_SCHEMA: dict[str, Any] = {
    "slides": [
        {
            "section": "播客对应章节",
            "title": "幻灯片标题",
            "bullets": ["要点1", "要点2", "要点3"],
            "exam_angle": "常考角度或记忆线索",
            "images": [
                {
                    "path": "images/example.jpg",
                    "caption": "图片说明",
                }
            ],
        }
    ]
}


BOOK_PROFILE_SCHEMA: dict[str, Any] = {
    "book_title": "教材完整名称",
    "short_title": "适合文件名和播客主题的短标题",
    "subject": "历史",
    "grade": "年级或学段",
    "volume": "上册/下册/必修等",
    "audience": "目标听众",
    "duration": "播客预计时长",
    "exam_goal": "复习或考试目标",
    "basename": "输出文件名前缀",
    "sidebar_titles": ["相关史事", "问题思考"],
    "related_history_titles": ["相关史事"],
    "question_titles": ["问题思考"],
    "toc_titles": ["目录"],
    "toc_end_markers": ["附录", "大事年表"],
    "unit_patterns": ["^第[一二三四五六七八九十百千]+单元"],
    "lesson_patterns": ["^第\\s*(\\d+)\\s*课\\s*(.*)$"],
}


CONTENT_PLAN_SCHEMA: dict[str, Any] = {
    "topic": "播客主题",
    "audience": "目标听众",
    "duration": "预计时长",
    "sections": [
        {
            "title": "播客和 PPT 共享章节标题",
            "source_units": ["对应单元"],
            "source_lessons": ["对应课程"],
            "why_grouped": "为什么这样合并",
            "importance_focus": "本章节重点",
            "suggested_slide_count": 3,
        }
    ],
}


PODCAST_FORMAT_RULES = """你是一名播客讲稿撰写助手。请根据我提供的主题/资料，生成一份双人对话式播客讲解稿。

必须严格遵守以下输出格式：

1. 开头两行：第一行须含「播客讲解稿」并写明主题（可用《主题》 · 播客讲解稿 等形式）；第二行用自然中文说明适合谁听、大约多长即可
   （例如「适合初中生收听 · 总时长约30-35分钟」，不强制书名号或「总时长约」字面）。

2. 使用这一行作为分隔符：
═══════════════════════════════════════════════════════

3. 每个标准章节一块的结构必须一致（【播客结束】除外）：
   - 章节标题单独一行，如【开场】、【第一部分：……】、【结束语】；
   - 标题行后可以空一行；
   - 该章第一条对白必须以「主持人：」开头，章内须至少出现一行「嘉宾：」；
   - 该章全部对白结束后，单独一行使用上面的分隔符，再进入下一章标题。

4. 章节标题行允许的格式示例：
【开场】
【第一部分：章节标题】
【第二部分：章节标题】
……
【结束语】
【播客结束】（该行后不得再有任何内容）

5. 正文只能使用两种说话人标签：
主持人：
嘉宾：

6. 每一条对话必须单独成行，格式必须严格为：
主持人：这里是主持人说的话
嘉宾：这里是嘉宾说的话

7. 不要输出 Markdown 标题、列表符号、表格、代码块、括号备注、舞台提示、音效提示、旁白、时间戳。
8. 不要使用“主持人A”“嘉宾B”“旁白”等其他角色名。
9. 章节标题行不要加说话人标签。
10. 语言要口语化、适合直接 TTS 朗读；避免过长句，每句尽量自然停顿。
11. 主持人主要负责提问、承接、总结、引导节奏。
12. 嘉宾主要负责讲解、举例、解释因果关系、归纳重点。
13. 内容要有清晰结构：开场 → 若干主题部分 →（总复习/重点回顾，如有）→ 结束语 → 播客结束。
14. 如果是教学内容，要多使用“为什么”“怎么记”“考试常考什么”“这背后的因果链是什么”等问答方式。
15. 输出最终稿，不要解释你的写作过程。

样例（节选，注意章节块与分隔符）：

《……》 · 播客讲解稿
适合初中生收听 · 总时长约30-35分钟
═══════════════════════════════════════════════════════

【开场】

主持人：大家好，欢迎收听这期历史复习播客。我是小知。
嘉宾：大家好，我是老陈。今天咱们要一口气梳理完七年级中国古代史的全部内容，上册加下册，从元谋人到清朝闭关锁国。
主持人：内容很多啊，老陈。很多同学觉得上下册事件太多，记不住，你有什么建议？
嘉宾：我的建议还是那八个字——别背孤立的事件，要串因果链。今天咱们用问答讨论的方式，把这条主线从头到尾串一遍。建议你边听边在脑子里过PPT的页面。

═══════════════════════════════════════════════════════

【第一部分：章节标题】

主持人：（本章提问或过渡）
嘉宾：（本章讲解）

═══════════════════════════════════════════════════════

【结束语】

主持人：（收束与致谢）
嘉宾：（复习建议或结语）

═══════════════════════════════════════════════════════
【播客结束】"""


def knowledge_lesson_prompt(
    unit_title: str,
    unit_subtitle: str,
    lesson_payload: dict[str, Any],
    *,
    book_context: dict[str, Any] | None = None,
) -> str:
    book_context = book_context or {}
    payload = {
        "task": (
            "从这一课教材资料中抽取重大事件/核心知识点、相关史事、因果影响、可能考点，"
            "并汇总问题思考及答案。内容要结构完整但不必详尽，适合教材复习和考试强化。"
        ),
        "book_context": book_context,
        "unit": {"title": unit_title, "subtitle": unit_subtitle},
        "lesson_source": lesson_payload,
        "output_json_schema": KNOWLEDGE_JSON_SCHEMA,
        "rules": [
            "只输出 JSON object。",
            "重大事件不等于所有段落；优先选择教材主线、制度、战争、经济文化变化、民族关系和对外关系。",
            "相关史事必须尽量关联到最相近的重大事件，并说明关联原因。",
            "问题思考的 answer 字段要直接作答，语言适合学生复习。",
            "images 只能从输入中已有的图片路径选择，不能编造图片路径。",
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def podcast_prompt(
    knowledge_json: dict[str, Any],
    *,
    topic: str,
    audience: str,
    duration: str,
    content_plan: dict[str, Any] | None = None,
) -> str:
    content_plan = content_plan or {}
    payload = {
        "task": "根据结构化 JSON 生成双人对话式播客讲解稿。",
        "topic": topic,
        "audience": audience,
        "duration": duration,
        "content_plan": content_plan,
        "format_rules": PODCAST_FORMAT_RULES,
        "strict_requirements": [
            "必须只输出最终播客稿正文，不要解释写作过程。",
            "章节序号必须使用中文数字，例如【第一部分：...】，不要使用【第1部分：...】。",
            "每个章节标题（除【播客结束】）后，首句对白必须是「主持人：」；该章至少一行「嘉宾：」；"
            "该章对白结束后必须接一行完整分隔符，再进入下一章。",
            "【播客结束】必须是全文最后一个非空行，其后不得有任何文字。",
            "如果 content_plan.sections 非空，播客主体章节必须使用其中的 title，顺序保持一致。",
        ],
        "content": knowledge_json,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def ppt_outline_prompt(
    knowledge_json: dict[str, Any],
    *,
    slide_count: str,
    podcast_sections: list[str] | None = None,
) -> str:
    podcast_sections = podcast_sections or []
    payload = {
        "task": "根据结构化 JSON 生成紧凑版 PPT 大纲 JSON，PPT 章节必须与 podcast 实际章节严格对齐。",
        "slide_count": slide_count,
        "podcast_sections": podcast_sections,
        "output_json_schema": PPT_OUTLINE_SCHEMA,
        "rules": [
            "只输出 JSON object。",
            "slides 数量控制在指定范围。",
            "每页 bullets 控制在 3-5 条。",
            "每页尽量有 exam_angle。",
            "images 只能从知识 JSON 中已有图片路径选择，不能编造图片路径。",
            "如果 podcast_sections 非空，slides[].section 必须完全等于 podcast_sections 中的某一项，不能改写、缩写或新增章节名。",
            "每个 podcast_sections 中的章节至少要有 1 页幻灯片覆盖，便于 podcast text 和 PPTX 一一对应。",
        ],
        "content": knowledge_json,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def book_profile_prompt(profile_summary: dict[str, Any]) -> str:
    payload = {
        "task": "根据 MinerU 教材结构摘要推断通用 BookProfile，用于后续解析、播客和 PPT 生成。",
        "profile_summary": profile_summary,
        "output_json_schema": BOOK_PROFILE_SCHEMA,
        "rules": [
            "只输出 JSON object。",
            "不要把某一本样例教材的年级、册次或章节写死；必须基于输入摘要判断。",
            "sidebar_titles 应包含教材中观察到的栏目标题。",
            "basename 应短、稳定、适合作为文件名前缀。",
            "如果无法确定字段，使用空字符串或合理通用默认值。",
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def content_plan_prompt(knowledge_json: dict[str, Any], book_profile: dict[str, Any]) -> str:
    payload = {
        "task": (
            "根据结构化知识 JSON 生成播客和 PPT 共享章节规划。"
            "章节应尽量和教材单元/课保持一致，同时允许按重大事件、因果关系和关联性进行合并优化。"
        ),
        "book_profile": book_profile,
        "output_json_schema": CONTENT_PLAN_SCHEMA,
        "rules": [
            "只输出 JSON object。",
            "sections 的顺序必须适合教学讲解和复习。",
            "不要机械逐课列出；如果若干课程主题关联紧密，可以合并。",
            "不要漏掉全书主线重大事件。",
            "最后应包含总复习、重点回顾或高频考点类章节。",
            "每个 section.title 将直接用于 podcast 章节标题和 PPT slides[].section。",
        ],
        "content": knowledge_json,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)
