"""
load_fewshot 节点
=================

解析 ``references/`` 目录下成对的 ``*.pptx`` 与同名 ``*.md`` 文件，构建一份
**few-shot 训练样本集**，供下游节点（如 ``generate_outline`` / ``generate_pptx``）
在生成 PPT 时对齐参考样例的风格与结构，从而提升成稿质量。

每个参考样本由两部分融合而成：

1. **Markdown 分析报告**（人工/离线预生成）：描述页面布局、页间逻辑、标题体系、
   分块内容、配色与渲染规范等——这是最具"可迁移性"的风格知识。我们只抽取其中
   紧凑的"风格摘要"章节（整体概览 / 页间逻辑 / 设计风格与渲染规范 / 布局分布），
   跳过冗长的逐页明细，以控制注入 LLM 的 token 预算。
2. **PPTX 真实文件**：作为 ground-truth，解析出客观的结构统计（页数、页面尺寸、
   每页文本框/图片/表格/图表数量、字号层级、配色等）。

设计约定（与项目其它节点保持一致）：

* 签名为 ``(state: PPTState) -> PPTState``，可直接作为 LangGraph 节点。
* **绝不设置** ``state["error"]``。few-shot 属于"增强"而非"必需"，任何参考文件
  缺失或损坏都应优雅降级为"无样本"，不能中断主流程。
* 纯本地解析，不依赖网络或 API Key，导入即可用。
"""

import os
import re
from typing import Any, Dict, List, Optional

from pptx import Presentation
from pptx.util import Emu

from .utils import PPTState, REFERENCES_DIR

# ---------------------------------------------------------------------------
# 预算与开关
# ---------------------------------------------------------------------------

# 单个样本注入提示时，其 markdown 风格摘要的最大字符数（超出则截断）。
_MAX_DIGEST_CHARS_PER_EXAMPLE = 2500
# 参与 few-shot 的样本数量上限（references 中样本较多时避免提示过长）。
_MAX_EXAMPLES = 3
# 从 markdown 中抽取的"风格摘要"章节标题（## 级），这些是可迁移的高价值内容；
# 逐页明细（## 四、逐页详细分析）体量大且样本特异，予以跳过。
_DIGEST_SECTION_KEYWORDS = ("整体概览", "页间内容逻辑", "设计风格与渲染规范")


# ---------------------------------------------------------------------------
# Markdown 解析
# ---------------------------------------------------------------------------

def _extract_markdown_digest(md_text: str) -> str:
    """从分析报告中抽取紧凑的"风格摘要"章节，拼接后返回。

    按 ``## `` 二级标题切分文档，仅保留标题命中
    :data:`_DIGEST_SECTION_KEYWORDS` 的章节；跳过逐页明细等冗长内容。
    若未命中任何目标章节（markdown 结构与预期不同），则回退为返回全文，
    以免"什么都抽不到"。
    """
    # 以行首的 "## " 作为分节锚点（保留分隔符，便于重建标题）。
    parts = re.split(r"(?m)^(?=##\s)", md_text)
    kept: List[str] = []
    for part in parts:
        header_line = part.lstrip().splitlines()[0] if part.strip() else ""
        if header_line.startswith("## ") and any(
            kw in header_line for kw in _DIGEST_SECTION_KEYWORDS
        ):
            kept.append(part.strip())

    digest = "\n\n".join(kept) if kept else md_text.strip()
    if len(digest) > _MAX_DIGEST_CHARS_PER_EXAMPLE:
        digest = digest[:_MAX_DIGEST_CHARS_PER_EXAMPLE].rstrip() + "\n…(已截断)"
    return digest


# ---------------------------------------------------------------------------
# PPTX 解析（ground-truth 结构统计）
# ---------------------------------------------------------------------------

def _emu_to_inches(value: Optional[int]) -> Optional[float]:
    """把 python-pptx 的 EMU 长度转成英寸，保留一位小数；None 安全。"""
    if value is None:
        return None
    return round(Emu(value).inches, 1)


def _profile_slide(slide) -> Dict[str, Any]:
    """统计单页的结构信息：各类形状计数、字号层级、文本预览。"""
    n_text = n_pic = n_table = n_chart = 0
    font_sizes: set = set()
    text_snippets: List[str] = []

    for shape in slide.shapes:
        if shape.has_text_frame:
            text = shape.text_frame.text.strip()
            if text:
                n_text += 1
                text_snippets.append(text[:60])
                for para in shape.text_frame.paragraphs:
                    for run in para.runs:
                        if run.font.size is not None:
                            font_sizes.add(round(run.font.size.pt, 1))
        # shape_type 在极少数畸形形状上可能抛异常，逐项 try 保证不中断整页。
        try:
            if shape.shape_type == 13:  # MSO_SHAPE_TYPE.PICTURE
                n_pic += 1
        except Exception:
            pass
        if getattr(shape, "has_table", False) and shape.has_table:
            n_table += 1
        if getattr(shape, "has_chart", False) and shape.has_chart:
            n_chart += 1

    return {
        "n_text_boxes": n_text,
        "n_pictures": n_pic,
        "n_tables": n_table,
        "n_charts": n_chart,
        "font_sizes": sorted(font_sizes, reverse=True),
        "text_preview": text_snippets[:3],
    }


def _profile_pptx(pptx_path: str) -> Optional[Dict[str, Any]]:
    """解析一个 pptx 文件，返回整体 + 逐页的结构画像；失败返回 None。"""
    try:
        prs = Presentation(pptx_path)
    except Exception as exc:  # 损坏文件不应中断 few-shot 加载
        print(f"[load_fewshot] 解析 PPTX 失败，跳过 {pptx_path}: {exc}")
        return None

    slides = [_profile_slide(s) for s in prs.slides]
    return {
        "n_slides": len(slides),
        "slide_width_in": _emu_to_inches(prs.slide_width),
        "slide_height_in": _emu_to_inches(prs.slide_height),
        "slides": slides,
    }


# ---------------------------------------------------------------------------
# 样本发现与配对
# ---------------------------------------------------------------------------

def _discover_reference_pairs(references_dir: str) -> List[Dict[str, str]]:
    """在 references 目录中寻找成对的 ``<name>.pptx`` 与 ``<name>.md``。

    仅返回两者都存在的配对；单独的 pptx 或 md 会被跳过（并打印提示）。
    """
    if not os.path.isdir(references_dir):
        print(f"[load_fewshot] 参考目录不存在，跳过 few-shot: {references_dir}")
        return []

    pptx_files = {
        os.path.splitext(f)[0]: os.path.join(references_dir, f)
        for f in os.listdir(references_dir)
        if f.lower().endswith(".pptx") and not f.startswith("~$")  # 排除 Office 临时锁文件
    }

    pairs: List[Dict[str, str]] = []
    for name, pptx_path in sorted(pptx_files.items()):
        md_path = os.path.join(references_dir, name + ".md")
        if os.path.isfile(md_path):
            pairs.append({"name": name, "pptx_path": pptx_path, "md_path": md_path})
        else:
            print(f"[load_fewshot] 缺少同名 markdown，跳过: {name}.pptx")

    return pairs


# ---------------------------------------------------------------------------
# few-shot 提示文本组装
# ---------------------------------------------------------------------------

def _summarize_pptx_profile(profile: Dict[str, Any]) -> str:
    """把结构画像压成几行客观统计，供 LLM 参考版式密度。"""
    slides = profile.get("slides", [])
    total = len(slides) or 1
    avg_text = sum(s["n_text_boxes"] for s in slides) / total
    slides_with_pic = sum(1 for s in slides if s["n_pictures"] > 0)
    slides_with_table = sum(1 for s in slides if s["n_tables"] > 0)
    slides_with_chart = sum(1 for s in slides if s["n_charts"] > 0)

    return (
        f"- 页数: {profile.get('n_slides')} | "
        f"页面尺寸: {profile.get('slide_width_in')}in × {profile.get('slide_height_in')}in\n"
        f"- 平均每页文本框: {avg_text:.1f} 个\n"
        f"- 含配图页: {slides_with_pic} 页 | 含表格页: {slides_with_table} 页 | "
        f"含图表页: {slides_with_chart} 页"
    )


def _build_few_shot_prompt(examples: List[Dict[str, Any]]) -> str:
    """把若干样本拼成一段可直接注入 LLM 的 few-shot 指导文本。"""
    if not examples:
        return ""

    blocks: List[str] = [
        "以下是若干高质量参考 PPT 的风格与结构分析，请在生成时对齐其"
        "叙事逻辑、版式密度与设计规范（内容仍以当前文档为准，勿照抄示例文字）：",
    ]
    for i, ex in enumerate(examples, 1):
        block = [f"\n【参考样本 {i}: {ex['name']}】"]
        stats = ex.get("pptx_stats_summary")
        if stats:
            block.append("结构统计（来自真实PPTX）:\n" + stats)
        digest = ex.get("markdown_digest")
        if digest:
            block.append("风格与逻辑摘要（来自分析报告）:\n" + digest)
        blocks.append("\n".join(block))

    return "\n".join(blocks)


# ---------------------------------------------------------------------------
# LangGraph 节点入口
# ---------------------------------------------------------------------------

def load_fewshot_examples(state: PPTState) -> PPTState:
    """加载参考样本，写入 ``state['few_shot_examples']`` 与 ``state['few_shot_prompt']``。

    该节点为"增强型"节点：无论参考是否可用，都不会设置 ``state['error']``，
    以保证即使 references 缺失/损坏，主生成流程仍可继续。
    """
    # 尊重上游已有的错误：直接透传，不做额外工作。
    if state.get("error"):
        return state

    references_dir = REFERENCES_DIR
    all_pairs = _discover_reference_pairs(references_dir)
    pairs = all_pairs[:_MAX_EXAMPLES]
    if len(all_pairs) > _MAX_EXAMPLES:
        dropped = [p["name"] for p in all_pairs[_MAX_EXAMPLES:]]
        print(
            f"[load_fewshot] 样本数超过上限 {_MAX_EXAMPLES}，"
            f"仅使用前 {_MAX_EXAMPLES} 个；已跳过: {dropped}"
        )

    examples: List[Dict[str, Any]] = []
    for pair in pairs:
        # 读取 markdown 摘要
        try:
            with open(pair["md_path"], "r", encoding="utf-8") as f:
                md_text = f.read()
            digest = _extract_markdown_digest(md_text)
        except Exception as exc:
            print(f"[load_fewshot] 读取 markdown 失败，跳过 {pair['name']}: {exc}")
            continue

        # 解析 pptx 结构（失败则仅保留 markdown 摘要，仍是有效样本）
        profile = _profile_pptx(pair["pptx_path"])
        stats_summary = _summarize_pptx_profile(profile) if profile else None

        examples.append(
            {
                "name": pair["name"],
                "markdown_digest": digest,
                "pptx_profile": profile,
                "pptx_stats_summary": stats_summary,
            }
        )

    state["few_shot_examples"] = examples
    state["few_shot_prompt"] = _build_few_shot_prompt(examples)

    print(f"[load_fewshot] 已加载 {len(examples)} 个 few-shot 参考样本。")
    return state
