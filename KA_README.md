# knowledge_agent Guide

`knowledge_agent` is the core module in this repository for turning MinerU textbook parsing results into review-ready study materials. It currently provides two main workflows:

- `mineru-extract-knowledge`: generate an HTML knowledge report
- `history-content-build`: generate structured review JSON, podcast TXT, PPT outline JSON, and PPTX

If you want the full end-to-end pipeline, including MinerU parsing, TTS, per-slide audio, and MP4 generation, see `README.md` / `README_zh.md`.

## Input Requirements

The input should be a MinerU output directory, for example:

```text
out/义务教育教科书·中国历史八年级上册/
```

The current code loads source content in this order:

1. `content_list_v2.json`
2. fallback to `*_content_list.json` if v2 is missing
3. `full.md` if present
4. images from `images/` by default

If the directory does not contain a recognizable MinerU content list, the command exits with an error.

## LLM Configuration

`knowledge_agent` uses exactly two OpenAI-compatible sessions:

- `basic`
- `advanced`

The default config file is `.knowledge_agent` in the repository root.

Actual precedence for each session field is:

```text
CLI arguments > .knowledge_agent > environment variables > built-in defaults
```

Common environment variables:

```bash
export BASIC_OPENAI_API_KEY="your-basic-key"
export ADVANCED_OPENAI_API_KEY="your-advanced-key"
```

Current repository template:

```ini
basic-api-key=
basic-base-url=https://api.deepseek.com
basic-model=deepseek-v4-flash
basic-max-tokens=131072
basic-thinking-mode=disabled
basic-reasoning-effort=high

advanced-api-key=
advanced-base-url=https://api.deepseek.com
advanced-model=deepseek-v4-pro
advanced-max-tokens=262144
advanced-thinking-mode=enabled
advanced-reasoning-effort=max

thinking-mode=disabled
max-json-retries=3

profile-level=basic
knowledge-level=basic
section-plan-level=basic
podcast-level=basic
ppt-level=basic

extraction-level=basic
event-expansion-level=basic
importance-calibration-level=advanced
causality-level=advanced
mindmap-level=advanced
```

Notes:

- `mineru-extract-knowledge` uses `extraction-level`, `event-expansion-level`, `importance-calibration-level`, `causality-level`, and `mindmap-level`
- `history-content-build` uses `profile-level`, `knowledge-level`, `section-plan-level`, `podcast-level`, and `ppt-level`
- if `history-content-build` does not configure these levels at all, the code falls back to `profile=basic` and the other four stages default to `advanced`
- the checked-in `.knowledge_agent` template currently sets all five `history-content-build` stages to `basic`

## Workflow 1: HTML Knowledge Report

Command:

```bash
mineru-extract-knowledge \
  --input-dir out/document_2 \
  --output-file out/document_2/knowledge_report.html
```

Source-tree form:

```bash
PYTHONPATH=src python3 -m knowledge_agent \
  --input-dir out/document_2 \
  --output-file out/document_2/knowledge_report.html
```

Dry-run mode without LLM calls:

```bash
PYTHONPATH=src python3 -m knowledge_agent \
  --input-dir out/document_2 \
  --output-file out/document_2/knowledge_report.html \
  --dry-run
```

### Actual Output

The current HTML report includes:

- textbook outline
- event timelines grouped by importance
- basic descriptions and expanded explanations for events
- strictly filtered causality explanations
- editable Mermaid mindmap source and preview
- embedded structured `report-data` JSON

### Actual Processing Flow

```mermaid
flowchart TD
    A[MinerU blocks] --> B[build textbook outline]
    B --> C[extract events from full lesson text blocks]
    C --> D[batch-expand event descriptions]
    D --> E[calibrate importance across the full book]
    E --> F[generate strict causal links]
    F --> G[optimize Mermaid mindmap]
    G --> H[render HTML]
```

### Key Implementation Details

- event extraction is not driven by hard-coded time regexes or keyword heuristics in LLM mode; it reads lesson-level source text directly
- event expansion, importance calibration, causality, and mindmap optimization can each route to different LLM levels
- causal links are accepted only when they meet the strict confidence, relation-type, and evidence-type checks
- invalid LLM JSON is retried with an automatic repair prompt, up to `max-json-retries`
- `--dry-run` skips LLM calls and returns a rule-based skeleton instead

### Common Options

- `--config-file`
- `--extraction-level {basic,advanced}`
- `--event-expansion-level {basic,advanced}`
- `--importance-calibration-level {basic,advanced}`
- `--causality-level {basic,advanced}`
- `--mindmap-level {basic,advanced}`
- `--max-events-per-chunk`
- `--max-chars-per-chunk`
- `--thinking-mode {auto,on,off}`
- `--reasoning-effort`

## Workflow 2: Structured Review JSON, Podcast, and PPT

Command:

```bash
history-content-build --input-dir out/document_2
```

Source-tree form:

```bash
PYTHONPATH=src python3 -m knowledge_agent.history_content_cli \
  --input-dir out/document_2
```

Optional overrides:

```bash
history-content-build \
  --input-dir out/document_2 \
  --output-dir out/generated \
  --basename 中国历史八年级上册 \
  --profile-file profile.json \
  --book-title "义务教育教科书·中国历史八年级上册" \
  --topic "中国历史八年级上册考点强化" \
  --audience "期末复习的初中学生" \
  --duration "30-40 分钟" \
  --exam-goal "期末/中考考点强化"
```

### Generated Files

```text
<basename>_book_profile.json
<basename>_教材结构索引.json
<basename>_重大事件考点.json
<basename>_content_plan.json
<basename>_考点强化播客讲解稿.txt
<basename>_PPT大纲.json
<basename>_考点强化PPT.pptx
```

### Actual Processing Flow

```mermaid
flowchart TD
    A[MinerU output directory] --> B[first parse with default profile]
    B --> C[infer BookProfile]
    C --> D[merge defaults, file overrides, and CLI overrides]
    D --> E[re-parse with final profile]
    E --> F[generate 重大事件考点.json]
    F --> G[generate content_plan.json]
    G --> H[generate and validate podcast TXT]
    H --> I[extract actual podcast sections]
    I --> J[generate PPT大纲.json]
    J --> K[render PPTX with python-pptx]
```

### BookProfile

`BookProfile` is the key intermediate configuration for this pipeline. It controls:

- textbook title, short title, audience, duration, exam goal, and output basename
- TOC titles and TOC end markers
- sidebar titles such as `相关史事` and `问题思考`
- regex patterns for unit and lesson titles
- sidebar resume behavior based on bounding boxes

Merge priority:

```text
CLI overrides > profile file > inferred profile > default profile
```

### Content Plan

`content_plan.json` is the shared section plan for both podcast and PPT generation.

Each section contains:

- `title`
- `source_units`
- `source_lessons`
- `why_grouped`
- `importance_focus`
- `suggested_slide_count`

The `title` field is reused directly in:

- podcast chapter headings such as `【第一部分：...】`
- the PPT slide `section` field

### Podcast Script Validation Rules

The current code validates the generated podcast TXT strictly. Requirements include:

- line 1 must clearly identify the file as a podcast script
- line 2 must describe the intended audience and approximate duration
- the full `═══════════════════════════════════════════════════════` separator line is required
- the script must contain `【开场】`, at least one `【第一部分：...】`, `【结束语】`, and `【播客结束】`
- only `主持人：` and `嘉宾：` are allowed
- section numbering must use Chinese numerals, not forms like `【第1部分：...】`

If the first generation does not pass validation, the code asks the model to repair it once; if the repaired result still fails, the command exits with an error.

### PPTX Rendering Behavior

The current `pptx_writer.py` behaves as follows:

- always renders in 16:9
- uses a compact layout of `title + bullets + exam_angle + optional image`
- uses at most the first image in each slide spec
- inserts a placeholder box instead of failing the whole run when an image is missing or unreadable
- requires `python-pptx`; if it is not installed, the command raises an explicit error

### Common Options

- `--output-dir`
- `--basename`
- `--profile-file`
- `--book-title`
- `--topic`
- `--audience`
- `--duration`
- `--exam-goal`
- `--profile-level {basic,advanced}`
- `--knowledge-level {basic,advanced}`
- `--section-plan-level {basic,advanced}`
- `--podcast-level {basic,advanced}`
- `--ppt-level {basic,advanced}`
- `--skip-json`
- `--skip-podcast`
- `--skip-pptx`
- `--dry-run`

## Recommended Usage Order

Recommended sequence:

1. Run `mineru-parse-pdfs` first to get a clean MinerU output directory
2. Run `mineru-extract-knowledge` once to inspect extraction quality and causal links
3. Run `history-content-build` to produce the JSON, podcast script, and PPTX
4. Use `--skip-json` if you only want to reuse an existing knowledge JSON
5. Use `--skip-pptx` if you do not want to generate PPTX yet

## Related Docs

- `README.md`: full English overview
- `README_zh.md`: full Chinese overview
- `KA_README_zh.md`: Chinese version of this focused guide
