# knowledge_agent 使用说明

`knowledge_agent` 是本仓库里负责“把 MinerU 教材解析结果整理成可复习内容”的核心模块。它目前有两条主工作流：

- `mineru-extract-knowledge`：生成 HTML 知识报告
- `history-content-build`：生成结构化考点 JSON、播客讲解稿 TXT、PPT 大纲 JSON 和 PPTX

如果你想看完整链路，包括 MinerU 解析、TTS、分段音频和 MP4 合成，请看主文档 `README.md` / `README_zh.md`。

## 输入要求

输入应是一个 MinerU 输出目录，例如：

```text
out/义务教育教科书·中国历史八年级上册/
```

当前代码会按下面的顺序读取内容：

1. 优先读取 `content_list_v2.json`
2. 如果没有，再回退到 `*_content_list.json`
3. 如果存在，会额外读取 `full.md`
4. 图片默认从 `images/` 目录取

只要目录里没有可识别的 MinerU content list，命令就会报错退出。

## LLM 配置

`knowledge_agent` 只使用两级 OpenAI-compatible 会话：

- `basic`
- `advanced`

配置文件默认是仓库根目录下的 `.knowledge_agent`。

每个会话字段的真实优先级是：

```text
CLI 参数 > .knowledge_agent > 环境变量 > 内置默认值
```

常用环境变量：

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

说明：

- `mineru-extract-knowledge` 使用 `extraction-level`、`event-expansion-level`、`importance-calibration-level`、`causality-level`、`mindmap-level`
- `history-content-build` 使用 `profile-level`、`knowledge-level`、`section-plan-level`、`podcast-level`、`ppt-level`
- 如果 `history-content-build` 完全不配这些 level，代码内置回退是 `profile=basic`，其余四个阶段默认 `advanced`
- 但当前仓库附带的 `.knowledge_agent` 模板把 `history-content-build` 五个阶段都写成了 `basic`

## 工作流一：HTML 知识报告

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

无 LLM 冒烟运行：

```bash
PYTHONPATH=src python3 -m knowledge_agent \
  --input-dir out/document_2 \
  --output-file out/document_2/knowledge_report.html \
  --dry-run
```

### 实际产出

当前 HTML 报告包含：

- 教材大纲
- 按重要性分组的事件时间轴
- 事件的基础描述和扩展解释
- 严格筛选后的因果关系说明
- 可编辑 Mermaid 思维导图源码与预览
- 内嵌的结构化 `report-data` JSON

### 实际实现流程

```mermaid
flowchart TD
    A[MinerU blocks] --> B[构建教材 outline]
    B --> C[从完整课文文本块抽取事件]
    C --> D[批量补全事件描述]
    D --> E[全书范围校准重要性]
    E --> F[生成严格因果链]
    F --> G[优化 Mermaid 思维导图]
    G --> H[渲染 HTML]
```

### 关键实现细节

- 事件抽取不是靠固定时间正则或关键词硬编码完成的，LLM 模式下会直接读取课级文本块
- 事件扩展、重要性校准、因果关系和思维导图各自可以路由到不同 level
- 因果关系只接受高置信度、强因果、合法 relation type / evidence type 的结果
- LLM 返回非法 JSON 时，会自动带修复提示再试，最多重试 `max-json-retries`
- `--dry-run` 时不会调用 LLM，而是输出规则生成的骨架结果

### 常用参数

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

## 工作流二：结构化考点、播客和 PPT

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

### 生成文件

```text
<basename>_book_profile.json
<basename>_教材结构索引.json
<basename>_重大事件考点.json
<basename>_content_plan.json
<basename>_考点强化播客讲解稿.txt
<basename>_PPT大纲.json
<basename>_考点强化PPT.pptx
```

### 实际实现流程

```mermaid
flowchart TD
    A[MinerU 输出目录] --> B[按默认 profile 初次解析教材]
    B --> C[推断 BookProfile]
    C --> D[与默认值/文件/CLI 覆盖合并]
    D --> E[按最终 profile 再次解析教材]
    E --> F[生成 重大事件考点.json]
    F --> G[生成 content_plan.json]
    G --> H[生成并校验 播客讲解稿.txt]
    H --> I[提取真实播客章节]
    I --> J[生成 PPT大纲.json]
    J --> K[用 python-pptx 渲染 PPTX]
```

### BookProfile

`BookProfile` 是这个 pipeline 的核心中间配置，控制：

- 教材标题、短标题、受众、时长、考试目标、文件名前缀
- 目录页标题与目录结束标记
- 边栏栏目名，例如 `相关史事`、`问题思考`
- 单元/课标题的正则模式
- 基于 bbox 的边栏恢复规则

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

其中 `title` 会被直接复用到：

- 播客章节标题 `【第一部分：...】`
- PPT 中每页 slide 的 `section`

### 播客稿校验规则

当前代码会严格校验播客 TXT，要求包括：

- 第一行要明确这是“播客讲解稿”
- 第二行要写适合谁听以及大致时长
- 必须使用完整的 `═══════════════════════════════════════════════════════` 分隔线
- 必须包含 `【开场】`、至少一个 `【第一部分：...】`、`【结束语】`、`【播客结束】`
- 只允许 `主持人：` 和 `嘉宾：`
- 分节编号必须使用中文数字，不能写成 `【第1部分：...】`

如果第一次生成格式不对，代码会要求模型再修一次；第二次仍不合法就直接报错。

### PPTX 渲染行为

当前 `pptx_writer.py` 的真实行为是：

- 固定输出 16:9 画幅
- 每页用 `title + bullets + exam_angle + 可选图片` 的紧凑布局
- 每页最多使用该 slide 里的第一张图片
- 图片不存在或无法解码时，会放一个占位框而不是中断整次生成
- 生成 PPTX 依赖 `python-pptx`，未安装时会报错提示

### 常用参数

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

## 使用建议

推荐按下面顺序使用：

1. 先用 `mineru-parse-pdfs` 得到一个干净的 MinerU 输出目录
2. 先跑一次 `mineru-extract-knowledge` 看事件抽取和因果链质量
3. 再跑 `history-content-build` 产出 JSON、播客稿和 PPTX
4. 如果只想复用已有考点 JSON，可以用 `--skip-json`
5. 如果暂时不想生成 PPTX，可以用 `--skip-pptx`

## 相关文档

- `README.md`：完整英文总说明
- `README_zh.md`：完整中文总说明
- `KA_README.md`：本专项文档的英文版
