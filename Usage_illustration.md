# PPT_skill_langgraph — Usage Illustration

> Turn a PDF (paper, report, whitepaper) into a presentation-ready `.pptx`, driven by
> a LangGraph state machine and exposed to Claude Code as an MCP tool.

---

## Table of Contents

1. [What This Project Does](#1-what-this-project-does)
2. [How It Works — Principles](#2-how-it-works--principles)
3. [Repository Map](#3-repository-map)
4. [Installation](#4-installation)
5. [Quick Start (Standalone, No Claude / MCP)](#5-quick-start-standalone-no-claude--mcp)
6. [Connecting to Claude Code via MCP](#6-connecting-to-claude-code-via-mcp)
7. [Standard Prompt Examples](#7-standard-prompt-examples)
8. [Understanding the Output](#8-understanding-the-output)
9. [Known Limitations](#9-known-limitations)
10. [Extending the Project](#10-extending-the-project)
11. [Troubleshooting & FAQ](#11-troubleshooting--faq)

---

## 1. What This Project Does

You hand it a PDF and a one-line style description. It reads the PDF (text, images,
tables, formulas), builds a searchable vector index of the content, asks a large
language model to plan an outline and then to reason out a per-slide layout, and
finally emits a real PowerPoint file through `python-pptx`.

The point of the design is that **layout is treated as a reasoning task, not a
template lookup**. Instead of dropping bullets into a fixed master slide, the model
returns an explicit geometry specification in JSON (coordinates in inches, font
sizes, hex colors, optional node-and-edge diagrams), and a deterministic renderer
draws exactly that. This keeps the creative decision with the model and the pixel
math with Python.

### At a glance

| Item | Value |
|------|-------|
| Input | A local PDF file path |
| Output | `.pptx`, 16:9, 13.333 × 7.5 inches |
| Orchestration | LangGraph `StateGraph`, 5 wired nodes + error sink |
| LLM | Alibaba Qwen (`qwen-plus`) via the OpenAI-compatible DashScope endpoint |
| Embeddings | `shibing624/text2vec-base-chinese`, 768-dim, local |
| Vector search | FAISS `IndexFlatIP` on L2-normalized vectors (= cosine similarity) |
| Icons | Iconify HTTP API |
| Interface | `fastmcp` stdio server → callable from Claude Code |
| Python | 3.13+ |

### Two independent paths in this repository

This is the single most important thing to understand before you start, because the
two paths have different capabilities and are invoked differently.

**Path A — the automated pipeline (`scripts/graph.py`).** Generic: works on any PDF,
driven by the LLM end to end. This is what the MCP tool calls. It is the product.

**Path B — the reference builder (`scripts/ppt_build/`).** A hand-written,
fully deterministic 18-slide academic deck for one specific paper
(`docs/A.pdf`, a visual self-localization paper). Its content is hardcoded in
Python. It uses no LLM at all. It exists as the **quality target** — a concrete
demonstration of the layout standard Path A is aiming for, plus a library of
reusable primitives (theme, cards, metric chips, overlap checker, matplotlib
figure builders, icon rasterizer).

Treat Path B as a worked example and a component library, not as a general-purpose
converter. Pointing it at a different PDF will not work; it does not read the PDF.

---

## 2. How It Works — Principles

### 2.1 The pipeline as a state machine

Path A is a LangGraph `StateGraph`. Every node has the same signature —
`PPTState -> PPTState` — so each stage reads the accumulated state, adds its own
contribution, and passes the whole thing forward. Between every pair of nodes sits a
conditional edge that inspects `state["error"]`: if any stage recorded a failure,
control jumps straight to a pass-through `error` node and out to `END`.

```text
            ┌──────────────┐
            │  parse_pdf   │  PDF → text chunks + structured elements
            └──────┬───────┘
                   │ error? ──────────────┐
            ┌──────▼────────────┐         │
            │ build_vectorstore │  embed + FAISS index
            └──────┬────────────┘         │
                   │ error? ──────────────┤
            ┌──────▼───────────┐          │
            │ generate_outline │  retrieve top-5 → Qwen → outline JSON
            └──────┬───────────┘          │
                   │ error? ──────────────┤
            ┌──────▼───────────┐          │
            │  download_icons  │  Iconify SVG fetch (keyword → file)
            └──────┬───────────┘          │
                   │ error? ──────────────┤
            ┌──────▼───────────┐    ┌─────▼─────┐
            │  generate_pptx   │    │   error   │
            │  (per-slide LLM  │    └─────┬─────┘
            │   layout + draw) │          │
            └──────┬───────────┘          │
                   └──────► END ◄─────────┘
```

The practical consequence: **failures never raise, they propagate**. A missing API
key or an unreadable PDF returns the string `"错误: <reason>"` from
`run_ppt_generation` rather than a traceback. When calling through MCP, that error
string is what Claude will show you.

### 2.2 The shared state object

Defined in [scripts/utils.py](scripts/utils.py) as a `TypedDict`:

| Field | Written by | Meaning |
| --- | --- | --- |
| `pdf_path` | caller | Absolute path to the source PDF |
| `output_name` | caller | Output filename stem, no extension |
| `language` | caller | Language hint; `"zh"` in practice |
| `style` | caller | Free-text style prompt, forwarded to the LLM verbatim |
| `chunks` | `parse_pdf` | 500-char sliding-window text chunks, 50-char overlap |
| `vectorstore` | `build_vectorstore` | dict: FAISS `index`, `doc_ids`, `documents`, `metadatas`, `model` |
| `outline` | `generate_outline` | Deck plan: `{title, slides:[{title, bullets}]}` |
| `downloaded_icons` | `download_icons` | `{keyword: local_svg_path}` |
| `final_pptx_path` | `generate_pptx` | Path of the saved file |
| `error` | any node | Non-empty short-circuits the graph |

`parse_pdf` additionally writes `elements` and `vector_docs`, which are not declared
in the `TypedDict`. That is harmless at runtime — `TypedDict` is not enforced — but
worth knowing if you extend the state.

### 2.3 Stage 1 — PDF parsing beyond plain text

[scripts/parse_pdf.py](scripts/parse_pdf.py) uses PyMuPDF and extracts four kinds of
content, each normalized into a common element record:

- **Text** — the whole document, then chunked with a sliding window.
- **Images** — extracted by XREF, kept as base64, positioned via `get_image_bbox`.
- **Tables** — `page.find_tables()`, serialized to Markdown pipe tables so the LLM
  can read them as text.
- **Formulas** — heuristic detection: a span qualifies if its font name contains
  `math`/`symbol`/`mt`/`cm`, or its text matches a Unicode math-symbol regex
  (`∑ ∫ ∂ √ ∞ π θ λ …`). Wrapped as pseudo-LaTeX `$$ … $$`.

Two ideas make this more than an extraction dump. First, **every non-text element
carries its surrounding text**: `get_surrounding_text` expands the element's bounding
box by a 50-point radius and collects the words inside, so a figure arrives at the
LLM with its caption and nearby prose attached. Second, **elements are cross-linked**:
any two elements on the same page whose top-left corners are within 200 points on
both axes are recorded in each other's `related_ids`, giving a crude
figure-to-caption-to-table adjacency graph.

### 2.4 Stage 2 — Retrieval index

[scripts/build_vectorstore.py](scripts/build_vectorstore.py) embeds with
`shibing624/text2vec-base-chinese` (768 dimensions, runs locally, no API call) and
indexes with `faiss.IndexFlatIP`. Because the embeddings are requested with
`normalize_embeddings=True`, inner product equals cosine similarity — a flat exact
index is the right choice at this document scale, and no approximation is involved.

The node prefers the structured `vector_docs` from stage 1 and **falls back to plain
`chunks`** if they are absent, so the pipeline still works if structural extraction
finds nothing. If both are empty it sets an error rather than producing an empty deck.

> The model is instantiated at module import, not inside the function. First run
> downloads roughly 400 MB from Hugging Face; subsequent runs load from cache in
> about 13 seconds on a warm disk. This import cost is paid when the MCP server
> starts, which is why the server takes a few seconds to become ready.

### 2.5 Stage 3 — Outline planning

[scripts/generate_outline.py](scripts/generate_outline.py) embeds the fixed query
`"主要内容 关键观点"` ("main content, key viewpoints"), retrieves the top 5 nearest
chunks, and passes them as `{context}` into `OUTLINE_SYSTEM_PROMPT`. The user's
`style` string is passed as the user message. The call uses
`response_format={"type": "json_object"}` so Qwen must return parseable JSON:

```json
{
  "title": "Presentation title",
  "slides": [
    { "title": "Slide title", "bullets": ["point 1", "point 2"] }
  ]
}
```

The OpenAI client is **lazily initialized** via `get_client()`. This is deliberate:
if the client were built at import time, a missing `DASHSCOPE_API_KEY` would crash
the module on import and the MCP server would fail to start at all, instead of
returning a readable error at call time.

### 2.6 Stage 4 — Icons

[scripts/download_icons.py](scripts/download_icons.py) collects `icon_keyword` values
from the outline and fetches `https://api.iconify.design/mdi/{keyword}.svg`. On a 404
it silently substitutes `mdi/file-document-outline.svg`, so a bad keyword degrades to
a generic document icon instead of failing the run. Files land in
`<OUTPUT_DIR>/icons/`.

> See [Known Limitations](#9-known-limitations): in the current wiring these icons are
> downloaded but never placed onto slides by `generate_pptx`. The richer icon path
> lives in Path B.

### 2.7 Stage 5 — Layout as a reasoning step

This is the heart of the project. [scripts/generate_pptx.py](scripts/generate_pptx.py)
does **not** apply a template. For every content slide it calls
`get_layout_instruction(title, bullets, style)`, which asks Qwen (at a low
`temperature=0.3`, because geometry should be stable rather than creative) to return a
layout contract:

```json
{
  "layout_type": "left_image_right_text | two_columns | flow_diagram | cycle_diagram | ...",
  "title":   { "x": 0.6, "y": 0.4, "width": 12.1, "height": 0.9,
               "font_size": 36, "color": "#1A56DB" },
  "content": { "x": 0.6, "y": 1.6, "width": 6.0, "height": 5.0,
               "items": [ { "text": "...", "font_size": 22, "indent_level": 0 } ] },
  "diagram": {
    "type": "flowchart | cycle | hierarchy | comparison",
    "nodes": [ { "id": 1, "label": "Start", "x": 7.2, "y": 2.0,
                 "width": 1.5, "height": 0.6, "color": "#4CAF50" } ],
    "edges": [ { "from": 1, "to": 2, "label": "then" } ]
  }
}
```

Coordinates are in **inches from the top-left corner**, on a 13.333 × 7.5 canvas.
Python then renders that spec literally: `_draw_title`, `_draw_content` (with
paragraph indent written straight into the `marL` XML attribute in EMU), and
`draw_diagram`, which places rounded rectangles and wires them together with real
PowerPoint straight connectors — so the diagram stays editable in PowerPoint rather
than being flattened to an image.

If the model returns malformed JSON or the call fails, the function logs the problem
and returns a **centered fallback layout** built from the same bullets. One bad slide
therefore costs you that slide's design, not the whole deck.

Two slide types bypass layout reasoning entirely and use fixed templates:
`type: "cover"` (navy background, 48 pt centered title, optional subtitle) and
`type: "toc"` (numbered list at 28 pt).

### 2.8 The overlap invariant (Path B)

The reference builder contributes an idea worth borrowing. Every visible block is
registered with a `Tracker` (in [scripts/ppt_build/layout.py](scripts/ppt_build/layout.py)),
which stores bounding boxes and then checks all pairs for intersection with a 0.02 inch
tolerance. Title bands and footers are excluded by tag; content blocks are not.
[scripts/ppt_build/build.py](scripts/ppt_build/build.py) runs this check across all
content slides and **aborts the build** if anything overlaps:

```text
Overlap check passed for 12 content slides.
```

This converts "the slide looks wrong" into a hard, automated assertion — the kind of
guardrail that a generative layout system needs, since an LLM emitting free-form
coordinates will occasionally place two boxes on top of each other.

Path B also ships a **visual previewer**
([scripts/ppt_build/preview.py](scripts/ppt_build/preview.py)) that re-reads the saved
`.pptx`, walks real shape geometry, and renders each slide to PNG through matplotlib.
It is approximate on text metrics but faithful on boxes, which makes it useful for
eyeballing layout without opening PowerPoint.

### 2.9 Icon rasterization without a native toolchain

[scripts/ppt_build/icons.py](scripts/ppt_build/icons.py) fetches an Iconify SVG,
extracts the `viewBox` and `<path d="...">` data with regex, converts the path data to
matplotlib patches via `svgpath2mpl`, and saves a transparent recolored PNG. This
avoids any dependency on cairo or Inkscape, which matters on Windows. Results are
cached in `outputs/icons/` keyed by name and color.

---

## 3. Repository Map

```text
PPT_skill_langgraph/
├── mcp_server.py              # MCP entry point — exposes generate_ppt_from_pdf
├── main.py                    # Standalone smoke test
├── skill.md                   # Skill card (name, triggers, params, flow)
├── pyproject.toml             # Dependencies (uv-managed)
├── requirements.txt           # pip alternative
├── .env                       # DASHSCOPE_API_KEY  ← keep this out of git
│
├── scripts/                   # ── PATH A: the automated pipeline ──
│   ├── graph.py               # LangGraph wiring + run_ppt_generation()
│   ├── utils.py               # PPTState, config constants, OUTPUT_DIR
│   ├── parse_pdf.py           # text / images / tables / formulas + context linking
│   ├── build_vectorstore.py   # sentence-transformers + FAISS
│   ├── generate_outline.py    # retrieval → Qwen → outline JSON
│   ├── generate_layout.py     # deck-level layout pass (NOT wired into the graph)
│   ├── download_icons.py      # Iconify SVG fetch
│   ├── generate_pptx.py       # per-slide layout reasoning + python-pptx rendering
│   ├── references/
│   │   └── system_prompts.py  # OUTLINE_SYSTEM_PROMPT, LAYOUT_SYSTEM_PROMPT
│   │
│   └── ppt_build/             # ── PATH B: reference deck + component library ──
│       ├── build.py           # assembles 18 slides, enforces overlap check
│       ├── theme.py           # palette, fonts, margins, safe content band
│       ├── layout.py          # primitives (add_rect/add_text/add_pic) + Tracker
│       ├── components.py      # title_band, card, bullets, metric_chip, footer
│       ├── slides_special.py  # cover / toc / section divider / closing
│       ├── slides_content.py  # the 12 content slides, content hardcoded
│       ├── fig_scene.py       # scene schematic (matplotlib)
│       ├── fig_method.py      # framework + topology diagrams
│       ├── fig_results.py     # accuracy bars, CDF, error bars, time pie
│       ├── icons.py           # Iconify SVG → transparent PNG
│       └── preview.py         # .pptx → PNG previews
│
├── docs/A.pdf                 # Sample input (the paper Path B targets)
├── references/                # Human-made reference decks + their markdown
├── outputs/                   # Generated .pptx, figs/, icons/, preview/
├── vector_store/              # Reserved for persisted indexes (currently empty)
└── memory/                    # Optional session logs (git-ignored)
```

Note that `vector_store/` is empty: the FAISS index currently lives only in memory
for the duration of a run and is rebuilt on every call.

---

## 4. Installation

### 4.1 Prerequisites

- Python 3.13 (pinned in `.python-version`)
- A DashScope (Alibaba Qwen) API key — [get one here](https://dashscope.console.aliyun.com/)
- Internet access on first run (downloads the `shibing624/text2vec-base-chinese`
  embedding model, ~400 MB, and calls the Iconify API for icons)

### 4.2 Install dependencies

This project uses [uv](https://github.com/astral-sh/uv) (`uv.lock` is checked in),
but plain `pip` works too.

```bash
# with uv (recommended, reproducible)
uv sync

# or with pip
pip install -r requirements.txt
```

`requirements.txt` and `pyproject.toml` cover the LangGraph pipeline (Path A).
Path B (`scripts/ppt_build/`) additionally imports `matplotlib` and
`svgpath2mpl`, which are **not** currently listed in either dependency file.
Install them explicitly if you plan to run or extend the reference-deck builder:

```bash
uv add matplotlib svgpath2mpl
# or: pip install matplotlib svgpath2mpl
```

`chromadb` is listed in `pyproject.toml` but is not imported anywhere in the
code — FAISS is the vector store actually used. Safe to leave installed or drop.

### 4.3 Configure your API key

Create `.env` in the project root (a starter one already exists):

```env
DASHSCOPE_API_KEY=sk-xxxxxxxxxxxxxxxxxxxxxxxx
```

**Security note:** [.gitignore](.gitignore) currently comments out the `.env`
line, meaning `.env` will be tracked and pushed to GitHub as-is. Before
publishing, either uncomment that line in `.gitignore` or remove `.env` from
git's index (`git rm --cached .env`), otherwise your API key becomes public.

---

## 5. Quick start (standalone, no Claude / MCP)

Useful for a first smoke test before wiring anything into an agent.

```bash
# activate the environment uv created, then:
python main.py
```

[main.py](main.py) is a small test harness that calls `run_ppt_generation`
directly. Edit the `pdf_path` at the top of the file to point at your own PDF
(the current path is a local absolute path from development and will not
exist on a fresh clone):

```python
from scripts.graph import run_ppt_generation

result = run_ppt_generation(
    pdf_path="docs/A.pdf",              # any PDF you want to convert
    output_name="my_deck",
    style="专业学术汇报，蓝色色调，严谨风格，密度适中",
)
print(result)  # -> absolute path to the generated .pptx, or "错误: ..." on failure
```

Remember the output path resolves relative to **`OUTPUT_DIR = "../outputs"`**
(see [scripts/utils.py:9](scripts/utils.py#L9)), i.e. one directory above your
current working directory when the process started — not necessarily inside
this repo's `outputs/` folder. Run `python main.py` from the project root and
check the printed path if the file isn't where you expect it.

---

## 6. Connecting to Claude Code via MCP

[mcp_server.py](mcp_server.py) wraps the pipeline as a **single MCP tool**,
`generate_ppt_from_pdf`, served over stdio with
[FastMCP](https://github.com/jlowin/fastmcp). Once Claude Code is configured
to launch this server, you can simply ask Claude in natural language to turn
a PDF into a PPTX, and it will call the tool for you.

### 6.1 What gets exposed

```python
@mcp.tool()
def generate_ppt_from_pdf(pdf_path: str, output_name: str = "output", style: str = "专业蓝") -> str:
    """根据 PDF 文件生成专业 PPT，返回生成的文件路径。"""
```

| Parameter | Required | Default | Notes |
|---|---|---|---|
| `pdf_path` | yes | — | Absolute path is safest on Windows |
| `output_name` | no | `"output"` | No `.pptx` extension |
| `style` | no | `"专业蓝"` | Free-text style prompt, Chinese or English |

Note `language` exists in `PPTState` and in `skill.md`'s documented inputs,
but is **not** exposed as an MCP parameter — it's hardcoded to `"zh"` inside
`generate_ppt_from_pdf`. If you need English decks, edit
[mcp_server.py](mcp_server.py) to pass through a `language` argument — the
underlying `run_ppt_generation` already accepts one.

### 6.2 Verify the server runs before wiring it up

Always confirm the server imports and starts on its own first. A silent import
failure is the most common cause of "the tool doesn't show up in Claude".

```bash
# from the project root
.venv/Scripts/python.exe -c "import mcp_server; print('OK:', mcp_server.mcp.name)"
# expected: OK: PPT Generator
```

Then try launching it directly:

```bash
.venv/Scripts/python.exe mcp_server.py
```

It will sit there waiting on stdin — that is correct behavior for a stdio MCP
server. Press `Ctrl+C` to exit. Expect a few seconds of startup delay while the
sentence-transformers model loads at import time.

### 6.3 Register the server with Claude Code

The most reliable route is the CLI, which writes the config for you:

```bash
claude mcp add ppt-generator \
  --scope project \
  -- D:/ppt_pro_upload/PPT_skill_langgraph/.venv/Scripts/python.exe \
     D:/ppt_pro_upload/PPT_skill_langgraph/mcp_server.py
```

- `--scope project` writes to `.mcp.json` in the repo, so collaborators who clone
  it get the server too. Use `--scope user` to register it for yourself globally
  across all projects instead.
- Everything after `--` is the launch command. Point at the **venv interpreter**,
  not a bare `python`, so the server gets the right dependencies.

Equivalently, create `.mcp.json` in the project root by hand:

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

Setting `cwd` is worth doing here because `OUTPUT_DIR` is relative — it makes the
output location predictable. The `env` block is optional since `python-dotenv`
already reads `.env`; if you do use it, remember `.mcp.json` is a committed file,
so prefer `.env` for the secret.

On macOS or Linux the interpreter path is `.venv/bin/python` instead.

### 6.4 Confirm Claude can see the tool

Restart Claude Code, then:

```text
/mcp
```

You should see `ppt-generator` listed as connected, exposing one tool. If it shows
as failed, check `claude mcp list` and the server's stderr — most failures are a
wrong interpreter path or a missing dependency in the venv you pointed at.

To pre-approve the tool so Claude doesn't prompt on every call, add it to
`.claude/settings.local.json`:

```json
{
  "permissions": {
    "allow": ["mcp__ppt-generator__generate_ppt_from_pdf"]
  }
}
```

The naming convention is `mcp__<server-name>__<tool-name>`.

### 6.5 Optional: register it as a Skill instead

[skill.md](skill.md) is written as a skill card with trigger keywords
(`生成PPT`, `自动做PPT`, `PDF转PPT`, `ppt from pdf`). If you'd rather have Claude
discover this capability as a skill than as a raw MCP tool, move it to
`.claude/skills/auto-ppt-generator/SKILL.md` and give it YAML frontmatter:

```yaml
---
name: auto-ppt-generator
description: Generate a professional PPTX from a PDF. Use when the user asks to
  convert a paper or report into slides, or mentions 生成PPT / PDF转PPT.
---
```

The MCP route and the skill route are complementary: MCP provides the callable
tool, the skill tells Claude *when and how* to reach for it.

---

## 7. Standard Prompt Examples

Once the MCP server is connected you don't call the tool by name — you describe
what you want and Claude maps it onto `generate_ppt_from_pdf`. The `style`
parameter is a free-text prompt forwarded to the LLM, so it is where most of your
control lives.

### 7.1 Minimal

```text
Convert docs/A.pdf into a PowerPoint deck.
```

Claude fills in `output_name="output"` and `style="专业蓝"`.

### 7.2 Recommended shape — be explicit about all three parameters

```text
Use the ppt-generator MCP tool to turn D:/papers/underground_localization.pdf
into a deck. Name the file underground_localization_slides, and use the style
"Generate the PPT for A.pdf using the PPT skill, where the following demands have to be satisfied: 
1. Based on the the understanding of the system model, generate a complete scene schematic using your drawing skills/tools, where online icons on open website are encouraged to be leveraged. 
2. The layout should be designed according to the existing examples in the references file. Specifically, the PPT layout should be compact, with the text content matching the layout modules. Notably, nothing can overlap each other, which needs to carefully checked before outputing this PPT. 
3. The textual content should include title, subtitle and phrases, sentences. The content should be reasonably detailed and omitted according to the importance of content and the layout.
4. The logic of the whole PPt must include the research background, the system model and problem formulation, the detailed research method and designed algorithm, the simulation settings and simulation results.".
```

Naming the tool explicitly and quoting the style string is the most reliable
formulation: it removes ambiguity about which parameter is which.

### 7.3 English-language prompt with an English style

```text
Generate slides from D:/reports/q3_market_review.pdf using the ppt-generator tool.
Set output_name to q3_market_review and style to
"corporate consulting deck, navy and teal, data-dense, comparison tables preferred".
```

The `style` string reaches the LLM verbatim, so English style prompts work —
but the outline prompt and the embedding model are both tuned for Chinese, so
Chinese source documents and Chinese style strings give the most consistent
results today.

### 7.4 Style prompts that actually change the output

The style string influences both outline planning and per-slide layout
reasoning. Vocabulary that maps onto the layout contract works best:

| Intent | Style string to use |
|---|---|
| Academic defense | `专业学术汇报，蓝色色调，严谨风格，密度适中` |
| Executive summary | `高管汇报风格，信息精简，每页不超过 3 个要点，大字号` |
| Technical deep-dive | `技术评审风格，密度较高，多用流程图和层次结构图` |
| Teaching material | `教学讲义风格，循序渐进，多用循环图与对比图，配色明亮` |
| Minimal / clean | `极简风格，大量留白，单栏居中，弱化装饰` |

Useful levers, because they correspond to real fields in the JSON contract:
requesting flow diagrams or cycle diagrams nudges the model to emit a `diagram`
block; specifying bullet counts controls `content.items` length; naming a color
influences the `color` hex values.

### 7.5 Multi-step conversational workflow

Because Claude has filesystem access alongside the MCP tool, you can chain steps
in one conversation:

```text
1. Read docs/A.pdf and summarize its contribution in 5 bullets so I can check
   the framing before we build anything.
2. Then generate the deck with the ppt-generator tool, output_name
   "visual_localization_v1", style "IEEE 会议汇报风格，深蓝配色，图表优先".
3. Tell me the exact output path and how many slides it produced.
```

This is the pattern worth adopting for real work: validate the model's
understanding of the source *before* spending a full generation run on it.

### 7.6 Iterating on a deck

```text
That deck's content pages are too dense. Regenerate it as
"visual_localization_v2" with style
"每页最多 3 个要点，字号 在18 - 36 号之间调整，多留白，关键数据用图表呈现".
```

Each call is a fresh, independent run — there is no incremental editing of an
existing `.pptx`. Iterate by regenerating under a new `output_name` and keeping
the versions side by side for comparison.

### 7.7 Inspecting results visually

```text
Render outputs/visual_localization_v2.pptx to PNG previews using
scripts/ppt_build/preview.py, then show me slides 4 through 8 and tell me
whether any text boxes collide.
```

This uses Path B's previewer against a Path A deck, which works fine — the
previewer only reads shape geometry from the saved file.

---

## 8. Understanding the Output

### 8.1 What you get

The tool returns a single string: either the path to the generated `.pptx`, or
`"错误: <reason>"`. Alongside the deck, these directories accumulate artifacts:

| Path | Contents |
|---|---|
| `outputs/*.pptx` | The generated decks |
| `outputs/icons/` | Downloaded Iconify SVGs (Path A) and rasterized PNGs (Path B) |
| `outputs/figs/` | Matplotlib figures rendered by Path B |
| `outputs/preview/` | Per-slide PNG previews, `slide_01.png` … |

Slides are 16:9 at 13.333 × 7.5 inches, built on the blank layout
(`slide_layouts[6]`) with every element positioned absolutely. Text, shapes, and
connectors are all native PowerPoint objects, so the result is fully editable —
nothing is flattened into a screenshot.

### 8.2 The reference deck

`outputs/A_visual_localization.pptx` is Path B's output: 18 slides — cover,
outline, four section dividers, twelve content slides, and a closing slide. It is
the concrete quality bar. Regenerate it with:

```bash
python -m scripts.ppt_build.build
```

Expect `Overlap check passed for 12 content slides.` followed by the save path.
If a change you make introduces a collision, the build aborts and prints the
offending pair of block tags.

### 8.3 Cost and timing per run

A single Path A run makes **1 + N LLM calls**: one for the outline, then one per
content slide for layout reasoning. On a paper-length PDF producing 10–15 content
slides, budget 11–16 `qwen-plus` calls and one to three minutes end to end,
dominated by the sequential per-slide calls. Embedding is local and cheap; the
model load (~13 s) is paid once per process.

---

## 9. Known Limitations

Documented honestly, since several are places where the code and `skill.md`
disagree. All of these are verified against the current source, not speculation.

**`generate_layout.py` is not wired into the graph.** `skill.md` lists a
`generate_layout` stage between outline and icons, but
[scripts/graph.py](scripts/graph.py) registers only five nodes and never imports
it. Deck-level layout planning is therefore dead code today; layout reasoning
happens per-slide inside `generate_pptx` instead. Note also that this module
builds its OpenAI client at import time, so wiring it in as-is would reintroduce
the import-time crash on a missing API key that the other modules avoid.

**Downloaded icons are never placed on slides.** `download_icons` populates
`state["downloaded_icons"]`, but `generate_pptx` never reads that key, and the
outline prompt does not ask the model for an `icon_keyword` field — so in
practice the set is usually empty anyway. Icons currently only reach slides in
Path B, via `scripts/ppt_build/icons.py`.

**`OUTPUT_DIR` is CWD-relative.** `"../outputs"` in
[scripts/utils.py:9](scripts/utils.py#L9) resolves against the process working
directory, so running from the project root writes to the *parent* of the repo,
not `./outputs/`. Set `cwd` in your MCP config, or change it to an absolute path
derived from `__file__` (Path B already does this correctly in
[scripts/ppt_build/build.py](scripts/ppt_build/build.py)).

**No overlap checking in Path A.** The `Tracker` invariant that guards Path B is
not applied to LLM-generated geometry — which is exactly where it would be most
valuable, since a model emitting free coordinates can place boxes on top of one
another. This is the highest-value improvement available.

**`language` is not plumbed through MCP.** Hardcoded to `"zh"` in
`mcp_server.py`. Both system prompts are Chinese, and the embedding model is
Chinese-specific, so non-Chinese documents will work less well.

**Structural extraction is heuristic.** Formula detection is font-name and
symbol-regex based and will produce false positives on ordinary text in math-ish
fonts; extracted "formulas" are pseudo-LaTeX, not real LaTeX. Image bounding
boxes silently fall back to an empty rect on older PyMuPDF. Extracted images,
tables, and formulas are indexed for retrieval but are **not** placed into the
generated deck.

**Retrieval uses a fixed query and only 5 chunks.** `generate_outline` always
searches for `"主要内容 关键观点"` with `k=5`, regardless of document length. Long
documents are summarized from a small, fixed-size window, so coverage of later
sections is thin.

**No persistence or incremental editing.** `vector_store/` is empty; the index is
rebuilt every run. There is no way to modify an existing deck — only to
regenerate.

**Unpinned dependencies.** All versions use `>=` lower bounds. For a reproducible
public release, pin them (`uv.lock` covers the uv path, but `requirements.txt`
does not).

---

## 10. Extending the Project

Ordered roughly by value per unit of effort.

**1 — Fix `OUTPUT_DIR`.** Two lines, removes the most confusing behavior:

```python
import os
OUTPUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "outputs")
```

**2 — Bring the overlap checker into Path A.** Import `Tracker` from
[scripts/ppt_build/layout.py](scripts/ppt_build/layout.py), register each box that
`generate_pptx` draws, and run `check()` per slide. On a collision, either fall
back to the safe centered layout or re-prompt the model with the collision
reported. This closes the loop that makes generative layout trustworthy.

**3 — Add a new node to the graph.** The pattern is uniform:

```python
def my_node(state: PPTState) -> PPTState:
    if state.get("error"):
        return state          # respect the short-circuit
    try:
        ...
        state["my_field"] = result
    except Exception as e:
        state["error"] = f"my_node failed: {e}"
    return state
```

Then in [scripts/graph.py](scripts/graph.py) register it with
`workflow.add_node(...)` and insert a conditional edge that routes to `"error"`
when `state["error"]` is set, mirroring the existing helpers.

**4 — Place extracted figures onto slides.** `parse_pdf` already keeps every image
as base64 with page number, bbox, and surrounding text. Write them to disk, expose
their IDs to the layout prompt, and add an `image` field to the layout contract so
the model can request a specific source figure by ID.

**5 — Wire up icons properly.** Add `icon_keyword` to `OUTLINE_SYSTEM_PROMPT`'s
schema, then have `generate_pptx` place `state["downloaded_icons"]` — reusing
Path B's `render_icon` to rasterize SVG to PNG, since `python-pptx` cannot embed
SVG directly.

**6 — Persist the index.** Save the FAISS index and metadata into
`vector_store/`, keyed by a hash of the PDF, and skip parsing and embedding when a
document is re-processed.

**7 — Parallelize layout calls.** The per-slide LLM calls are independent and
currently sequential; running them concurrently would cut most of the wall-clock
time on longer decks.

**8 — Reuse Path B's theme system.** [scripts/ppt_build/theme.py](scripts/ppt_build/theme.py)
plus [components.py](scripts/ppt_build/components.py) give you cards, metric chips,
title bands, and a defined safe content band. Letting the LLM choose *components*
from this library rather than raw coordinates would likely raise output quality
more than any prompt tuning — it narrows the model's job from pixel placement to
design selection.

---

## 11. Troubleshooting & FAQ

**The tool doesn't appear in Claude Code.**
Run `/mcp` to check connection status and `claude mcp list` to confirm
registration. Then verify the server starts standalone:
`.venv/Scripts/python.exe -c "import mcp_server"`. Nearly all failures are a wrong
interpreter path in the config or a dependency missing from the venv you pointed
at. Restart Claude Code after editing `.mcp.json`.

**`错误: 大纲生成失败: ...` (outline generation failed).**
An API problem. Confirm `DASHSCOPE_API_KEY` is set and valid, that you have
DashScope quota, and that the machine can reach
`dashscope.aliyuncs.com`. Note the key is read via `python-dotenv` from `.env` in
the **process working directory** — if the MCP server launches elsewhere, set
`cwd` in the config or put the key in the config's `env` block.

**`错误: PDF解析失败: ...`**
Check the path (use forward slashes or escaped backslashes on Windows, and prefer
absolute paths). Scanned/image-only PDFs yield no extractable text — there is no
OCR in the pipeline, so those will produce an empty or near-empty deck.

**`错误: 没有可用的文本块或结构化文档`**
Parsing succeeded but found nothing indexable. Almost always a scanned PDF.

**The server takes several seconds to start.**
Expected. `build_vectorstore.py` instantiates the embedding model at import time.
The first run ever also downloads ~400 MB from Hugging Face; later runs use the
cache. To eliminate the delay, move the model construction inside the function
behind a module-level cache.

**`ModuleNotFoundError: No module named 'matplotlib'` / `'svgpath2mpl'`.**
You're running Path B, whose two dependencies aren't in the manifests. Install
them: `uv add matplotlib svgpath2mpl`.

**I can't find the generated file.**
Read the returned path literally. Because `OUTPUT_DIR` is `"../outputs"`, the file
usually lands one level *above* the repo. See
[Known Limitations](#9-known-limitations).

**Slides overlap or text overflows.**
A known gap: Path A does not run the overlap checker. Regenerate with a style
string that requests fewer, larger bullets, inspect with
`scripts/ppt_build/preview.py`, and consider implementing improvement #2 above.

**Can it edit an existing deck?**
No. Every call is a fresh generation. Iterate with new `output_name` values.

**Can I use a different LLM?**
Yes, with a small change. `QWEN_MODEL` in [scripts/utils.py](scripts/utils.py)
selects the model, and the clients use the OpenAI SDK against DashScope's
compatible endpoint — swap `base_url` and the key for any OpenAI-compatible
provider. Keep `response_format={"type": "json_object"}` support in mind, since
both prompts depend on structured JSON output.

**Does it work on English PDFs?**
Partially. The pipeline runs, but the embedding model is Chinese-specific and both
system prompts are written in Chinese. For solid English support, swap the
embedding model (e.g. `all-MiniLM-L6-v2` or a multilingual model), translate the
prompts in [scripts/references/system_prompts.py](scripts/references/system_prompts.py),
and plumb `language` through `mcp_server.py`.
