# 历史教材学习资料生成流水线

这个仓库用于把 MinerU 解析后的历史教材 PDF，进一步生成适合初中复习的学习资料，包括：

- MinerU 解析结果目录
- 带时间轴、因果链和 Mermaid 思维导图的 HTML 知识报告
- 结构化考点 JSON
- 双人播客讲解稿 TXT
- PPT 大纲 JSON 和最终 PPTX
- 完整播客 MP3
- 分页对应的 `slide_NNN.mp3`
- 最终图文配音 MP4

## 教材 PDF 来源

对应教材 PDF 可从 [TapXWorld/ChinaTextbook](https://github.com/TapXWorld/ChinaTextbook) 下载。感谢 [ChinaTextbook](https://github.com/TapXWorld/ChinaTextbook) 项目对开放教育资源的支持。

## 模块概览

| 模块 | 入口命令 | 作用 |
| --- | --- | --- |
| `mineru_pdf_parser` | `mineru-parse-pdfs` | 上传本地 PDF 到 MinerU，并下载解析结果。 |
| `knowledge_agent` | `mineru-extract-knowledge` | 基于单个 MinerU 输出目录生成 HTML 知识报告。 |
| `knowledge_agent` | `history-content-build` | 生成书本 profile、教材索引、考点 JSON、播客 TXT、PPT 大纲 JSON 和 PPTX。 |
| `qwen_tts_podcast` | `qwen-tts-podcast` | 把播客 TXT 脚本合成为一个 MP3，并支持基于 WAV 的断点续跑。 |
| `qwen_tts_podcast_seperation` | `qwen-tts-podcast-seperation` | 再把缓存的 WAV 片段按分隔块合成为 `slide_NNN.mp3`。 |
| `podcast_video` | `build-podcast-video` | 导出 PPTX 页图，和 `slide_NNN.mp3` 配对，最后生成 MP4。 |

## 环境要求

- Python 3.10+
- `python3 -m pip install -e .`
- 如果要生成 PPTX，还需要 `python3 -m pip install python-pptx`
- 如果要合成视频，需要系统里有 `ffmpeg` 和 `ffprobe`
- 如果要让 `build-podcast-video` 自动从 PPTX 导出页图，还需要 `LibreOffice`（`soffice` 或 `libreoffice`）以及 `pdftoppm`

注意：

- `podcast_video` 目前没有 `__main__.py`，源码模式下要用 `python3 -m podcast_video.cli`，不能直接 `python3 -m podcast_video`
- 如果传 `--skip-pptx`，`history-content-build` 即使没有安装 `python-pptx` 也可以继续生成 JSON 和播客稿

## 安装

```bash
python3 -m pip install -e .
python3 -m pip install python-pptx
```

`pyproject.toml` 里定义的脚本入口如下：

```text
mineru-parse-pdfs
mineru-extract-knowledge
history-content-build
qwen-tts-podcast
qwen-tts-podcast-seperation
build-podcast-video
```

如果你想直接从源码运行，可以统一使用 `PYTHONPATH=src`。

## 配置文件与优先级

仓库里自带了可跟踪的模板文件：

- `.mineru_token`
- `.knowledge_agent`
- `.tts_podcast`

下面写的是当前代码的真实读取顺序。

### MinerU token

`mineru-parse-pdfs` 按下面顺序读取 token：

1. `--token-file` 文件内容
2. `MINERU_API_TOKEN`

如果 token 文件存在，但里面只有注释或空的 `MINERU_API_TOKEN=`，就会回退到环境变量。

模板示例：

```text
MINERU_API_TOKEN=
```

### knowledge_agent 的 LLM 会话

`knowledge_agent` 只使用两个 OpenAI-compatible 会话：

- `basic`
- `advanced`

每个会话字段（`api-key`、`base-url`、`model`、`max-tokens`）的读取顺序是：

1. CLI 参数，例如 `--basic-model`
2. `.knowledge_agent`
3. 环境变量，例如 `BASIC_OPENAI_MODEL`
4. 内置默认值

推荐设置：

```bash
export BASIC_OPENAI_API_KEY="your-basic-key"
export ADVANCED_OPENAI_API_KEY="your-advanced-key"
```

当前仓库模板：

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

阶段路由说明：

- `mineru-extract-knowledge` 使用 `extraction`、`event-expansion`、`importance-calibration`、`causality`、`mindmap`
- `history-content-build` 使用 `profile`、`knowledge`、`section-plan`、`podcast`、`ppt`

如果完全不配置 `history-content-build` 这五个阶段，代码内置回退为：

```text
profile=basic
knowledge=advanced
section-plan=advanced
podcast=advanced
ppt=advanced
```

不过仓库里附带的 `.knowledge_agent` 模板已经把这五个阶段都写成了 `basic`。

### TTS 配置

`qwen-tts-podcast` 的读取顺序是：

1. CLI 覆盖，例如 `--model`
2. `.tts_podcast`
3. 只有 API key 会额外回退到 `DASHSCOPE_API_KEY`
4. 内置默认值

当前模板：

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

根据当前实现，CosyVoice 还有这些限制：

- 使用 `cosyvoice-*` 模型时必须显式写 `engine=cosyvoice`
- CosyVoice 的 `sample-rate` 只能是 `8000`、`16000`、`22050`、`24000`、`44100`、`48000`
- `cosyvoice-v3.5-*` 不接受 `longanyang` 这类系统音色，必须传自定义 voice ID

## 端到端流程

```mermaid
flowchart TD
    A[本地教材 PDF] --> B[mineru-parse-pdfs]
    B --> C[MinerU 输出目录]
    C --> D[mineru-extract-knowledge]
    C --> E[history-content-build]
    D --> F[knowledge_report.html]
    E --> G[book_profile/index/knowledge JSON]
    E --> H[podcast TXT]
    E --> I[PPT 大纲 JSON]
    E --> J[PPTX]
    H --> K[qwen-tts-podcast]
    K --> L[完整 MP3]
    K --> M[.tts_tmp WAV 缓存]
    H --> N[qwen-tts-podcast-seperation]
    M --> N
    N --> O[slide_NNN.mp3]
    J --> P[build-podcast-video]
    O --> P
    P --> Q[podcast_video.mp4]
```

## 第一步：用 MinerU 解析 PDF

安装一次：

```bash
python3 -m pip install -e .
```

安装后运行：

```bash
mineru-parse-pdfs --input-dir pdf --output-dir out
```

源码模式：

```bash
PYTHONPATH=src python3 -m mineru_pdf_parser --input-dir pdf --output-dir out
```

只解析指定文件：

```bash
mineru-parse-pdfs --input-dir pdf --pdf-file document_1.pdf --output-dir out
mineru-parse-pdfs --input-dir pdf --pdf-file document_1.pdf --pdf-file nested/document_2.pdf --output-dir out
```

请求额外格式：

```bash
mineru-parse-pdfs --input-dir pdf --output-dir out --export-format html
mineru-parse-pdfs --input-dir pdf --output-dir out --export-format docx --export-format latex
```

常用参数：

- `--model-version {pipeline,vlm}`
- `--language ch`
- `--batch-size 50`
- `--poll-interval 5`
- `--timeout 1800`
- `--enable-formula` / `--no-enable-formula`
- `--enable-table` / `--no-enable-table`
- `--is-ocr` / `--no-is-ocr`

输出行为：

- 每个源 PDF 对应一个 `out/<pdf-stem>/`
- 目录名来自本地 PDF 文件名，不使用 MinerU 返回的文件名
- 如果 `out/<pdf-stem>/` 已存在，会直接报错，不会自动追加后缀
- 目录中会保存 `mineru_result.zip`，以及解压出来的 `content_list_v2.json`、`full.md`、`images/` 等文件

## 第二步：生成 HTML 知识报告

命令：

```bash
mineru-extract-knowledge \
  --input-dir out/document_2 \
  --output-file out/document_2/knowledge_report.html
```

源码模式：

```bash
PYTHONPATH=src python3 -m knowledge_agent \
  --input-dir out/document_2 \
  --output-file out/document_2/knowledge_report.html
```

无 LLM dry-run：

```bash
PYTHONPATH=src python3 -m knowledge_agent \
  --input-dir out/document_2 \
  --output-file out/document_2/knowledge_report.html \
  --dry-run
```

报告内容：

- 教材大纲和页码范围
- 按重要性分组的事件时间轴
- 事件描述和重要性说明
- 严格因果链
- Mermaid 思维导图源码和预览
- 内嵌 JSON 结果，便于后续检查

关键实现细节：

- 优先读取 `content_list_v2.json`，没有时回退到旧版 `*_content_list.json`
- 如果存在 `full.md` 会一起加载，但事件抽取主要基于结构化教材块和完整课文文本分段
- 因果关系只接受 `certain` 且 relation/evidence 合法的结果
- LLM 返回非法 JSON 时，会自动附带修复提示重试

常用参数：

- `--config-file .knowledge_agent`
- `--extraction-level {basic,advanced}`
- `--event-expansion-level {basic,advanced}`
- `--importance-calibration-level {basic,advanced}`
- `--causality-level {basic,advanced}`
- `--mindmap-level {basic,advanced}`
- `--max-events-per-chunk 24`
- `--max-chars-per-chunk 120000`
- `--thinking-mode {auto,on,off}`
- `--reasoning-effort <value>`

### 知识报告实现流程

```mermaid
flowchart TD
    A[MinerU 内容块] --> B[构建教材 outline]
    B --> C[从完整课文文本抽取事件]
    C --> D[用 LLM 扩展事件]
    D --> E[全书级重要性校准]
    E --> F[生成严格因果链]
    F --> G[优化 Mermaid 思维导图]
    G --> H[渲染 knowledge_report.html]
```

## 第三步：生成结构化考点、播客稿和 PPTX

命令：

```bash
history-content-build --input-dir out/document_2
```

源码模式：

```bash
PYTHONPATH=src python3 -m knowledge_agent.history_content_cli \
  --input-dir out/document_2
```

可选覆盖：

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

可复用开关：

- `--skip-json`：如果已有 `<basename>_重大事件考点.json`，则直接复用
- `--skip-podcast`：跳过播客稿生成；如果旧播客稿已存在，仍会拿来约束 PPT 章节
- `--skip-pptx`：停在 JSON / 播客稿阶段
- `--dry-run`：不调用 LLM，只输出规则骨架

生成文件：

```text
<basename>_book_profile.json
<basename>_教材结构索引.json
<basename>_重大事件考点.json
<basename>_content_plan.json
<basename>_考点强化播客讲解稿.txt
<basename>_PPT大纲.json
<basename>_考点强化PPT.pptx
```

### 真实实现流程

1. 先按默认 profile 解析一遍教材索引
2. 根据教材结构推断 `BookProfile`
3. 把默认值、推断结果、profile 文件、CLI 覆盖合并
4. 用最终 profile 再解析一遍教材
5. 生成课级别考点 JSON
6. 生成共享的 `content_plan.json`
7. 生成并校验双人播客讲解稿
8. 从播客稿中提取真实章节标题
9. 按这些章节标题约束 PPT 大纲
10. 用 `python-pptx` 渲染 PPTX

### BookProfile

`BookProfile` 是整个解析和生成链路的中间配置，包含：

- 教材标题、短标题、年级、册次、受众、时长、考试目标、文件名前缀
- `image_dir`
- 目录页标题和目录结束标记
- 边栏栏目名，例如 `相关史事`、`问题思考`
- 单元和课的正则模式
- 基于 bbox 的边栏恢复参数

合并优先级：

```text
CLI 覆盖 > profile 文件 > 模型推断 > 默认 profile
```

### Content Plan

`content_plan.json` 是播客和 PPT 共用的章节规划。

每个 section 包含：

- `title`
- `source_units`
- `source_lessons`
- `why_grouped`
- `importance_focus`
- `suggested_slide_count`

这里的 `title` 会直接复用到：

- 播客章节标题 `【第一部分：...】`
- PPT 每页 slide 的 `section`

### 播客稿格式要求

生成后的播客稿会被代码校验，当前要求包括：

- 第一行明确说明这是“播客讲解稿”
- 第二行说明适合谁听以及大致时长
- 必须使用完整的 `═══════════════════════════════════════════════════════` 分隔线
- 必须包含 `【开场】`、至少一个 `【第一部分：...】`、`【结束语】`、`【播客结束】`
- 只允许 `主持人：` 和 `嘉宾：`
- 分节编号必须使用中文数字，不能使用阿拉伯数字

### PPTX 渲染行为

当前 PPT 渲染器会：

- 固定输出 16:9
- 每页使用 `title + bullets + exam_angle + 可选图片` 的紧凑布局
- 每页最多使用 slide spec 中的第一张图片
- 图片缺失或解码失败时，自动使用占位框

## 第四步：合成完整播客 MP3

命令：

```bash
qwen-tts-podcast \
  --input-file out/document_2/中国历史八年级上册_考点强化播客讲解稿.txt \
  --output-dir out/qwen_tts_podcast
```

源码模式：

```bash
PYTHONPATH=src python3 -m qwen_tts_podcast \
  --input-file out/document_2/中国历史八年级上册_考点强化播客讲解稿.txt \
  --output-dir out/qwen_tts_podcast
```

无网络 dry-run：

```bash
PYTHONPATH=src python3 -m qwen_tts_podcast \
  --input-file out/document_2/中国历史八年级上册_考点强化播客讲解稿.txt \
  --dry-run
```

真实行为：

- 解析 `【...】` 标题和 `主持人：` / `嘉宾：` 对话行
- 把章节标题也变成可朗读片段，但 `【播客结束】` 会跳过
- 从第二个章节开始，在章节标题前插入可配置静音
- 每个片段先合成为 WAV
- 把状态写入 `.<script-stem>_tts_tmp/state.json`
- 如果片段 fingerprint 没变，会复用旧 WAV
- 最后再把所有 WAV 拼接并编码成 MP3

重要说明：

- 默认会保留临时 WAV 和 `state.json`
- `--clean-temp-on-success` 才会在成功后删除缓存

常用参数：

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

## 第五步：把缓存的 WAV 拆成分页 MP3

命令：

```bash
qwen-tts-podcast-seperation \
  --script out/document_2/中国历史八年级上册_考点强化播客讲解稿.txt \
  --tts-tmp out/qwen_tts_podcast/.中国历史八年级上册_考点强化播客讲解稿_tts_tmp \
  --output-dir out/slide_audio
```

源码模式：

```bash
PYTHONPATH=src python3 -m qwen_tts_podcast_seperation \
  --script out/document_2/中国历史八年级上册_考点强化播客讲解稿.txt \
  --tts-tmp out/qwen_tts_podcast/.中国历史八年级上册_考点强化播客讲解稿_tts_tmp \
  --output-dir out/slide_audio
```

查看映射关系：

```bash
qwen-tts-podcast-seperation \
  --script ...txt \
  --tts-tmp ..._tts_tmp \
  --output-dir out/slide_audio \
  --dry-run
```

它实际依赖：

- 原始播客 TXT
- 由 `═` 分隔线切出来的脚本块
- `state.json` 里的片段元数据

输出文件：

```text
slide_001.mp3
slide_002.mp3
slide_003.mp3
...
```

关键行为：

- slide 编号来自“有可用语音片段的脚本块”
- 没有匹配 WAV 的块会被跳过
- `--skip-incomplete` 会忽略缺失或损坏的 WAV，而不是整次失败

## 第六步：生成最终 MP4

带导出流程的命令：

```bash
build-podcast-video \
  --pptx out/document_2/中国历史八年级上册_考点强化PPT.pptx \
  --images-dir out/slide_images \
  --audios-dir out/slide_audio \
  --output video/podcast_video.mp4
```

源码模式：

```bash
PYTHONPATH=src python3 -m podcast_video.cli \
  --pptx out/document_2/中国历史八年级上册_考点强化PPT.pptx \
  --images-dir out/slide_images \
  --audios-dir out/slide_audio \
  --output video/podcast_video.mp4
```

复用已有页图：

```bash
build-podcast-video \
  --skip-export \
  --images-dir out/slide_images \
  --audios-dir out/slide_audio \
  --output video/podcast_video.mp4
```

真实流程：

1. 如果没传 `--skip-export`，先用 LibreOffice 把 PPTX 转成 PDF
2. 再用 `pdftoppm` 把每页 PDF 转成 PNG
3. 重命名为 `slide_001.png`、`slide_002.png` 等
4. 统一归一化到 1920x1080
5. 和 `slide_NNN.mp3` 一一配对
6. 从第二页开始，在音频前插入可配置延迟
7. 每页先编码成一个 MP4 片段
8. 最后串接成一个 H.264 + AAC MP4

常用参数：

- `--skip-export`
- `--audio-delay 0.5`
- `--soffice-timeout 600`
- `--pdf-dpi 200`

一个很实用的实现细节：

- 如果 PDF 导出多出一页空白尾页，代码会自动删除“编号大于最后一个音频文件”的 `slide_*.png`

## 常见命令顺序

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

请把上面的 `历史教材` 替换成 `history-content-build` 实际生成出来的 basename，或者你自己通过 `--basename` 指定的值。

## 相关文档

- `KA_README_zh.md`：`knowledge_agent` 中文专项说明
- `KA_README.md`：`knowledge_agent` 英文专项说明
- `README.md`：本中文文档对应的英文主说明
