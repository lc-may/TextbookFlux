# History Textbook Study Material Pipeline

This repository turns MinerU-parsed history textbook PDFs into study assets for junior-high review:

- parsed textbook folders from the MinerU precise parsing API
- an HTML knowledge report with timeline, causality, and Mermaid mindmap
- structured review JSON
- a validated two-speaker podcast script
- a PPT outline JSON and rendered PPTX
- a full MP3 podcast
- slide-level MP3 narration files
- a final MP4 that combines slide images with narration

## Textbook PDFs

Corresponding textbook PDFs can be downloaded from [TapXWorld/ChinaTextbook](https://github.com/TapXWorld/ChinaTextbook). Thanks to the [ChinaTextbook](https://github.com/TapXWorld/ChinaTextbook) maintainers for their support and for making these open educational resources available.

## Modules

| Module | Entry point | What it does |
| --- | --- | --- |
| `mineru_pdf_parser` | `mineru-parse-pdfs` | Upload local PDFs to MinerU and download extracted results. |
| `knowledge_agent` | `mineru-extract-knowledge` | Build an HTML knowledge report from one MinerU output directory. |
| `knowledge_agent` | `history-content-build` | Generate book profile, textbook index, review JSON, podcast TXT, PPT outline JSON, and PPTX. |
| `qwen_tts_podcast` | `qwen-tts-podcast` | Convert a validated podcast TXT script into one MP3 with resumable WAV caching. |
| `qwen_tts_podcast_seperation` | `qwen-tts-podcast-seperation` | Split the cached WAV segments back into banner-delimited `slide_NNN.mp3` files. |
| `podcast_video` | `build-podcast-video` | Export PPTX slides to PNG, pair them with `slide_NNN.mp3`, and build one MP4. |

## Requirements

- Python 3.10+
- `python3 -m pip install -e .`
- `python3 -m pip install python-pptx` if you want `history-content-build` to render PPTX files
- `ffmpeg` and `ffprobe` if you want to build video
- `LibreOffice` (`soffice` or `libreoffice`) and `pdftoppm` if you want `build-podcast-video` to export slide PNGs from PPTX

Notes:

- `podcast_video` does not have a `__main__.py`. In source-tree mode, use `python3 -m podcast_video.cli`, not `python3 -m podcast_video`.
- `history-content-build` can still generate JSON and podcast text without `python-pptx` when you pass `--skip-pptx`.

## Installation

```bash
python3 -m pip install -e .
python3 -m pip install python-pptx
```

All console scripts are defined in `pyproject.toml`:

```text
mineru-parse-pdfs
mineru-extract-knowledge
history-content-build
qwen-tts-podcast
qwen-tts-podcast-seperation
build-podcast-video
```

If you prefer running directly from the source tree, use `PYTHONPATH=src`.

## Configuration Files and Precedence

This repo keeps git-tracked template files for local configuration:

- `.mineru_token`
- `.knowledge_agent`
- `.tts_podcast`

Actual precedence follows the current code, not just the comments inside those files.

### MinerU token

`mineru-parse-pdfs` reads the token in this order:

1. `--token-file` contents
2. `MINERU_API_TOKEN`

If the token file exists but only contains comments or a blank `MINERU_API_TOKEN=`, the command falls back to the environment variable.

Example template:

```text
MINERU_API_TOKEN=
```

### knowledge_agent LLM sessions

`knowledge_agent` uses two OpenAI-compatible sessions, `basic` and `advanced`, from `.knowledge_agent`.

Recommended environment variables:

```bash
export BASIC_OPENAI_API_KEY="your-basic-key"
export ADVANCED_OPENAI_API_KEY="your-advanced-key"
```

For exact precedence, stage routing, checked-in defaults, and the full `BookProfile` / `content_plan` workflow, see `KA_README.md`.

### TTS settings

`qwen-tts-podcast` loads settings in this order:

1. CLI override such as `--model`
2. `.tts_podcast`
3. `DASHSCOPE_API_KEY` for the API key only
4. built-in defaults

Repository template:

```ini
DASHSCOPE_API_KEY=
base-url=https://dashscope.aliyuncs.com/api/v1
engine=qwen
model=qwen3-tts-flash
host-voice=Chelsie
guest-voice=Kai
language-type=Chinese
section-pause-seconds=3.0
mp3-bitrate=128
tts-max-retries=3
tts-timeout-seconds=60
optimize-instructions=false
```

CosyVoice notes from the current implementation:

- `engine=cosyvoice` is required for `cosyvoice-*` models.
- CosyVoice sample rates must be one of `8000`, `16000`, `22050`, `24000`, `44100`, or `48000`.
- `cosyvoice-v3.5-*` rejects known system voices like `longanyang`; use custom voice IDs instead.

## End-to-End Workflow

```mermaid
flowchart TD
    A[Local textbook PDFs] --> B[mineru-parse-pdfs]
    B --> C[MinerU output directory]
    C --> D[mineru-extract-knowledge]
    C --> E[history-content-build]
    D --> F[knowledge_report.html]
    E --> G[book_profile/index/knowledge JSON]
    E --> H[podcast TXT]
    E --> I[PPT outline JSON]
    E --> J[PPTX]
    H --> K[qwen-tts-podcast]
    K --> L[full MP3]
    K --> M[.tts_tmp WAV cache]
    H --> N[qwen-tts-podcast-seperation]
    M --> N
    N --> O[slide_NNN.mp3]
    J --> P[build-podcast-video]
    O --> P
    P --> Q[podcast_video.mp4]
```

## Step 1: Parse PDFs with MinerU

Install once:

```bash
python3 -m pip install -e .
```

Run from the installed script:

```bash
mineru-parse-pdfs --input-dir pdf --output-dir out
```

Run from source:

```bash
PYTHONPATH=src python3 -m mineru_pdf_parser --input-dir pdf --output-dir out
```

Parse only selected files:

```bash
mineru-parse-pdfs --input-dir pdf --pdf-file document_1.pdf --output-dir out
mineru-parse-pdfs --input-dir pdf --pdf-file document_1.pdf --pdf-file nested/document_2.pdf --output-dir out
```

Request extra MinerU formats:

```bash
mineru-parse-pdfs --input-dir pdf --output-dir out --export-format html
mineru-parse-pdfs --input-dir pdf --output-dir out --export-format docx --export-format latex
```

Useful options:

- `--model-version {pipeline,vlm}`
- `--language ch`
- `--batch-size 50`
- `--poll-interval 5`
- `--timeout 1800`
- `--enable-formula` / `--no-enable-formula`
- `--enable-table` / `--no-enable-table`
- `--is-ocr` / `--no-is-ocr`

Actual output behavior:

- each source PDF becomes `out/<pdf-stem>/`
- the output directory name comes from the local PDF filename, not MinerU's returned filename
- the parser fails if `out/<pdf-stem>/` already exists
- each result folder contains `mineru_result.zip` plus extracted files such as `content_list_v2.json`, `full.md`, `images/`, and optional MinerU exports

## Step 2: Build the HTML Knowledge Report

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

What the report contains:

- a textbook outline with page ranges
- importance-ranked event timelines
- per-event descriptions and importance reasons
- strict causal links only
- an editable Mermaid mindmap plus live preview
- embedded JSON payload for downstream inspection

For stage-specific LLM routing, JSON repair behavior, report internals, and dry-run details, see `KA_README.md`.

## Step 3: Build Structured Review Outputs, Podcast TXT, and PPTX

Command:

```bash
history-content-build --input-dir out/document_2
```

Source-tree form:

```bash
PYTHONPATH=src python3 -m knowledge_agent.history_content_cli \
  --input-dir out/document_2
```

Optional controls:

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

Reusable pipeline switches:

- `--skip-json` reuses an existing `<basename>_重大事件考点.json` if it already exists
- `--skip-podcast` skips podcast generation; if the podcast TXT already exists, it is still reused for PPT section alignment
- `--skip-pptx` stops after JSON and podcast generation
- `--dry-run` produces rule-based skeletons without LLM calls

Generated files:

```text
<basename>_book_profile.json
<basename>_教材结构索引.json
<basename>_重大事件考点.json
<basename>_content_plan.json
<basename>_考点强化播客讲解稿.txt
<basename>_PPT大纲.json
<basename>_考点强化PPT.pptx
```

This pipeline infers a textbook profile, builds the review JSON, generates a shared section plan for podcast and PPT, validates the podcast TXT script, and then renders the PPTX. For the detailed stage flow, `BookProfile` fields, `content_plan.json` schema, podcast validation rules, and PPT rendering behavior, see `KA_README.md`.

## Step 4: Synthesize the Full MP3 Podcast

Command:

```bash
qwen-tts-podcast \
  --input-file out/document_2/中国历史八年级上册_考点强化播客讲解稿.txt \
  --output-dir out/qwen_tts_podcast
```

Source-tree form:

```bash
PYTHONPATH=src python3 -m qwen_tts_podcast \
  --input-file out/document_2/中国历史八年级上册_考点强化播客讲解稿.txt \
  --output-dir out/qwen_tts_podcast
```

Dry-run parsing without calling TTS:

```bash
PYTHONPATH=src python3 -m qwen_tts_podcast \
  --input-file out/document_2/中国历史八年级上册_考点强化播客讲解稿.txt \
  --dry-run
```

What the command actually does:

- parses `【...】` section headings and `主持人：` / `嘉宾：` dialogue lines
- turns section headings into speakable host-voice segments, except `【播客结束】`
- inserts configurable silence before section headings after the first section
- synthesizes each segment to WAV
- writes resumable state into `.<script-stem>_tts_tmp/state.json`
- reuses completed WAV files when the segment fingerprint still matches
- concatenates WAV segments and encodes one MP3 with `lameenc`

Important note:

- temp WAVs and `state.json` are kept by default
- `--clean-temp-on-success` removes that cache after the final MP3 is written

Useful options:

- `--engine {qwen,cosyvoice}`
- `--model`
- `--host-voice`
- `--guest-voice`
- `--language-type`
- `--sample-rate`
- `--section-pause-seconds`
- `--instructions`
- `--optimize-instructions`
- `--tts-max-retries`
- `--tts-timeout-seconds`

## Step 5: Split the Cached WAVs into Slide MP3 Files

Command:

```bash
qwen-tts-podcast-seperation \
  --script out/document_2/中国历史八年级上册_考点强化播客讲解稿.txt \
  --tts-tmp out/qwen_tts_podcast/.中国历史八年级上册_考点强化播客讲解稿_tts_tmp \
  --output-dir out/slide_audio
```

Source-tree form:

```bash
PYTHONPATH=src python3 -m qwen_tts_podcast_seperation \
  --script out/document_2/中国历史八年级上册_考点强化播客讲解稿.txt \
  --tts-tmp out/qwen_tts_podcast/.中国历史八年级上册_考点强化播客讲解稿_tts_tmp \
  --output-dir out/slide_audio
```

Dry-run inspection:

```bash
qwen-tts-podcast-seperation \
  --script ...txt \
  --tts-tmp ..._tts_tmp \
  --output-dir out/slide_audio \
  --dry-run
```

What it uses:

- the original podcast TXT file
- banner-delimited script blocks separated by the `═` line
- cached segment metadata from `state.json`

What it writes:

```text
slide_001.mp3
slide_002.mp3
slide_003.mp3
...
```

Important behavior:

- slide numbering is based on script blocks that contain usable speech segments
- blocks with no matching WAV segments are skipped
- `--skip-incomplete` omits missing or unreadable WAVs instead of aborting

## Step 6: Build the Final MP4

Command with export:

```bash
build-podcast-video \
  --pptx out/document_2/中国历史八年级上册_考点强化PPT.pptx \
  --images-dir out/slide_images \
  --audios-dir out/slide_audio \
  --output video/podcast_video.mp4
```

Source-tree form:

```bash
PYTHONPATH=src python3 -m podcast_video.cli \
  --pptx out/document_2/中国历史八年级上册_考点强化PPT.pptx \
  --images-dir out/slide_images \
  --audios-dir out/slide_audio \
  --output video/podcast_video.mp4
```

Reuse existing `slide_*.png` files:

```bash
build-podcast-video \
  --skip-export \
  --images-dir out/slide_images \
  --audios-dir out/slide_audio \
  --output video/podcast_video.mp4
```

What the pipeline actually does:

1. Optionally export PPTX to PDF with LibreOffice.
2. Rasterize every PDF page to PNG with `pdftoppm`.
3. Rename slides to `slide_001.png`, `slide_002.png`, and so on.
4. Normalize each PNG to padded 1920x1080 RGB.
5. Match `slide_NNN.png` and `slide_NNN.mp3`.
6. Add configurable audio lead delay to slides 2 and later.
7. Encode one MP4 per slide.
8. Concatenate those slide segments into one H.264 + AAC MP4.

Useful options:

- `--skip-export`
- `--audio-delay 0.5`
- `--soffice-timeout 600`
- `--pdf-dpi 200`

Helpful implementation detail:

- if PDF export creates an extra trailing blank page, the pipeline automatically removes `slide_*.png` files whose index is above the last available `slide_*.mp3`

## Typical Command Sequence

```bash
python3 -m pip install -e .
python3 -m pip install python-pptx

mineru-parse-pdfs --input-dir pdf --output-dir out

mineru-extract-knowledge \
  --input-dir out/document_2 \
  --output-file out/document_2/knowledge_report.html

history-content-build --input-dir out/document_2

qwen-tts-podcast \
  --input-file out/document_2/历史教材_考点强化播客讲解稿.txt \
  --output-dir out/qwen_tts_podcast

qwen-tts-podcast-seperation \
  --script out/document_2/历史教材_考点强化播客讲解稿.txt \
  --tts-tmp out/qwen_tts_podcast/.历史教材_考点强化播客讲解稿_tts_tmp \
  --output-dir out/slide_audio

build-podcast-video \
  --pptx out/document_2/历史教材_考点强化PPT.pptx \
  --images-dir out/slide_images \
  --audios-dir out/slide_audio \
  --output video/podcast_video.mp4
```

Replace `历史教材` with the actual basename that `history-content-build` generated or the one you passed with `--basename`.

## Related Docs

- `KA_README.md`: focused `knowledge_agent` guide
- `KA_README_zh.md`: Chinese version of the focused `knowledge_agent` guide
- `README_zh.md`: Chinese translation of this merged README
