"""Render extracted textbook knowledge as a single HTML report."""

from __future__ import annotations

import html
import json
from pathlib import Path

from .models import CausalLink, HistoricalEvent, MindmapNode, ReportData, Section, to_plain_data


def write_html_report(report: ReportData, output_file: Path) -> None:
    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text(render_html_report(report), encoding="utf-8")


def render_html_report(report: ReportData) -> str:
    mermaid_source = render_mermaid_mindmap(report.mindmap)
    events_by_id = {event.id: event for event in report.events}
    grouped_events = _group_events_by_importance(report.events)
    report_json = json.dumps(to_plain_data(report), ensure_ascii=False)
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{_escape(report.title)} - 教材知识报告</title>
  <script src="https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js"></script>
  <style>
    :root {{
      color-scheme: light dark;
      --bg: #f7f3ea;
      --panel: #fffaf0;
      --ink: #2c2418;
      --muted: #6f6250;
      --line: #d7c4a3;
      --accent: #8f4f24;
      --accent-soft: #f1d3bd;
    }}
    body {{
      margin: 0;
      background: var(--bg);
      color: var(--ink);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans CJK SC", sans-serif;
      line-height: 1.65;
    }}
    main {{ max-width: 1180px; margin: 0 auto; padding: 32px 20px 64px; }}
    h1, h2, h3 {{ line-height: 1.25; }}
    h1 {{ font-size: 2.2rem; margin-bottom: 0.2rem; }}
    h2 {{ border-left: 6px solid var(--accent); padding-left: 12px; margin-top: 40px; }}
    .summary, .panel, .event-card, .timeline-item {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 14px;
      box-shadow: 0 8px 24px rgba(70, 45, 18, 0.08);
    }}
    .summary {{ padding: 18px 22px; color: var(--muted); }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 16px; }}
    .panel {{ padding: 18px; }}
    .outline ul {{ margin: 0.3rem 0 0.7rem 1.2rem; padding: 0; }}
    .timeline {{ position: relative; margin-left: 18px; padding-left: 22px; border-left: 3px solid var(--line); }}
    .timeline-item {{ position: relative; margin: 0 0 14px 0; padding: 14px 18px; }}
    .timeline-item::before {{ content: ""; position: absolute; left: -31px; top: 22px; width: 14px; height: 14px; border-radius: 999px; background: var(--panel); border: 3px solid var(--line); }}
    .timeline-item.important::before {{ border-color: var(--accent); background: var(--accent-soft); }}
    .timeline-item.general::before {{ border-color: #b9823c; }}
    details summary {{ cursor: pointer; font-weight: 700; font-size: 1.05rem; }}
    details summary::marker {{ color: var(--accent); }}
    .event-detail {{ margin-top: 12px; }}
    .related-list {{ columns: 2 360px; column-gap: 24px; }}
    .related-list li {{ break-inside: avoid; margin-bottom: 10px; }}
    .time {{ font-weight: 700; color: var(--accent); }}
    .tag {{ display: inline-block; padding: 2px 8px; border-radius: 999px; background: var(--accent-soft); color: var(--accent); font-size: 0.82rem; margin-left: 8px; }}
    .event-card {{ padding: 18px; margin-bottom: 16px; }}
    .source {{ color: var(--muted); font-size: 0.92rem; }}
    .causal-link {{ margin-bottom: 12px; padding-bottom: 12px; border-bottom: 1px dashed var(--line); }}
    textarea {{
      width: 100%;
      min-height: 280px;
      box-sizing: border-box;
      border: 1px solid var(--line);
      border-radius: 12px;
      padding: 12px;
      background: var(--panel);
      color: var(--ink);
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    }}
    .mermaid {{ background: var(--panel); border: 1px solid var(--line); border-radius: 12px; padding: 16px; overflow: auto; }}
    @media (prefers-color-scheme: dark) {{
      :root {{ --bg: #17130f; --panel: #211b15; --ink: #f3e8d6; --muted: #c7b79d; --line: #473827; --accent: #f0a063; --accent-soft: #463020; }}
    }}
  </style>
</head>
<body>
<main>
  <h1>{_escape(report.title)} 教材知识报告</h1>
  <div class="summary">共识别 {_escape(str(len(report.events)))} 个历史事件，其中重要事件 {_escape(str(len(grouped_events["important"])))} 个，一般事件 {_escape(str(len(grouped_events["general"])))} 个，关联事件 {_escape(str(len(grouped_events["related"])))} 个。报告基于 MinerU 解析内容生成，事件抽取、重要性判断和扩展解释来自大模型。</div>

  <section>
    <h2>教材大纲</h2>
    <div class="panel outline">{_render_outline(report.outline)}</div>
  </section>

  <section>
    <h2>重要事件时间轴</h2>
    {_render_expandable_timeline(grouped_events["important"], default_open=True)}
  </section>

  <section>
    <h2>一般事件时间轴</h2>
    {_render_expandable_timeline(grouped_events["general"], default_open=False)}
  </section>

  <section>
    <h2>关联事件列表</h2>
    <div class="panel">{_render_related_event_list(grouped_events["related"])}</div>
  </section>

  <section>
    <h2>事件关联与因果说明</h2>
    <div class="panel">{_render_causal_links(report.causal_links, events_by_id)}</div>
  </section>

  <section>
    <h2>可编辑思维导图</h2>
    <div class="grid">
      <div class="panel">
        <h3>Mermaid 源码</h3>
        <textarea spellcheck="false">{_escape(mermaid_source)}</textarea>
      </div>
      <div class="panel">
        <h3>渲染预览</h3>
        <pre class="mermaid">{_escape(mermaid_source)}</pre>
      </div>
    </div>
  </section>

  <script type="application/json" id="report-data">{_escape(report_json)}</script>
  <script>if (window.mermaid) {{ mermaid.initialize({{ startOnLoad: true, theme: "default" }}); }}</script>
</main>
</body>
</html>
"""


def render_mermaid_mindmap(root: MindmapNode) -> str:
    lines = ["mindmap"]
    _append_mindmap_node(lines, root, 1)
    return "\n".join(lines)


def _append_mindmap_node(lines: list[str], node: MindmapNode, depth: int) -> None:
    indent = "  " * depth
    lines.append(f"{indent}{_mindmap_label(node.title)}")
    for child in node.children:
        _append_mindmap_node(lines, child, depth + 1)


def _render_outline(section: Section) -> str:
    if not section.children:
        return ""
    items = []
    for child in section.children:
        page = _page_label(child)
        items.append(f"<li><strong>{_escape(child.title)}</strong>{page}{_render_outline(child)}</li>")
    return f"<ul>{''.join(items)}</ul>"


def _render_expandable_timeline(events: list[HistoricalEvent], default_open: bool) -> str:
    if not events:
        return "<div class=\"panel\"><p>暂无此级别事件。</p></div>"
    return "\n".join(
        f"""<article class="timeline-item {_escape(event.importance)}">
  <details{_details_open(default_open)}>
    <summary><span class="time">{_escape(event.time_label)}</span> {_escape(event.title)} <span class="tag">{_importance_label(event.importance)}</span></summary>
    <div class="event-detail">
      <p>{_escape(_event_detail(event))}</p>
      <p><strong>基本描述：</strong>{_escape(event.basic_description)}</p>
      {_importance_reason(event)}
      <p class="source">{_escape(event.section_title)}{_source_pages(event)}</p>
    </div>
  </details>
</article>"""
        for event in events
    )


def _render_related_event_list(events: list[HistoricalEvent]) -> str:
    if not events:
        return "<p>暂无关联事件。</p>"
    items = []
    for event in events:
        items.append(
            f"""<li>
  <strong>{_escape(event.time_label)} {_escape(event.title)}</strong>
  <p>{_escape(event.basic_description)}</p>
  {_importance_reason(event)}
  <p class="source">{_escape(event.section_title)}{_source_pages(event)}</p>
</li>"""
        )
    return f"<ul class=\"related-list\">{''.join(items)}</ul>"


def _render_causal_links(links: list[CausalLink], events_by_id: dict[str, HistoricalEvent]) -> str:
    if not links:
        return "<p>未生成因果关联。</p>"
    rendered = []
    for link in links:
        source = events_by_id.get(link.source_event_id)
        target = events_by_id.get(link.target_event_id)
        if source is None or target is None:
            continue
        rendered.append(
            f"""<div class="causal-link">
  <strong>{_escape(source.title)}</strong> → <strong>{_escape(target.title)}</strong>
  <span class="tag">{_escape(link.relation_type)}</span>
  <p>{_escape(link.explanation)}</p>
  {_causal_evidence(link)}
</div>"""
        )
    return "\n".join(rendered) if rendered else "<p>未生成因果关联。</p>"


def _source_pages(event: HistoricalEvent) -> str:
    pages = sorted({ref.page_idx for ref in event.source_refs if ref.page_idx is not None})
    if not pages:
        return ""
    return f"；PDF 页序：{', '.join(str(page + 1) for page in pages)}"


def _page_label(section: Section) -> str:
    if section.start_page is None:
        return ""
    if section.end_page is not None and section.end_page != section.start_page:
        return f" <span class=\"source\">PDF 页序 {section.start_page + 1}-{section.end_page + 1}</span>"
    return f" <span class=\"source\">PDF 页序 {section.start_page + 1}</span>"


def _importance_label(importance: str) -> str:
    return {
        "important": "重要事件",
        "general": "一般事件",
        "related": "关联事件",
        "very_major": "非常重要",
        "major": "重要事件",
        "normal": "简要事件",
        "minor": "简要事件",
    }.get(importance, importance)


def _count_importance(events: list[HistoricalEvent], importance: str) -> int:
    return sum(1 for event in events if event.importance == importance)


def _group_events_by_importance(events: list[HistoricalEvent]) -> dict[str, list[HistoricalEvent]]:
    grouped = {"important": [], "general": [], "related": []}
    for event in events:
        if event.importance in {"important", "very_major", "major"}:
            grouped["important"].append(event)
        elif event.importance in {"related", "background", "context"}:
            grouped["related"].append(event)
        else:
            grouped["general"].append(event)
    return grouped


def _event_detail(event: HistoricalEvent) -> str:
    return event.model_expansion or event.basic_description


def _importance_reason(event: HistoricalEvent) -> str:
    if not event.importance_reason:
        return ""
    return f"<p><strong>重要性依据：</strong>{_escape(event.importance_reason)}</p>"


def _causal_evidence(link: CausalLink) -> str:
    if not link.evidence_type and not link.evidence_quote:
        return ""
    quote = f"；证据：{link.evidence_quote}" if link.evidence_quote else ""
    return f"<p class=\"source\">证据类型：{_escape(link.evidence_type)}{_escape(quote)}</p>"


def _details_open(default_open: bool) -> str:
    return " open" if default_open else ""


def _mindmap_label(text: str) -> str:
    label = " ".join(text.replace("(", "（").replace(")", "）").split())
    label = label[:42] if len(label) > 42 else label
    return label or "未命名"


def _escape(value: str) -> str:
    return html.escape(value, quote=True)
