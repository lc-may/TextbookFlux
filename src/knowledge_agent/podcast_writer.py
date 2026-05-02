"""Podcast script persistence and format validation."""

from __future__ import annotations

import re
from pathlib import Path


SEPARATOR = "═══════════════════════════════════════════════════════"
SECTION_RE = re.compile(r"^【(开场|第[一二三四五六七八九十]+部分：[^】]+|结束语|播客结束)】$")
SPEAKER_PREFIXES = ("主持人：", "嘉宾：")
INVALID_ROLE_RE = re.compile(r"^(主持人[A-Za-z0-9一二三四五六七八九十]|嘉宾[A-Za-z0-9一二三四五六七八九十]|旁白|主持人[（(]|嘉宾[（(])[:：]")
PART_SECTION_RE = re.compile(r"^【第[一二三四五六七八九十]+部分：([^】]+)】$")
END_MARKER = "【播客结束】"


def write_podcast_script(script: str, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(_normalize_newlines(script).strip() + "\n", encoding="utf-8")


def _meta_title_ok(line: str) -> bool:
    """第一行：须点明播客讲解稿（放宽《》与分隔符形式）。"""
    return "播客讲解稿" in line


def _meta_audience_duration_ok(line: str) -> bool:
    """第二行：须体现适合谁听、大概多长（放宽书名号与「总时长约」字面）。"""
    if "适合" not in line:
        return False
    return any(k in line for k in ("收听", "听众", "同学", "读者", "时长", "分钟", "约"))


def _validate_chapter_blocks(non_empty: list[str], errors: list[str]) -> None:
    """每个章节：【标题】→ 至少一行主持人与一行嘉宾 → 分隔符；播客结束除外。"""
    for i, line in enumerate(non_empty):
        if not SECTION_RE.match(line):
            continue
        if line == END_MARKER:
            if i + 1 < len(non_empty):
                errors.append("【播客结束】之后不得再有内容。")
            continue

        if i + 1 >= len(non_empty):
            errors.append(f"章节「{line}」后缺少对话。")
            continue
        if not non_empty[i + 1].startswith("主持人："):
            errors.append(
                f"章节「{line}」在标题行之后，首条对白必须以「主持人：」开头"
                f"（标题与对白之间可空一行，但不要插入其他文字）。"
            )

        j = i + 1
        has_guest = False
        block_ok = True
        while j < len(non_empty):
            cur = non_empty[j]
            if cur == SEPARATOR:
                break
            if cur.startswith("【"):
                errors.append(f"章节「{line}」应在下一段章节前插入分隔符，而不是直接出现：{cur[:40]}")
                block_ok = False
                break
            if INVALID_ROLE_RE.match(cur) or cur.startswith("旁白："):
                errors.append(f"不允许使用其他角色名：{cur[:40]}")
                block_ok = False
                break
            if not cur.startswith(SPEAKER_PREFIXES):
                errors.append(f"章节「{line}」内只能接「主持人：」「嘉宾：」对白行：{cur[:40]}")
                block_ok = False
                break
            if cur in SPEAKER_PREFIXES:
                errors.append("对话行不能为空：说话人标签后须有内容。")
                block_ok = False
                break
            if cur.startswith("嘉宾："):
                has_guest = True
            j += 1

        if not block_ok:
            continue
        if j >= len(non_empty) or non_empty[j] != SEPARATOR:
            errors.append(f"章节「{line}」的对话块之后必须使用完整分隔符行。")
        elif not has_guest:
            errors.append(f"章节「{line}」内须至少包含一行「嘉宾：」对白。")


def validate_podcast_script(script: str) -> list[str]:
    errors: list[str] = []
    lines = _normalize_newlines(script).splitlines()
    non_empty = [line.strip() for line in lines if line.strip()]

    if len(non_empty) < 6:
        return ["播客稿过短。"]
    if not _meta_title_ok(non_empty[0]):
        errors.append("第一行须说明这是播客讲解稿（例如含「播客讲解稿」）。")
    if not _meta_audience_duration_ok(non_empty[1]):
        errors.append("第二行须简要说明适合谁收听以及大致时长。")
    if len(non_empty) < 3 or non_empty[2] != SEPARATOR:
        errors.append("开头两行之后必须立即使用指定分隔符。")
    if "【开场】" not in non_empty:
        errors.append("缺少【开场】章节。")
    if "【结束语】" not in non_empty:
        errors.append("缺少【结束语】章节。")
    if END_MARKER not in non_empty:
        errors.append("缺少【播客结束】标记。")
    if not any(line.startswith("【第一部分：") for line in non_empty):
        errors.append("缺少【第一部分：...】章节。")
    if any(re.match(r"^【第\d+部分：", line) for line in non_empty):
        errors.append("章节序号必须使用中文数字，不能使用阿拉伯数字。")

    section_positions = [
        index for index, line in enumerate(non_empty) if line.startswith("【") and line.endswith("】")
    ]
    for index in section_positions:
        line = non_empty[index]
        if not SECTION_RE.match(line):
            errors.append(f"章节标题格式错误：{line}")
            continue
        if index == 0 or non_empty[index - 1] != SEPARATOR:
            errors.append(f"章节前缺少指定分隔符：{line}")

    _validate_chapter_blocks(non_empty, errors)

    for line in non_empty[2:]:
        if line == SEPARATOR or SECTION_RE.match(line):
            continue
        if line.startswith("【") or line.endswith("】"):
            errors.append(f"章节标题格式错误：{line[:40]}")
            continue
        if INVALID_ROLE_RE.match(line) or line.startswith("旁白："):
            errors.append(f"不允许使用其他角色名：{line[:40]}")
            continue
        if line.startswith(SPEAKER_PREFIXES):
            if line in SPEAKER_PREFIXES:
                errors.append(f"对话行不能为空：{line}")
            continue
        if line.startswith("主持人") or line.startswith("嘉宾"):
            errors.append(f"说话人标签格式错误：{line[:40]}")
        elif line.startswith(("-", "*", "#", "|", "```")):
            errors.append(f"不应包含 Markdown 或表格格式：{line[:40]}")
    return errors


def extract_podcast_sections(script: str) -> list[str]:
    """Extract actual topic section titles from a validated podcast script."""
    sections: list[str] = []
    for raw_line in _normalize_newlines(script).splitlines():
        line = raw_line.strip()
        match = PART_SECTION_RE.match(line)
        if match:
            sections.append(match.group(1).strip())
    return sections


def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")
