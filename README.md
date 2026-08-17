# PPT_skill_langgraph

> 把一份 PDF（论文 / 报告 / 白皮书）自动变成可直接演示、可继续编辑的 `.pptx`。
> 底层由 LangGraph 状态机驱动，通过 MCP 协议暴露给 Claude Code 调用。

## 请参照以下文件使用该PPT Skill：MCP技能跨大模型接入完整指南.md、prompt_example.md、 

---

## 目录

1. [项目能做什么](#1-项目能做什么)
2. [核心设计思想](#2-核心设计思想)
3. [安装与配置](#3-安装与配置)
4. [快速开始（独立运行，不接 Claude）](#4-快速开始独立运行不接-claude)
5. [接入 Claude Code（MCP 配置全流程）](#5-接入-claude-codemcp-配置全流程)
6. [标准提示词示例与使用流程](#6-标准提示词示例与使用流程)
7. [目录结构与各文件职责](#7-目录结构与各文件职责)
8. [技术栈全景](#8-技术栈全景)
9. [Agent 深度解析：数量、编排、范式与记忆](#9-agent-深度解析数量编排范式与记忆)
10. [输出产物说明](#10-输出产物说明)
11. [已知限制](#11-已知限制)
12. [扩展方向](#12-扩展方向)
13. [常见问题排查](#13-常见问题排查)

---

## 1. 项目能做什么

你给它一个 PDF 路径和一句风格描述，它会：解析 PDF（正文、图片、表格、公式）→ 建立可检索的向量索引 → 让大模型规划演示大纲 → 让大模型为**每一页**推理出具体版式 → 用 `python-pptx` 输出真正的 PowerPoint 文件。

### 一览表

| 项目 | 取值 |
|------|------|
| 输入 | 本地 PDF 文件路径 |
| 输出 | `.pptx`，16:9，13.333 × 7.5 英寸 |
| 编排框架 | LangGraph `StateGraph`，5 个已接线节点 + 1 个错误汇点 |
| 大模型 | 阿里通义千问 `qwen-plus`（走 DashScope 的 OpenAI 兼容端点） |
| 向量化 | `shibing624/text2vec-base-chinese`，768 维，本地推理 |
| 向量检索 | FAISS `IndexFlatIP` + L2 归一化（内积等价余弦相似度） |
| 图标 | Iconify HTTP API |
| 对外接口 | `fastmcp` stdio 服务器 → Claude Code 可直接调用 |
| Python | 3.13+ |

### 本仓库包含两条彼此独立的路径

**这是开始使用前最需要先弄清楚的一件事**，因为两条路径能力不同、调用方式也不同。

**路径 A — 自动化流水线（`scripts/graph.py`）。**
通用型：对任意 PDF 都能跑，全程由大模型驱动。MCP 工具调用的就是它，这是本项目的产品主体。

**路径 B — 参考级构建器（`scripts/ppt_build/`）。**
一份手写的、完全确定性的 18 页学术汇报 PPT，专门针对某一篇论文（`docs/A.pdf`，视觉自定位方向）。它的文字内容**硬编码在 Python 里**，完全不调用大模型。它的存在意义是**质量标杆** —— 具体展示路径 A 想要达到的版式水准，同时提供一套可复用的组件库（主题色板、卡片、指标块、重叠检查器、matplotlib 配图生成器、图标栅格化器）。

请把路径 B 当作一个"范例 + 组件库"，而不是通用转换器。把它指向另一个 PDF 是不会生效的，因为它根本不读 PDF。

---

## 2. 核心设计思想

### 2.1 流水线即状态机

路径 A 是一个 LangGraph `StateGraph`。所有节点签名一致 —— `PPTState -> PPTState` —— 每一级读取累积状态、加上自己的产出、把整体往后传。每两个节点之间都有一条条件边检查 `state["error"]`：只要任何一级记录了失败，控制流直接跳到透传型的 `error` 节点然后到 `END`。

```text
            ┌──────────────┐
            │  parse_pdf   │  PDF → 文本块 + 结构化元素
            └──────┬───────┘
                   │ 有错? ────────────────┐
            ┌──────▼────────────┐         │
            │ build_vectorstore │  向量化 + FAISS 索引
            └──────┬────────────┘         │
                   │ 有错? ────────────────┤
            ┌──────▼───────────┐          │
            │ generate_outline │  检索 top-5 → 千问 → 大纲 JSON
            └──────┬───────────┘          │
                   │ 有错? ────────────────┤
            ┌──────▼───────────┐          │
            │  download_icons  │  Iconify 拉取 SVG（关键词 → 文件）
            └──────┬───────────┘          │
                   │ 有错? ────────────────┤
            ┌──────▼───────────┐    ┌─────▼─────┐
            │  generate_pptx   │    │   error   │
            │ （逐页版式推理    │    └─────┬─────┘
            │   + 实际绘制）    │          │
            └──────┬───────────┘          │
                   └──────► END ◄─────────┘
```

实际后果是：**失败不会抛异常，而是向下传播**。缺 API Key 或者 PDF 打不开，`run_ppt_generation` 返回的是字符串 `"错误: <原因>"`，不是 traceback。通过 MCP 调用时，Claude 展示给你的就是这个错误字符串。

### 2.2 共享状态对象

定义在 [scripts/utils.py](scripts/utils.py) 里，是一个 `TypedDict`：

| 字段 | 写入方 | 含义 |
| --- | --- | --- |
| `pdf_path` | 调用方 | 源 PDF 绝对路径 |
| `output_name` | 调用方 | 输出文件名主干，不含扩展名 |
| `language` | 调用方 | 语言提示；实际固定为 `"zh"` |
| `style` | 调用方 | 自由文本风格提示，原样转发给大模型 |
| `chunks` | `parse_pdf` | 500 字滑窗切块，重叠 50 字 |
| `vectorstore` | `build_vectorstore` | dict：FAISS `index`、`doc_ids`、`documents`、`metadatas`、`model` |
| `outline` | `generate_outline` | 演示计划：`{title, slides:[{title, bullets}]}` |
| `downloaded_icons` | `download_icons` | `{关键词: 本地 SVG 路径}` |
| `final_pptx_path` | `generate_pptx` | 保存后的文件路径 |
| `error` | 任意节点 | 非空即触发短路 |

`parse_pdf` 还会额外写入 `elements` 和 `vector_docs`，这两个字段没有在 `TypedDict` 里声明。运行时无害（`TypedDict` 不做强制校验），但如果你要扩展状态需要知道这一点。

### 2.3 阶段一 —— 超越纯文本的 PDF 解析

[scripts/parse_pdf.py](scripts/parse_pdf.py) 用 PyMuPDF 提取四类内容，统一归一化成同一种元素记录：

- **文本** —— 先取全文，再滑窗切块。
- **图片** —— 按 XREF 提取，保留 base64，用 `get_image_bbox` 定位。
- **表格** —— `page.find_tables()`，序列化成 Markdown 管道表格，便于大模型当文本读。
- **公式** —— 启发式识别：字体名含 `math`/`symbol`/`mt`/`cm`，或文本命中 Unicode 数学符号正则（`∑ ∫ ∂ √ ∞ π θ λ …`）。包装成伪 LaTeX `$$ … $$`。

有两个设计让它不只是"提取转储"。第一，**每个非文本元素都带着自己的上下文**：`get_surrounding_text` 把元素 bbox 向四周扩张 50 点，收集范围内的词，于是一张图到达大模型时，图注和邻近正文是跟着一起来的。第二，**元素之间建立了交叉引用**：同一页上任意两个元素，若左上角在两个轴向上距离都小于 200 点，就互相记入 `related_ids`，形成一张粗粒度的"图—图注—表格"邻接图。

### 2.4 阶段二 —— 检索索引

[scripts/build_vectorstore.py](scripts/build_vectorstore.py) 用 `shibing624/text2vec-base-chinese` 做嵌入（768 维，本地跑，不发 API），用 `faiss.IndexFlatIP` 建索引。由于嵌入时传了 `normalize_embeddings=True`，内积就等于余弦相似度 —— 在这个文档规模下扁平精确索引是正确选择，完全不涉及近似。

这个节点优先使用阶段一产出的结构化 `vector_docs`，**若不存在则回退到纯 `chunks`**，因此结构化抽取一无所获时流水线仍可运行。若两者都空，它会置错误而不是生成一份空 PPT。

> 嵌入模型是在模块导入时实例化的，不在函数内部。首次运行会从 Hugging Face 下载约 400 MB；后续从缓存加载，热盘约 13 秒。这个导入开销在 MCP 服务器启动时支付，这也是服务器需要几秒才就绪的原因。

### 2.5 阶段三 —— 大纲规划

[scripts/generate_outline.py](scripts/generate_outline.py) 把固定查询 `"主要内容 关键观点"` 向量化，检索最近的 5 个块，作为 `{context}` 填入 `OUTLINE_SYSTEM_PROMPT`。用户的 `style` 字符串作为 user message 传入。调用带 `response_format={"type": "json_object"}`，强制千问返回可解析的 JSON：

```json
{
  "title": "演示文稿总标题",
  "slides": [
    { "title": "页面标题", "bullets": ["要点1", "要点2"] }
  ]
}
```

OpenAI 客户端是通过 `get_client()` **延迟初始化**的。这是刻意设计：如果在导入时构建客户端，缺少 `DASHSCOPE_API_KEY` 会让模块一导入就崩，MCP 服务器根本起不来，而不是在调用时返回一条可读的错误。

### 2.6 阶段四 —— 图标

[scripts/download_icons.py](scripts/download_icons.py) 收集大纲里的 `icon_keyword`，请求 `https://api.iconify.design/mdi/{keyword}.svg`。遇到 404 会静默替换成 `mdi/file-document-outline.svg`，于是一个坏关键词只是降级为通用文档图标，不会让整次运行失败。文件落在 `<OUTPUT_DIR>/icons/`。

> 参见[已知限制](#11-已知限制)：在当前接线下，这些图标被下载了但从未被 `generate_pptx` 放到页面上。真正把图标画到页面上的能力在路径 B。

### 2.7 阶段五 —— 把版式当成推理任务

这是整个项目的核心。[scripts/generate_pptx.py](scripts/generate_pptx.py) **不套模板**。对每一个内容页，它调用 `get_layout_instruction(title, bullets, style)`，让千问（`temperature=0.3`，因为几何应当稳定而非有创意）返回一份版式契约：

```json
{
  "layout_type": "left_image_right_text | two_columns | flow_diagram | cycle_diagram | ...",
  "title":   { "x": 0.6, "y": 0.4, "width": 12.1, "height": 0.9,
               "font_size": 36, "color": "#1A56DB" },
  "content": { "x": 0.6, "y": 1.6, "width": 6.0, "height": 5.0,
               "items": [ { "text": "...", "font_size": 22, "indent_level": 0 } ] },
  "diagram": {
    "type": "flowchart | cycle | hierarchy | comparison",
    "nodes": [ { "id": 1, "label": "起点", "x": 7.2, "y": 2.0,
                 "width": 1.5, "height": 0.6, "color": "#4CAF50" } ],
    "edges": [ { "from": 1, "to": 2, "label": "然后" } ]
  }
}
```

坐标单位是**从左上角起算的英寸**，画布 13.333 × 7.5。Python 随后逐字渲染这份规格：`_draw_title`、`_draw_content`（段落缩进直接以 EMU 写入 `marL` XML 属性）、以及 `draw_diagram` —— 后者放置圆角矩形并用真正的 PowerPoint 直连接线把它们连起来，所以图示在 PowerPoint 里仍然可编辑，而不是被压平成图片。

如果模型返回的 JSON 非法或调用失败，函数会打印问题并返回一份**居中兜底版式**（用同一批要点构建）。因此一页出错只损失那一页的设计，不会毁掉整份 PPT。

有两种页型完全绕过版式推理、走固定模板：`type: "cover"`（深蓝底、48pt 居中标题、可选副标题）和 `type: "toc"`（28pt 编号列表）。

### 2.8 不重叠不变式（路径 B）

参考构建器贡献了一个值得借鉴的想法。每个可见块都注册进一个 `Tracker`（见 [scripts/ppt_build/layout.py](scripts/ppt_build/layout.py)），它保存包围盒并对所有配对做相交检测，容差 0.02 英寸。标题带和页脚按 tag 排除在外，内容块不排除。[scripts/ppt_build/build.py](scripts/ppt_build/build.py) 对所有内容页跑这项检查，一旦发现重叠就**中止构建**：

```text
Overlap check passed for 12 content slides.
```

这把"这页看起来不对"变成了一条硬性的自动断言 —— 生成式版式系统恰恰需要这类护栏，因为大模型自由输出坐标时偶尔就会把两个框摞在一起。

路径 B 还提供一个**可视化预览器**（[scripts/ppt_build/preview.py](scripts/ppt_build/preview.py)），它重新读取已保存的 `.pptx`，遍历真实形状几何，用 matplotlib 把每页渲染成 PNG。文字度量是近似的，但框的位置忠实，因此不打开 PowerPoint 也能肉眼检查版式。

### 2.9 无需原生工具链的图标栅格化

[scripts/ppt_build/icons.py](scripts/ppt_build/icons.py) 拉取 Iconify SVG，用正则抽出 `viewBox` 和 `<path d="...">`，通过 `svgpath2mpl` 把路径数据转成 matplotlib patch，保存为透明、已重新着色的 PNG。这避免了对 cairo 或 Inkscape 的依赖，在 Windows 上很关键。结果按名称 + 颜色缓存在 `outputs/icons/`。

---

## 3. 安装与配置

### 3.1 前置条件

- Python 3.13（已在 `.python-version` 中固定）
- 一个 DashScope（通义千问）API Key —— [在此申请](https://dashscope.console.aliyun.com/)
- 首次运行需要联网（下载 `shibing624/text2vec-base-chinese` 嵌入模型约 400 MB，以及调用 Iconify API）

### 3.2 安装依赖

本项目用 [uv](https://github.com/astral-sh/uv) 管理（`uv.lock` 已入库），普通 `pip` 也可以。

```bash
# 用 uv（推荐，可复现）
uv sync

# 或者用 pip
pip install -r requirements.txt
```

`requirements.txt` 与 `pyproject.toml` 覆盖的是 LangGraph 流水线（路径 A）。路径 B（`scripts/ppt_build/`）额外导入了 `matplotlib` 和 `svgpath2mpl`，这两个**目前没有**列进任何依赖文件。若要运行或扩展参考构建器，请显式安装：

```bash
uv add matplotlib svgpath2mpl
# 或：pip install matplotlib svgpath2mpl
```

`chromadb` 在 `pyproject.toml` 里列着但代码中从未导入 —— 实际使用的向量库是 FAISS。留着或删掉都行。

### 3.3 配置 API Key

在项目根目录创建 `.env`：

```env
DASHSCOPE_API_KEY=sk-xxxxxxxxxxxxxxxxxxxxxxxx
```

> **⚠️ 上传 GitHub 前必看：** 当前 [.gitignore](.gitignore) 中的 `.env` 一行是被注释掉的，意味着 `.env` 会被 git 跟踪并推送到公开仓库，你的 API Key 会随之泄露。发布前请二选一：取消 `.gitignore` 里那一行的注释；或者执行 `git rm --cached .env` 把它从索引中移除。

---

## 4. 快速开始（独立运行，不接 Claude）

接入任何 Agent 之前，先做一次冒烟测试是值得的。

```bash
# 激活 uv 创建的环境后：
python main.py
```

[main.py](main.py) 是一个直接调用 `run_ppt_generation` 的小测试脚本。把文件开头的 `pdf_path` 改成你自己的 PDF（当前那个路径是开发时的本地绝对路径，在新克隆的仓库里并不存在）：

```python
from scripts.graph import run_ppt_generation

result = run_ppt_generation(
    pdf_path="docs/A.pdf",              # 换成你要转换的任意 PDF
    output_name="my_deck",
    style="专业学术汇报，蓝色色调，严谨风格，密度适中",
)
print(result)  # -> 生成的 .pptx 绝对路径，失败时是 "错误: ..."
```

注意输出路径是相对 **`OUTPUT_DIR = "../outputs"`** 解析的（见 [scripts/utils.py:9](scripts/utils.py#L9)），也就是进程启动时工作目录的**上一级**，不一定在本仓库的 `outputs/` 里。请从项目根目录运行 `python main.py`，并以打印出来的路径为准。

---

## 5. 接入 Claude Code（MCP 配置全流程）

[mcp_server.py](mcp_server.py) 把整条流水线包装成**一个 MCP 工具** `generate_ppt_from_pdf`，用 [FastMCP](https://github.com/jlowin/fastmcp) 以 stdio 传输提供服务。一旦 Claude Code 配置好启动这个服务器，你就可以直接用自然语言让 Claude 把 PDF 转成 PPTX，它会自己去调工具。

### 5.1 暴露出去的接口

```python
@mcp.tool()
def generate_ppt_from_pdf(pdf_path: str, output_name: str = "output", style: str = "专业蓝") -> str:
    """根据 PDF 文件生成专业 PPT，返回生成的文件路径。"""
```

| 参数 | 必填 | 默认值 | 说明 |
|---|---|---|---|
| `pdf_path` | 是 | — | Windows 上建议用绝对路径 |
| `output_name` | 否 | `"output"` | 不要带 `.pptx` 扩展名 |
| `style` | 否 | `"专业蓝"` | 自由文本风格提示，中英文均可 |

注意 `language` 存在于 `PPTState` 和 `skill.md` 的文档化输入里，但**没有**作为 MCP 参数暴露 —— 它在 `generate_ppt_from_pdf` 内部被硬编码成 `"zh"`。若需要英文 PPT，请改 [mcp_server.py](mcp_server.py) 把 `language` 透传出来，底层的 `run_ppt_generation` 本来就接受这个参数。

### 5.2 接线之前先验证服务器能跑

务必先确认服务器能独立导入并启动。静默的导入失败是"工具在 Claude 里不出现"的最常见原因。

```bash
# 在项目根目录
.venv/Scripts/python.exe -c "import mcp_server; print('OK:', mcp_server.mcp.name)"
# 期望输出：OK: PPT Generator
```

然后直接启动它：

```bash
.venv/Scripts/python.exe mcp_server.py
```

它会停在那里等待 stdin —— 对 stdio 型 MCP 服务器来说这是正确行为。按 `Ctrl+C` 退出。启动时有几秒延迟是正常的，因为 sentence-transformers 模型在导入时加载。

### 5.3 向 Claude Code 注册服务器

最稳妥的方式是用 CLI，它会替你写好配置：

```bash
claude mcp add ppt-generator \
  --scope project \
  -- D:/ppt_pro_upload/PPT_skill_langgraph/.venv/Scripts/python.exe \
     D:/ppt_pro_upload/PPT_skill_langgraph/mcp_server.py
```

- `--scope project` 会把配置写进仓库里的 `.mcp.json`，克隆仓库的协作者也就一并拿到这个服务器。想只给自己、且在所有项目里全局可用，改用 `--scope user`。
- `--` 之后全部是启动命令。请指向 **venv 里的解释器**，不要用裸 `python`，否则服务器拿不到正确的依赖。

等价地，你也可以手写项目根目录下的 `.mcp.json`：

```json
{
  "mcpServers": {
    "ppt-generator": {
      "command": "D:/ppt_pro_upload/PPT_skill_langgraph/.venv/Scripts/python.exe",
      "args": ["D:/ppt_pro_upload/PPT_skill_langgraph/mcp_server.py"],
      "cwd": "D:/ppt_pro_upload/PPT_skill_langgraph",
      "env": {
        "DASHSCOPE_API_KEY": "sk-xxxxxxxxxxxxxxxxxxxxxxxx"
      }
    }
  }
}
```

这里设置 `cwd` 很值得做，因为 `OUTPUT_DIR` 是相对路径，指定 `cwd` 能让输出位置可预测。`env` 块可选，因为 `python-dotenv` 已经会读 `.env`；如果确实要用，请记住 `.mcp.json` 是会被提交的文件，密钥更适合放在 `.env`。

macOS / Linux 上解释器路径是 `.venv/bin/python`。

### 5.4 确认 Claude 能看到这个工具

重启 Claude Code，然后：

```text
/mcp
```

你应该看到 `ppt-generator` 处于 connected 状态，暴露 1 个工具。如果显示 failed，用 `claude mcp list` 检查注册情况并看服务器的 stderr —— 绝大多数失败是解释器路径写错，或者你指向的那个 venv 里缺依赖。

想让 Claude 每次调用不再弹权限确认，把工具加入 `.claude/settings.local.json`：

```json
{
  "permissions": {
    "allow": ["mcp__ppt-generator__generate_ppt_from_pdf"]
  }
}
```

命名规则是 `mcp__<服务器名>__<工具名>`。

### 5.5 可选：注册成 Skill 而非裸工具

[skill.md](skill.md) 是按 skill 卡片写的，带触发关键词（`生成PPT`、`自动做PPT`、`PDF转PPT`、`ppt from pdf`）。如果你希望 Claude 以"技能"而非"裸 MCP 工具"的形式发现这项能力，把它移到 `.claude/skills/auto-ppt-generator/SKILL.md` 并加上 YAML frontmatter：

```yaml
---
name: auto-ppt-generator
description: 从 PDF 生成专业 PPTX。当用户要求把论文或报告转成幻灯片，
  或提到 生成PPT / PDF转PPT 时使用。
---
```

MCP 路线和 Skill 路线是互补的：MCP 提供可调用的工具，Skill 告诉 Claude **何时以及如何**去用它。

---

## 6. 标准提示词示例与使用流程

### 6.1 标准使用流程（五步）

1. **准备** —— 把源 PDF 放到可访问的路径下（建议放进 `docs/`），确认 `.env` 里的 Key 有效。
2. **连通** —— 在 Claude Code 里执行 `/mcp`，确认 `ppt-generator` 已连接。
3. **对齐理解**（推荐但可跳过）—— 先让 Claude 读 PDF 并总结要点，确认它对文档的理解正确，再花一次完整生成的成本。
4. **生成** —— 用自然语言下达指令，明确三个参数：PDF 路径、`output_name`、`style`。
5. **检视与迭代** —— 用 `scripts/ppt_build/preview.py` 渲染 PNG 逐页检查；不满意则换一个 `output_name` 重新生成，两版并排对比。

MCP 服务器连上之后，你不需要按名字调工具 —— 描述你想要什么，Claude 会把它映射到 `generate_ppt_from_pdf`。`style` 参数是原样转发给大模型的自由文本，你的大部分控制力都在这里。

### 6.2 最简形式

```text
把 docs/A.pdf 转成一份 PowerPoint。
```

Claude 会补上 `output_name="output"`、`style="专业蓝"`。

### 6.3 推荐形式 —— 三个参数全部显式给出

```text
用 ppt-generator MCP 工具把 D:/papers/underground_localization.pdf 生成 PPT。
output_name 设为 underground_localization_slides，style 设为
"基于对系统模型的理解生成完整的场景示意图，鼓励使用公开网站上的在线图标；
版式参照 references 文件夹中的既有范例，要求紧凑、文字内容与版式模块匹配，
任何元素都不得相互重叠（输出前必须逐页检查）；文字内容应包含标题、副标题、
短语与句子，按内容重要性和版式空间合理详述或省略；
全篇逻辑必须包含研究背景、系统模型与问题建模、详细研究方法与所设计算法、
仿真设置与仿真结果"。
```

显式点名工具、并把 style 字符串用引号括起来，是最可靠的写法：它消除了"哪个参数对应哪个值"的歧义。

### 6.4 英文提示词 + 英文风格串

```text
Generate slides from D:/reports/q3_market_review.pdf using the ppt-generator tool.
Set output_name to q3_market_review and style to
"corporate consulting deck, navy and teal, data-dense, comparison tables preferred".
```

`style` 字符串会逐字到达大模型，所以英文风格提示是有效的。但大纲提示词和嵌入模型都是针对中文调优的，因此中文源文档 + 中文风格串目前效果最稳定。

### 6.5 真正能改变输出的风格提示词

风格串同时影响大纲规划和逐页版式推理。用能映射到版式契约字段的词汇效果最好：

| 意图 | 建议的 style 字符串 |
|---|---|
| 学术答辩 | `专业学术汇报，蓝色色调，严谨风格，密度适中` |
| 高管汇报 | `高管汇报风格，信息精简，每页不超过 3 个要点，大字号` |
| 技术深潜 | `技术评审风格，密度较高，多用流程图和层次结构图` |
| 教学讲义 | `教学讲义风格，循序渐进，多用循环图与对比图，配色明亮` |
| 极简干净 | `极简风格，大量留白，单栏居中，弱化装饰` |

有效杠杆之所以有效，是因为它们对应 JSON 契约里的真实字段：要求流程图或循环图会推动模型输出 `diagram` 块；指定要点数量控制 `content.items` 长度；点名颜色影响 `color` 十六进制值。

### 6.6 多步对话式工作流

因为 Claude 同时具备文件系统访问能力和这个 MCP 工具，你可以在一次对话里串起多步：

```text
1. 读 docs/A.pdf，用 5 条要点总结它的贡献，让我先确认框架是否正确。
2. 然后用 ppt-generator 工具生成 PPT，output_name 用 "visual_localization_v1"，
   style 用 "IEEE 会议汇报风格，深蓝配色，图表优先"。
3. 告诉我确切的输出路径和总页数。
```

这是实际工作中值得采用的模式：在花掉一次完整生成之前，先验证模型对源文档的理解。

### 6.7 迭代改进

```text
那份 PPT 的内容页太密了。换成 "visual_localization_v2" 重新生成，style 用
"每页最多 3 个要点，字号在 18 - 36 号之间调整，多留白，关键数据用图表呈现"。
```

每次调用都是独立的一次全新运行 —— 不存在对已有 `.pptx` 的增量编辑。迭代方式是换一个 `output_name` 重新生成，把各版本并排留着对比。

### 6.8 可视化检视结果

```text
用 scripts/ppt_build/preview.py 把 outputs/visual_localization_v2.pptx 渲染成 PNG，
然后给我看第 4 到第 8 页，并告诉我有没有文本框相互碰撞。
```

这是拿路径 B 的预览器去看路径 A 的产物，完全可行 —— 预览器只从保存的文件里读形状几何。

---

## 7. 目录结构与各文件职责

```text
PPT_skill_langgraph/
├── mcp_server.py              # MCP 入口 —— 暴露 generate_ppt_from_pdf 单一工具
├── main.py                    # 独立冒烟测试脚本
├── skill.md                   # Skill 卡片（名称、触发词、参数、流程）
├── Usage_illustration.md      # 英文版详细使用说明（本 README 的英文对照）
├── pyproject.toml             # 依赖声明（uv 管理）
├── requirements.txt           # pip 备选
├── .env                       # DASHSCOPE_API_KEY  ← 务必排除出 git
│
├── scripts/                   # ── 路径 A：自动化流水线 ──
│   ├── graph.py               # LangGraph 接线 + run_ppt_generation() 运行入口
│   ├── utils.py               # PPTState 定义、配置常量、OUTPUT_DIR
│   ├── parse_pdf.py           # 文本/图片/表格/公式抽取 + 上下文关联
│   ├── build_vectorstore.py   # sentence-transformers 嵌入 + FAISS 索引
│   ├── generate_outline.py    # 检索 → 千问 → 大纲 JSON
│   ├── generate_layout.py     # 篇章级版式规划（⚠ 未接入图，见已知限制）
│   ├── download_icons.py      # Iconify SVG 拉取
│   ├── generate_pptx.py       # 逐页版式推理 + python-pptx 渲染
│   ├── references/
│   │   └── system_prompts.py  # OUTLINE_SYSTEM_PROMPT、LAYOUT_SYSTEM_PROMPT
│   │
│   └── ppt_build/             # ── 路径 B：参考 PPT + 组件库 ──
│       ├── build.py           # 组装 18 页，强制执行重叠检查
│       ├── theme.py           # 色板、字体、页边距、安全内容带
│       ├── layout.py          # 原语（add_rect/add_text/add_pic）+ Tracker 重叠检查器
│       ├── components.py      # title_band、card、bullets、metric_chip、footer
│       ├── slides_special.py  # 封面 / 目录 / 章节分隔 / 结束页
│       ├── slides_content.py  # 12 页内容页，文字硬编码
│       ├── fig_scene.py       # 场景示意图（matplotlib）
│       ├── fig_method.py      # 总体框架图 + 语义拓扑图
│       ├── fig_results.py     # 精度柱状图、CDF、误差棒、耗时饼图
│       ├── icons.py           # Iconify SVG → 透明 PNG（纯 Python 栅格化）
│       └── preview.py         # .pptx → 逐页 PNG 预览
│
├── docs/A.pdf                 # 示例输入（路径 B 针对的那篇论文）
├── references/                # 人工制作的参考 PPT 及其 Markdown 对照
├── outputs/                   # 生成的 .pptx、figs/、icons/、preview/
├── vector_store/              # 预留给持久化索引（当前为空）
└── memory/                    # 可选的会话记录目录（已 git-ignore）
```

### 各文件职责速查

| 文件 | 职责 | 关键技术点 |
|---|---|---|
| [mcp_server.py](mcp_server.py) | 把流水线包成 MCP 工具，stdio 传输 | `fastmcp`、`@mcp.tool()` 装饰器 |
| [main.py](main.py) | 不经 Agent 的直调入口 | — |
| [scripts/graph.py](scripts/graph.py) | 节点注册、条件边、错误短路、初始状态构造 | LangGraph `StateGraph`、`add_conditional_edges` |
| [scripts/utils.py](scripts/utils.py) | `PPTState` TypedDict、Key 读取、模型名、输出目录 | `python-dotenv`、`TypedDict` |
| [scripts/parse_pdf.py](scripts/parse_pdf.py) | 四类元素抽取、邻域文本采集、同页元素交叉引用、滑窗切块 | PyMuPDF (`fitz`)、bbox 几何、数学符号正则、base64 |
| [scripts/build_vectorstore.py](scripts/build_vectorstore.py) | 文档向量化并建索引，结构化优先、纯文本回退 | sentence-transformers、FAISS `IndexFlatIP`、L2 归一化 |
| [scripts/generate_outline.py](scripts/generate_outline.py) | 语义检索 top-5 → 大纲 JSON | 向量检索、JSON mode、客户端延迟初始化 |
| [scripts/generate_layout.py](scripts/generate_layout.py) | 篇章级版式规划（**未接线**） | 同上；⚠ 客户端在导入期构建 |
| [scripts/download_icons.py](scripts/download_icons.py) | 关键词 → Iconify SVG，404 降级默认图标 | `requests`、优雅降级 |
| [scripts/generate_pptx.py](scripts/generate_pptx.py) | 逐页版式推理 + 忠实渲染 + 关系图绘制 + 兜底版式 | python-pptx、`MSO_SHAPE`、`MSO_CONNECTOR_TYPE`、EMU/`marL` 直写 XML |
| [scripts/references/system_prompts.py](scripts/references/system_prompts.py) | 两条系统提示词，含严格 JSON schema | 提示词工程、结构化输出契约 |
| [scripts/ppt_build/theme.py](scripts/ppt_build/theme.py) | 14 色蓝白学术色板、字体、16:9 几何常量 | 设计系统集中化 |
| [scripts/ppt_build/layout.py](scripts/ppt_build/layout.py) | 绘图原语 + `Tracker` 包围盒相交检测 | 几何不变式断言、`a:outerShdw` 软阴影 XML 注入 |
| [scripts/ppt_build/components.py](scripts/ppt_build/components.py) | 标题带、卡片、要点列表、指标块、页脚 | 组件化版式 |
| [scripts/ppt_build/slides_content.py](scripts/ppt_build/slides_content.py) | 12 页内容页定义（背景 / 模型 / 方法 / 仿真 / 结论） | 每页注册 Tracker |
| [scripts/ppt_build/slides_special.py](scripts/ppt_build/slides_special.py) | 封面、目录（可高亮当前章）、章节分隔、结束页 | — |
| [scripts/ppt_build/fig_scene.py](scripts/ppt_build/fig_scene.py) | 地下停车场自定位场景示意图 | matplotlib 手绘 + 图标合成 |
| [scripts/ppt_build/fig_method.py](scripts/ppt_build/fig_method.py) | 总体框架流程图、语义拓扑图 | `FancyBboxPatch`、`FancyArrowPatch` |
| [scripts/ppt_build/fig_results.py](scripts/ppt_build/fig_results.py) | 4 张结果图（精度 / CDF / 误差棒 / 耗时占比） | matplotlib 图表 |
| [scripts/ppt_build/icons.py](scripts/ppt_build/icons.py) | SVG path → matplotlib patch → 透明重着色 PNG，带缓存 | `svgpath2mpl`、正则解析 `viewBox`/`path d` |
| [scripts/ppt_build/preview.py](scripts/ppt_build/preview.py) | 反向读取 pptx 几何，渲染逐页 PNG | python-pptx 读取、EMU 换算、`MSO_SHAPE_TYPE` 分派 |
| [scripts/ppt_build/build.py](scripts/ppt_build/build.py) | 18 页装配顺序 + 全局重叠断言 + 保存 | 构建即校验（fail-fast） |

---

## 8. 技术栈全景

| 层次 | 技术 | 在本项目中的作用 |
|---|---|---|
| Agent 编排 | **LangGraph** `StateGraph` | 5 节点有向流水线，条件边实现错误短路 |
| Agent 接口 | **MCP** + `fastmcp` | 以 stdio 服务器形式把能力暴露给 Claude Code |
| 大模型 | **通义千问 `qwen-plus`** via DashScope OpenAI 兼容端点 | 大纲规划（`temperature=0.7`）、逐页版式推理（`temperature=0.3`） |
| 结构化输出 | `response_format={"type":"json_object"}` | 强制模型返回可解析 JSON，构成"版式契约" |
| 文档解析 | **PyMuPDF** | 文本、图片（XREF + bbox）、表格（`find_tables`）、公式（字体 + 符号启发式） |
| 嵌入 | **sentence-transformers** `text2vec-base-chinese` | 768 维本地中文向量，无 API 成本 |
| 向量检索 | **FAISS** `IndexFlatIP` | 归一化后内积 = 余弦相似度，精确检索 |
| RAG | 检索增强大纲生成 | 固定查询取 top-5 块喂给大纲提示词 |
| PPT 生成 | **python-pptx** | 空白版式 + 绝对定位；原生形状与连接线，产物可编辑 |
| 底层 XML 操作 | `pptx.oxml.ns.qn` | 直写 `marL` 缩进、注入 `a:outerShdw` 软阴影 |
| 图表绘制 | **matplotlib**（Agg 后端） | 场景图、流程图、拓扑图、4 张结果图 |
| 图标 | **Iconify API** + **svgpath2mpl** | SVG → matplotlib path → 透明 PNG，绕开 cairo/Inkscape |
| 质量护栏 | 自研 `Tracker` 包围盒相交检测 | 内容块重叠即中止构建 |
| 可视化验证 | 自研 pptx → PNG 预览器 | 不开 PowerPoint 也能逐页检查版式 |
| 配置 | **python-dotenv** | 从 `.env` 读取 API Key |
| 依赖管理 | **uv**（`uv.lock`）+ pip 备选 | 可复现环境 |

---

## 9. Agent 深度解析：数量、编排、范式与记忆

这一节回答三个关键问题：有几个 Agent？它们如何组成工作流？用的是 ReAct 还是 Plan-and-Execute？以及记忆如何管理。

### 9.1 先厘清概念：本项目有两层"智能体"

必须先区分清楚，否则容易误判架构：

**外层 —— Claude Code 本身就是一个 Agent。** 它拥有完整的 ReAct 循环（思考 → 调用工具 → 观察结果 → 再思考），可以读文件、跑脚本、调 MCP 工具、看预览图，并根据观察结果决定下一步。本项目通过 MCP 把自己变成了这个外层 Agent 手里的**一件工具**。

**内层 —— LangGraph 流水线不是多 Agent 系统。** 它是一个**确定性有向图**，包含 5 个节点函数，其中 2 个节点会调用大模型。它没有自主的工具选择，没有自主的路由决策，也没有观察—重试循环。

因此，如果按"能自主决策下一步动作的实体"来严格计数：

| 层次 | 数量 | 说明 |
|---|---|---|
| 自主 Agent | **1 个**（外层的 Claude Code） | 拥有真正的 ReAct 循环与工具选择权 |
| LLM 推理节点（可视为"专职 Agent 角色"） | **2 个** | 大纲规划器、版式设计器 |
| 确定性工具节点 | **3 个** | PDF 解析器、索引构建器、图标获取器 |
| 图节点总数 | **5 个** + 1 个 `error` 汇点 | 见 [scripts/graph.py](scripts/graph.py) |

如果按更宽松的、工程实践中常见的"角色"口径来数，内层可以视为 **2 个 LLM 驱动的角色**加 **3 个确定性执行器**：

| 角色 | 对应节点 | 是否调用大模型 | 提示词 | 温度 | 产出 |
|---|---|---|---|---|---|
| ① 大纲规划器 | `generate_outline` | 是 | `OUTLINE_SYSTEM_PROMPT` | 0.7（偏创意） | `{title, slides:[{title, bullets}]}` |
| ② 版式设计器 | `generate_pptx` 内的 `get_layout_instruction` | 是，**每页一次** | `LAYOUT_SYSTEM_PROMPT` | 0.3（偏稳定） | 含坐标/字号/颜色/diagram 的版式契约 |
| ③ 文档解析器 | `parse_pdf` | 否 | — | — | `chunks`、`elements`、`vector_docs` |
| ④ 索引构建器 | `build_vectorstore` | 否 | — | — | FAISS 索引 + 元数据 |
| ⑤ 素材获取器 | `download_icons` | 否 | — | — | `{关键词: SVG 路径}` |

温度的分工体现了一个明确的设计判断：**内容规划需要创意，几何排布需要稳定**。

### 9.2 它们如何组成工作流

```text
┌─────────────────────────────────────────────────────────────────┐
│  外层：Claude Code（唯一的自主 Agent，ReAct 循环）                │
│                                                                 │
│   用户指令 → 思考 → 调用 MCP 工具 ─────────┐                     │
│                ↑                          │                     │
│                └──── 观察返回值 ◄─────────┘                     │
│         （可继续：读预览图 / 重新生成 / 换风格串再来一次）          │
└────────────────────────┬────────────────────────────────────────┘
                         │ generate_ppt_from_pdf(pdf_path, output_name, style)
                         ▼
┌─────────────────────────────────────────────────────────────────┐
│  内层：LangGraph 确定性流水线（无自主路由）                        │
│                                                                 │
│   ③ parse_pdf ──► ④ build_vectorstore ──► ① generate_outline    │
│                                                  │              │
│                              ┌───────────────────┘              │
│                              ▼                                  │
│                     ⑤ download_icons ──► generate_pptx          │
│                                              │                  │
│                                              ├─ 第 1 页 → ② 版式设计器
│                                              ├─ 第 2 页 → ② 版式设计器
│                                              ├─ ...             │
│                                              └─ 第 N 页 → ② 版式设计器
│                                                                 │
│   任一节点置 error ─────────────────► error 汇点 ─────► END      │
└─────────────────────────────────────────────────────────────────┘
```

三个特征值得注意：

1. **单向、无环、无回路。** 图里没有任何一条边指回上游节点，所以没有"重试"或"自我修正"的结构。
2. **错误传播而非抛出。** 每个节点开头都是 `if state.get("error"): return state`，条件边则把控制流导向 `error` 汇点。这让整条流水线对上层调用者呈现为"总是返回一个字符串"。
3. **版式设计器被调用 N 次，一次一页。** 这是整条流水线的耗时主项，且当前是串行的。一次完整运行的大模型调用次数是 **1 + N**（1 次大纲 + N 页版式）。对一篇论文长度的 PDF、10–15 个内容页而言，约 11–16 次 `qwen-plus` 调用，端到端 1–3 分钟。

### 9.3 ReAct 还是 Plan-and-Execute？

**结论：内层流水线在架构上是 Plan-and-Execute；代码中标注的 "ReAct" 只是局部推理，不构成完整的 ReAct 循环；真正的 ReAct 循环存在于外层的 Claude Code。**

逐项对照：

| 判据 | Plan-and-Execute | ReAct | 本项目内层实际情况 |
|---|---|---|---|
| 是否先做出完整全局计划 | 是 | 否，边做边定 | **是** —— `generate_outline` 一次性产出全篇页面清单 |
| 执行期是否可改计划 | 否 | 是 | **否** —— 大纲一旦生成即固定，不再修订 |
| 是否有 观察→再思考 循环 | 否 | 是 | **否** —— 渲染结果从不反馈回模型 |
| 是否自主选择工具 | 否，步骤预定 | 是 | **否** —— 节点顺序在图里硬接线 |
| 失败是否触发重规划 | 否 | 通常是 | **否** —— 只降级到兜底版式或短路到 error |

所以内层是一个标准的两段式 Plan-and-Execute：

- **Plan（规划段）** = `generate_outline`。用 RAG 检索到的上下文一次性规划出整份 PPT 的页面结构与要点分配。
- **Execute（执行段）** = `download_icons` + `generate_pptx`。严格按照计划逐页落地，不回头修改计划。

关于代码里的 ReAct 标注：[scripts/generate_pptx.py:177](scripts/generate_pptx.py#L177) 有一行注释写着 `# === ReAct 核心：动态推理本页布局 ===`。它想表达的是"版式不是查模板得来的，而是模型针对本页内容现场推理出来的"，这个说法在**推理（Reasoning）**这一半上成立 —— 模型确实在为每页做独立的语义分析与几何决策。但它缺少 ReAct 的另一半：**没有 Observation 反馈**。渲染完成后没有任何机制去检查结果、把问题回报给模型、再让它修正。因此更准确的描述是"逐页动态版式推理（per-slide layout reasoning）"，而非 ReAct。

值得指出的是，把它补成真正的 ReAct 是**本项目最高价值的改进点**，而且路径 B 已经把缺失的那块拼图造好了：`Tracker` 重叠检查器就是天然的 Observation 环节。闭环形态应为

```text
版式推理 → 渲染 → Tracker.check() 观察 → 若重叠：把冲突块位置回报给模型 → 重新推理该页
```

这正是让"生成式版式"从"经常好用"变成"可信赖"所需要的循环。详见[扩展方向](#12-扩展方向)第 2 条。

### 9.4 记忆管理

本项目在三个层面上有各自独立的"记忆"，理解它们的边界很重要，因为其中一个目前只是约定而非代码。

**① 单次运行内的工作记忆 —— `PPTState`（已实现）**

`PPTState` 就是流水线的短期工作记忆。它在 `run_ppt_generation` 里初始化，随节点依次累积，运行结束即随进程释放。它是**唯一的**节点间通信通道：节点之间不共享全局变量、不写中间文件、不互相直接调用。

```python
initial_state: PPTState = {
    "pdf_path": pdf_path, "output_name": output_name,
    "language": language, "style": style,
    "chunks": [], "vectorstore": None, "outline": {},
    "downloaded_icons": {}, "final_pptx_path": "", "error": "",
}
final_state = graph.invoke(initial_state)
```

需要注意 LangGraph 的持久化能力（checkpointer / thread_id）**没有启用** —— `workflow.compile()` 是不带参数调用的，所以不存在跨调用的状态恢复或断点续跑。

**② 文档语义记忆 —— FAISS 向量库（已实现，但不持久化）**

向量索引是本项目的"语义长期记忆"载体：它把 PDF 的全部内容变成可按语义检索的形式，供大纲规划器按需取用。它的技术形态是 `IndexFlatIP` + 768 维归一化向量 + 平行的 `doc_ids` / `documents` / `metadatas` 三列表。

但它**只活在内存里**。`vector_store/` 目录存在却是空的，索引在每次运行时从零重建。对同一份 PDF 反复生成时，解析和嵌入的成本会重复支付。改进方式是按 PDF 内容哈希把索引落盘到 `vector_store/`，命中即跳过前两个阶段（见[扩展方向](#12-扩展方向)第 6 条）。

**③ 跨会话对话记忆 —— `memory/` 目录（约定，尚未由代码实现）**

[skill.md](skill.md) 的注意事项里写着：

> 用户每次调用该 skill 时的对话记录用 markdown 文件保存在 `memory` 文件夹下，文件名为对话关闭的时间。

需要明确：**当前代码库中没有任何一行代码会写入 `memory/`**（全仓 grep 无命中，该目录现为空）。这是一条**面向 Agent 层的约定**，而不是流水线的内置功能。也就是说，落盘动作预期由外层的 Claude Code 完成，而非 Python 侧。同时 `memory` 已被 [.gitignore](.gitignore) 排除，注释写明"memory file can store the analysis process based on the PPT skill if commanded" —— "if commanded"（如被要求时）说明它本就被设计成按需触发。

若要让这条约定真正生效，有两种可行做法：

- **Agent 侧（符合原设计意图）** —— 在提示词里明确要求，例如：

  ```text
  生成完成后，把本次的完整决策过程写入 memory/YYYY-MM-DD-HHMM.md：
  包含源 PDF 路径、使用的 style 字符串、输出路径、生成页数、
  以及你对结果的评估和下次应调整的地方。
  ```

  这样做的价值在于：`style` 字符串是本项目最主要的控制杠杆，而"哪种风格串对哪类文档效果好"这类知识无法从代码里推断，正适合沉淀成跨会话记忆。

- **代码侧** —— 在 `generate_pptx` 之后新增一个 `log_session` 节点，把 `final_state` 的关键字段（不含 `vectorstore` 对象，它不可序列化）序列化成 Markdown 写入 `memory/`。节点写法见[扩展方向](#12-扩展方向)第 3 条的模板。

**记忆层次总览**

| 层次 | 载体 | 生命周期 | 当前状态 |
|---|---|---|---|
| 工作记忆 | `PPTState` TypedDict | 单次运行 | ✅ 已实现 |
| 语义记忆 | FAISS `IndexFlatIP` | 单次运行（每次重建） | ⚠️ 已实现但不持久化 |
| 图标缓存 | `outputs/icons/` 文件缓存 | 永久（按名称+颜色键） | ✅ 已实现（路径 B） |
| 会话记忆 | `memory/*.md` | 跨会话 | ❌ 仅有约定，无实现 |
| 图检查点 | LangGraph checkpointer | 跨调用 | ❌ 未启用 |

---

## 10. 输出产物说明

### 10.1 你会得到什么

工具返回单个字符串：要么是生成的 `.pptx` 路径，要么是 `"错误: <原因>"`。除 PPT 之外，以下目录会累积产物：

| 路径 | 内容 |
|---|---|
| `outputs/*.pptx` | 生成的 PPT |
| `outputs/icons/` | 下载的 Iconify SVG（路径 A）与栅格化 PNG（路径 B） |
| `outputs/figs/` | 路径 B 用 matplotlib 渲染的配图 |
| `outputs/preview/` | 逐页 PNG 预览，`slide_01.png` … |

页面为 16:9、13.333 × 7.5 英寸，基于空白版式（`slide_layouts[6]`）构建，所有元素绝对定位。文字、形状、连接线全部是原生 PowerPoint 对象，因此结果完全可编辑 —— 没有任何东西被压平成截图。

### 10.2 参考 PPT

`outputs/A_visual_localization.pptx` 是路径 B 的产物：18 页 —— 封面、目录、4 个章节分隔页、12 个内容页、1 个结束页。它就是具体的质量基准线。重新生成：

```bash
python -m scripts.ppt_build.build
```

预期输出 `Overlap check passed for 12 content slides.` 后跟保存路径。如果你的改动引入了碰撞，构建会中止并打印冲突的块标签对。

### 10.3 单次运行的成本与耗时

一次路径 A 运行发起 **1 + N 次大模型调用**：1 次大纲，然后每个内容页 1 次版式推理。一篇论文长度的 PDF 产出 10–15 个内容页，预算 11–16 次 `qwen-plus` 调用、端到端 1 至 3 分钟，主要耗时在串行的逐页调用上。嵌入是本地的、很便宜；模型加载（约 13 秒）每个进程只付一次。

---

## 11. 已知限制

以下均已对照当前源码核实，不是推测。其中数条是代码与 `skill.md` 描述不一致之处，这里如实列出。

**`generate_layout.py` 没有接入图。** `skill.md` 在大纲和图标之间列了一个 `generate_layout` 阶段，但 [scripts/graph.py](scripts/graph.py) 只注册了 5 个节点，且从未 import 它。因此篇章级版式规划目前是死代码；版式推理改由 `generate_pptx` 逐页完成。另需注意该模块在导入期就构建 OpenAI 客户端，直接接线会重新引入其他模块已规避的"缺 Key 即导入崩溃"问题。

**下载的图标从未被放到页面上。** `download_icons` 填充了 `state["downloaded_icons"]`，但 `generate_pptx` 从不读这个键，而且大纲提示词也没有要求模型输出 `icon_keyword` 字段 —— 所以实践中这个集合通常是空的。图标目前只在路径 B 通过 `scripts/ppt_build/icons.py` 进入页面。

**`OUTPUT_DIR` 是相对工作目录的。** [scripts/utils.py:9](scripts/utils.py#L9) 里的 `"../outputs"` 相对进程工作目录解析，因此从项目根目录运行会写到仓库的**上一级**，而不是 `./outputs/`。请在 MCP 配置里设 `cwd`，或改成基于 `__file__` 的绝对路径（路径 B 在 [scripts/ppt_build/build.py](scripts/ppt_build/build.py) 里已经做对了）。

**路径 A 没有重叠检查。** 守护路径 B 的 `Tracker` 不变式并未应用到大模型生成的几何上 —— 而那里恰恰是它最有价值的地方，因为模型自由输出坐标时可能把框摞在一起。这是当前可获得的最高价值改进。

**`language` 未透传到 MCP。** 在 `mcp_server.py` 中硬编码为 `"zh"`。两条系统提示词都是中文，嵌入模型也是中文专用，因此非中文文档效果较差。

**结构化抽取是启发式的。** 公式识别基于字体名和符号正则，对使用数学风格字体的普通文本会误判；抽出的"公式"是伪 LaTeX，不是真 LaTeX。图片包围盒在旧版 PyMuPDF 上会静默回退成空矩形。抽取到的图片、表格、公式虽然进了检索索引，但**并未**被放进生成的 PPT。

**检索用固定查询且只取 5 块。** `generate_outline` 无论文档多长都固定检索 `"主要内容 关键观点"`、`k=5`。长文档是从一个小的固定窗口里被概括出来的，对后半部分章节的覆盖偏薄。

**没有持久化，也不能增量编辑。** `vector_store/` 是空的，索引每次重建。无法修改已有 PPT，只能重新生成。

**依赖版本未锁定。** 全部使用 `>=` 下界。若要做可复现的公开发布，请固定版本（`uv.lock` 覆盖了 uv 路径，但 `requirements.txt` 没有）。

---

## 12. 扩展方向

大致按"性价比"排序。

**1 — 修正 `OUTPUT_DIR`。** 两行代码，消除最令人困惑的行为：

```python
import os
OUTPUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "outputs")
```

**2 — 把重叠检查器引入路径 A（并由此补成真正的 ReAct 闭环）。** 从 [scripts/ppt_build/layout.py](scripts/ppt_build/layout.py) 导入 `Tracker`，把 `generate_pptx` 画的每个框注册进去，逐页执行 `check()`。发现碰撞时，要么降级到安全的居中版式，要么把碰撞信息回报给模型让它重新推理该页。这一步闭合了让生成式版式变得可信的循环，也正是 [9.3 节](#93-react-还是-plan-and-execute)所讨论的 Observation 环节。

**3 — 向图中添加新节点。** 模式是统一的：

```python
def my_node(state: PPTState) -> PPTState:
    if state.get("error"):
        return state          # 尊重短路约定
    try:
        ...
        state["my_field"] = result
    except Exception as e:
        state["error"] = f"my_node failed: {e}"
    return state
```

然后在 [scripts/graph.py](scripts/graph.py) 里用 `workflow.add_node(...)` 注册，并插入一条在 `state["error"]` 被设置时路由到 `"error"` 的条件边，与既有辅助函数保持一致。

**4 — 把抽取到的配图放上页面。** `parse_pdf` 已经把每张图以 base64 连同页码、bbox、邻域文本一起保存了。把它们写盘、把 ID 暴露给版式提示词，并在版式契约里加一个 `image` 字段，让模型能按 ID 指定使用某张源图。

**5 — 把图标真正接通。** 在 `OUTLINE_SYSTEM_PROMPT` 的 schema 里加上 `icon_keyword`，然后让 `generate_pptx` 放置 `state["downloaded_icons"]` —— 复用路径 B 的 `render_icon` 把 SVG 栅格化成 PNG，因为 `python-pptx` 不能直接嵌入 SVG。

**6 — 持久化索引。** 按 PDF 哈希为键，把 FAISS 索引与元数据存入 `vector_store/`，文档重复处理时跳过解析与嵌入。

**7 — 并行化版式调用。** 逐页大模型调用彼此独立，目前是串行的；并发执行能砍掉长 PPT 大部分的墙钟时间。

**8 — 复用路径 B 的主题系统。** [scripts/ppt_build/theme.py](scripts/ppt_build/theme.py) 加 [components.py](scripts/ppt_build/components.py) 提供了卡片、指标块、标题带以及明确定义的安全内容带。让大模型从这套组件库里**挑组件**而不是输出裸坐标，很可能比任何提示词调优都更能提升产出质量 —— 它把模型的任务从"像素摆放"收窄到"设计选择"。

---

## 13. 常见问题排查

**工具没有出现在 Claude Code 里。**
用 `/mcp` 查看连接状态，`claude mcp list` 确认注册。然后验证服务器能独立启动：`.venv/Scripts/python.exe -c "import mcp_server"`。几乎所有失败都是配置里的解释器路径写错，或你指向的那个 venv 里缺依赖。改完 `.mcp.json` 后要重启 Claude Code。

**`错误: 大纲生成失败: ...`**
API 层面的问题。确认 `DASHSCOPE_API_KEY` 已设置且有效、DashScope 有额度、机器能访问 `dashscope.aliyuncs.com`。注意 Key 是 `python-dotenv` 从**进程工作目录**下的 `.env` 读取的 —— 如果 MCP 服务器从别处启动，请在配置里设 `cwd`，或把 Key 放进配置的 `env` 块。

**`错误: PDF解析失败: ...`**
检查路径（Windows 上用正斜杠或转义反斜杠，并优先用绝对路径）。扫描版 / 纯图片 PDF 提取不出文本 —— 流水线里没有 OCR，这类文件会产出空或近乎空的 PPT。

**`错误: 没有可用的文本块或结构化文档`**
解析成功但没找到任何可索引内容，几乎总是扫描版 PDF。

**服务器启动要好几秒。**
正常。`build_vectorstore.py` 在导入期实例化嵌入模型。有史以来第一次运行还要从 Hugging Face 下载约 400 MB，之后走缓存。想消除延迟，把模型构建移进函数内并加一个模块级缓存。

**`ModuleNotFoundError: No module named 'matplotlib'` / `'svgpath2mpl'`。**
你在跑路径 B，它的这两个依赖不在清单里。安装：`uv add matplotlib svgpath2mpl`。

**找不到生成的文件。**
以返回的路径为准。因为 `OUTPUT_DIR` 是 `"../outputs"`，文件通常落在仓库**上一级**。见[已知限制](#11-已知限制)。

**页面元素重叠或文字溢出。**
已知缺口：路径 A 不跑重叠检查。用"要点更少、字号更大"的风格串重新生成，用 `scripts/ppt_build/preview.py` 检视，并考虑实施[扩展方向](#12-扩展方向)第 2 条。

**能编辑已有的 PPT 吗？**
不能。每次调用都是全新生成。用新的 `output_name` 迭代。

**能换成别的大模型吗？**
可以，改动很小。[scripts/utils.py](scripts/utils.py) 里的 `QWEN_MODEL` 选择模型，客户端是用 OpenAI SDK 打 DashScope 兼容端点 —— 换掉 `base_url` 和 Key 即可对接任何 OpenAI 兼容的供应商。注意保留对 `response_format={"type": "json_object"}` 的支持，因为两条提示词都依赖结构化 JSON 输出。

**对英文 PDF 有效吗？**
部分有效。流水线能跑，但嵌入模型是中文专用的，两条系统提示词也是中文写的。要获得可靠的英文支持，需要换嵌入模型（例如 `all-MiniLM-L6-v2` 或多语言模型）、翻译 [scripts/references/system_prompts.py](scripts/references/system_prompts.py) 里的提示词，并把 `language` 从 `mcp_server.py` 透传下去。


