"""多模态 PDF 解析节点 (parser_version 2.0)。

在保持 LangGraph 节点契约不变的前提下，将原基础提取器升级为结构化、
多模态文档解析模块。节点契约（对上下游节点向后兼容）：

    输入 : state["pdf_path"]
    输出 : state["chunks"]       -> List[str]                （父块文本，契约同旧版）
           state["elements"]     -> List[dict]               （统一元素结构，字段扩展）
           state["vector_docs"]  -> List[{id, type, content, embedding, metadata}]
           state["error"]        -> str                      （文档级致命错误）
    错误 : 文档级错误写入 state["error"]；页面/元素级错误降级为 warning，不终止全文。

新增（附加字段，均向后兼容）：
    state["relations"]      -> List[dict]  有类型、有方向、带置信度和证据的关系表
    state["label_index"]    -> dict        "图2" / "Table 1" / "式(3)" -> 元素 ID
    state["page_metadata"]  -> dict        page_num -> {width,height,rotation,layout}
    state["warnings"]       -> List[dict]  分级告警
    state["parser_version"] -> str
    state["text_parents"]   -> List[dict]  父块（语义分块产物，供检索时返回上下文）
    state["text_children"]  -> List[dict]  子块（供建立向量/BM25 索引）
    state["chunk_strategy"] -> str         实际生效的切分策略（含降级结果）

切分策略：父块用语义分块（SemanticChunker），子块在父块内递归字符切分；
依赖缺失或文本过长时自动降级为递归/定长字符切分，仅写 warning（见 scripts/chunking.py）。

OCR、数学 OCR 与视觉模型均为可选能力，默认关闭；缺失时写入 warning 并降级，
绝不因此终止基础解析（见 spec §6.3 / §26.4）。
"""

import base64
import copy
import re
from typing import Any, Dict, List, Optional

import fitz  # PyMuPDF

from .chunking import ChunkResult, build_parent_child_chunks
from .utils import PPTState

PARSER_VERSION = "2.0"

# ----------------------------------------------------------------------------
# 正则与常量
# ----------------------------------------------------------------------------

# 数学符号（用于公式候选评分，非唯一判据）
MATH_SYMBOLS = re.compile(
    r'[∀-⋿■-◿]|∑|∫|∂|√|∞|π|θ|λ|μ|σ|τ|φ|ψ|ω|Γ|Δ|Θ|Λ|Ξ|Π|Σ|Φ|Ψ|Ω'
)
MATH_OPERATORS = re.compile(r"[=+\-*/<>≤≥≈≠±×÷]")

# 精确数学字体关键词（避免 "mt"/"cm" 这类过宽匹配，见 spec §9.2）
MATH_FONT_KEYWORDS = (
    "cambria math", "symbol", "cmsy", "cmmi", "cmex", "cmr",
    "stix", "asana math", "latin modern math", "mathjax", "xits",
)

# 图题 / 表题 / 公式编号（见 spec §13.1）
FIGURE_CAPTION_PATTERN = re.compile(
    r"^\s*(图|Figure|Fig\.?)\s*([0-9IVXivx一二三四五六七八九十.\-]+)[\s:：.\-]*(.*)$",
    re.IGNORECASE,
)
TABLE_CAPTION_PATTERN = re.compile(
    r"^\s*(表|Table)\s*([0-9IVXivx一二三四五六七八九十.\-]+)[\s:：.\-]*(.*)$",
    re.IGNORECASE,
)
EQUATION_NUMBER_PATTERN = re.compile(
    r"^\s*[\(（]\s*([0-9]+(?:[.\-][0-9]+)*)\s*[\)）]\s*$"
)

# 正文显式引用（见 spec §15.1）
REFERENCE_PATTERNS = {
    "figure": re.compile(r"(?:图|Figure|Fig\.?)\s*([0-9IVXivx一二三四五六七八九十.\-]+)", re.IGNORECASE),
    "table": re.compile(r"(?:表|Table)\s*([0-9IVXivx一二三四五六七八九十.\-]+)", re.IGNORECASE),
    "equation": re.compile(
        r"(?:式|公式|Equation|Eq\.?)\s*[\(（]?([0-9]+(?:[.\-][0-9]+)*)[\)）]?", re.IGNORECASE
    ),
}

# 章节编号样式，用于辅助标题识别
HEADING_NUMBER_PATTERN = re.compile(
    r"^\s*(?:\d+(?:\.\d+)*\.?\s+|第[一二三四五六七八九十]+[章节]|Abstract|摘要|引言|结论|参考文献)",
    re.IGNORECASE,
)

# 默认解析配置（见 spec §19）。可选识别器默认关闭。
DEFAULT_PARSER_CONFIG: Dict[str, Any] = {
    "text": {"extract_spans": True, "detect_headings": True, "detect_columns": False},
    "image": {
        "extract_base64": True, "storage_mode": "base64", "run_ocr": False,
        "run_visual_description": False, "min_width": 16, "min_height": 16,
    },
    "table": {"enabled": True, "detect_borderless": False, "run_ocr": False},
    "formula": {"enabled": True, "candidate_threshold": 3.5, "run_math_ocr": False},
    "vector": {"enabled": True, "cluster_drawings": True, "min_cluster_size": 3},
    "ocr": {"enabled": False, "dpi": 300, "min_text_chars": 20, "image_coverage_threshold": 0.75},
    "relations": {
        "explicit_reference": True, "caption_matching": True, "spatial": True,
        "semantic": False, "semantic_threshold": 0.78,
    },
    # 切分：父子块 + 语义分块（见 scripts/chunking.py）。
    # 保留 chunk_size/overlap 键，作为语义分块不可用时的降级参数。
    "chunking": {
        "mode": "parent_child_semantic",
        "parent_chunk_size": 1000, "parent_chunk_overlap": 100,
        "child_chunk_size": 200, "child_chunk_overlap": 20,
        "semantic": {
            "enabled": True, "breakpoint_threshold_type": "percentile",
            "breakpoint_threshold_amount": 90, "buffer_size": 1,
            "min_chunk_size": 200, "max_text_chars": 120_000,
        },
        "chunk_size": 500, "overlap": 50,
        "target_chars": 800, "max_chars": 1200, "overlap_chars": 100,
    },
}


# ============================================================================
# 主入口
# ============================================================================
def parse_pdf(state: PPTState) -> PPTState:
    """PDF 解析节点。契约与错误约定见模块 docstring。"""
    pdf_path = state.get("pdf_path")
    if not pdf_path:
        state["error"] = "缺少 pdf_path"
        return state

    _initialize_output(state)
    config = _get_parser_config(state)

    all_elements: List[Dict[str, Any]] = []
    page_texts: List[str] = []

    try:
        # 上下文管理器保证异常时也释放文档资源（见 spec §20.2）
        with fitz.open(pdf_path) as doc:
            document_context = _analyze_document_context(doc)

            for page_num, page in enumerate(doc, start=1):
                try:
                    page_result = _parse_page(doc, page, page_num, config, document_context)
                    all_elements.extend(page_result["elements"])
                    page_texts.append(page_result["page_text"])
                    state["page_metadata"][page_num] = page_result["page_metadata"]
                    state["warnings"].extend(page_result["warnings"])
                except Exception as e:  # 页面级错误：降级并继续
                    state["warnings"].append({
                        "code": "PAGE_PARSE_FAILED", "message": str(e),
                        "page": page_num, "element_id": None,
                        "exception_type": type(e).__name__,
                    })
    except Exception as e:  # 文档级错误：写入 state["error"]（见 spec §20.1）
        state["error"] = f"PDF解析失败: {str(e)}"
        return state

    # ---- 后处理：关系、切块、向量文档 ----
    relations: List[Dict[str, Any]] = []
    label_index: Dict[str, str] = {}
    try:
        label_index = _detect_labels_and_captions(all_elements, relations, config)
        _build_cross_references(all_elements, relations, label_index, config)
        _build_spatial_relations(all_elements, relations, config)
        _mirror_relations_to_elements(all_elements, relations)
    except Exception as e:
        state["warnings"].append({
            "code": "RELATION_BUILD_FAILED", "message": str(e),
            "page": None, "element_id": None, "exception_type": type(e).__name__,
        })

    # 全文切块：父子块 + 语义分块。state["chunks"] 仍为 List[str]（父块文本），
    # 与旧契约完全一致；父子块明细额外写入 text_parents / text_children。
    chunk_result = _build_text_chunks("".join(page_texts), config)
    state["chunks"] = chunk_result.parent_texts
    state["text_parents"] = chunk_result.parents
    state["text_children"] = chunk_result.children
    state["chunk_strategy"] = chunk_result.strategy
    state["warnings"].extend(chunk_result.warnings)
    state["elements"] = all_elements
    state["relations"] = relations
    state["label_index"] = label_index
    state["vector_docs"] = build_vector_documents(all_elements, relations)

    _finalize_state(state)
    return state


# ============================================================================
# 初始化 / 配置 / 文档上下文
# ============================================================================
def _initialize_output(state: PPTState) -> None:
    """初始化附加输出字段，避免下游读取到缺失键。"""
    state.setdefault("warnings", [])
    state.setdefault("page_metadata", {})
    state["parser_version"] = PARSER_VERSION
    # 不覆盖已存在的 error（可能来自上游）；本节点仅在真正失败时写入。


def _get_parser_config(state: PPTState) -> Dict[str, Any]:
    """配置优先级：state 中的调用配置 > 默认配置（见 spec §19）。"""
    config = copy.deepcopy(DEFAULT_PARSER_CONFIG)
    override = state.get("parser_config")
    if isinstance(override, dict):
        _deep_merge(config, override)
    return config


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> None:
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _deep_merge(base[k], v)
        else:
            base[k] = v


def _analyze_document_context(doc: "fitz.Document") -> Dict[str, Any]:
    """统计全文正文常用字号，用于标题识别（见 spec §5.3）。"""
    sizes: List[float] = []
    sample_pages = min(len(doc), 10)  # 采样前若干页即可，避免大文档开销
    for i in range(sample_pages):
        try:
            for block in doc[i].get_text("dict").get("blocks", []):
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        if span.get("text", "").strip():
                            sizes.append(round(span.get("size", 0), 1))
        except Exception:
            continue
    body_size = _median(sizes) if sizes else 12.0
    return {"body_size": body_size}


# ============================================================================
# 页面级解析
# ============================================================================
def _parse_page(doc, page, page_num, config, document_context) -> Dict[str, Any]:
    counters: Dict[str, int] = {}
    warnings: List[Dict[str, Any]] = []
    elements: List[Dict[str, Any]] = []
    page_text = page.get_text()  # 保留全文，用于固定字符切块

    # 各提取器相互隔离：单类失败仅告警，不影响其它类别（见 spec §20.1 元素级）
    for name, fn in (
        ("text", _extract_text_elements),
        ("image", _extract_image_elements),
        ("table", _extract_table_elements),
        ("formula", _extract_formula_elements),
        ("vector", _extract_vector_elements),
    ):
        try:
            elements.extend(fn(doc, page, page_num, config, document_context, counters))
        except Exception as e:
            warnings.append({
                "code": f"{name.upper()}_EXTRACTION_FAILED", "message": str(e),
                "page": page_num, "element_id": None, "exception_type": type(e).__name__,
            })

    # 可选 OCR：默认关闭；开启但依赖缺失时降级为 warning（见 spec §6.3）
    if _should_run_ocr(page, elements, config):
        warnings.append({
            "code": "OCR_NOT_AVAILABLE",
            "message": "疑似扫描页，但 OCR 未启用或依赖缺失，已使用文本层降级处理。",
            "page": page_num, "element_id": None, "exception_type": None,
        })

    page_rect = page.rect
    return {
        "elements": elements,
        "page_text": page_text,
        "page_metadata": {
            "width": page_rect.width, "height": page_rect.height,
            "rotation": page.rotation, "layout": "single_column",
        },
        "warnings": warnings,
    }


# ============================================================================
# 文本提取（见 spec §5）
# ============================================================================
def _extract_text_elements(doc, page, page_num, config, document_context, counters):
    if not config["text"]["extract_spans"]:
        return []
    result = []
    text_dict = page.get_text("dict", sort=True)  # sort=True 提供基础阅读顺序
    page_rect = page.rect

    for block in text_dict.get("blocks", []):
        if block.get("type") != 0 or "lines" not in block:
            continue

        spans, lines = [], []
        for line in block["lines"]:
            current = []
            for span in line.get("spans", []):
                text = span.get("text", "")
                if not text:
                    continue
                current.append(text)
                spans.append({
                    "text": text, "font": span.get("font"), "size": span.get("size"),
                    "flags": span.get("flags"), "color": span.get("color"),
                    "origin": span.get("origin"), "bbox": list(span.get("bbox", [])),
                })
            line_text = "".join(current).strip()
            if line_text:
                lines.append(line_text)

        content = "\n".join(lines).strip()
        if not content:
            continue

        bbox = fitz.Rect(block["bbox"])
        element_type, extra_meta = _classify_text_element(
            content, spans, bbox, page_rect, document_context, config
        )
        result.append(_make_element(
            page_num, element_type, counters, bbox=list(block["bbox"]),
            content=content, source="pdf_text", confidence=1.0,
            metadata={"spans": spans, "line_count": len(lines), **extra_meta},
        ))
    return result


def _classify_text_element(content, spans, bbox, page_rect, document_context, config):
    """基于评分与规则将文本块分类（见 spec §5.3 / §13）。返回 (type, extra_metadata)。"""
    # 1) 公式编号：整块仅为括号数字
    if EQUATION_NUMBER_PATTERN.match(content):
        m = EQUATION_NUMBER_PATTERN.match(content)
        return "equation_number", {"label_number": m.group(1)}

    # 2) 图题 / 表题
    fig = FIGURE_CAPTION_PATTERN.match(content)
    if fig:
        return "caption", {
            "caption_type": "figure",
            "label": f"{_norm_prefix(fig.group(1))}{fig.group(2)}",
            "label_number": fig.group(2), "language": _guess_lang(content),
        }
    tab = TABLE_CAPTION_PATTERN.match(content)
    if tab:
        return "caption", {
            "caption_type": "table",
            "label": f"{_norm_prefix(tab.group(1))}{tab.group(2)}",
            "label_number": tab.group(2), "language": _guess_lang(content),
        }

    # 3) 页眉 / 页脚 / 页码（位置带 + 短文本）
    ph = page_rect.height
    top_band = bbox.y1 < ph * 0.08
    bottom_band = bbox.y0 > ph * 0.92
    if (top_band or bottom_band) and len(content) <= 80:
        if re.fullmatch(r"[\s\-—–]*\d+[\s\-—–]*", content):
            return "page_number", {}
        return ("header" if top_band else "footer"), {}

    # 4) 标题评分（见 spec §5.3）
    if config["text"]["detect_headings"]:
        body = document_context.get("body_size", 12.0)
        max_size = max((s.get("size", 0) for s in spans), default=0)
        is_bold = any((s.get("flags", 0) & 2 ** 4) for s in spans)  # flag bit 4 = bold
        score = 0
        if max_size >= body * 1.15:
            score += 2
        if is_bold:
            score += 1
        if HEADING_NUMBER_PATTERN.match(content):
            score += 2
        if len(content) <= 40 and "\n" not in content:
            score += 1
        if bbox.y0 < ph * 0.2:
            score += 0.5
        if score >= 3:
            return "heading", {"heading_size": max_size}

    return "text", {}


# ============================================================================
# 图片提取（见 spec §7）
# ============================================================================
def _extract_image_elements(doc, page, page_num, config, document_context, counters):
    result = []
    min_w, min_h = config["image"]["min_width"], config["image"]["min_height"]

    for img_index, img_info in enumerate(page.get_images(full=True)):
        xref = img_info[0]
        try:
            base_image = doc.extract_image(xref)
        except Exception:
            continue
        image_bytes = base_image["image"]
        image_ext = base_image["ext"]
        width = base_image.get("width")
        height = base_image.get("height")

        # 区分资源(asset_id)与页面实例(id)；一个 XREF 可多次出现（见 spec §7.2）
        try:
            rects = page.get_image_rects(xref)
        except Exception:
            rects = []
        if not rects:
            try:
                rects = [page.get_image_bbox(img_info)]
            except Exception:
                rects = [fitz.Rect(0, 0, 0, 0)]

        for occ, rect in enumerate(rects):
            bbox = fitz.Rect(rect) if rect else fitz.Rect(0, 0, 0, 0)
            is_decorative = (
                (width or 0) < min_w or (height or 0) < min_h
                or bbox.width < min_w or bbox.height < min_h
            )
            metadata = {
                "asset_id": f"xref_{xref}", "width": width, "height": height,
                "colorspace": base_image.get("colorspace"), "ext": image_ext,
                "byte_size": len(image_bytes),
                # OCR / 视觉描述为可选能力，默认未运行
                "ocr_text": None, "visual_type": "unknown",
                "visual_description": None, "vision_confidence": None,
            }
            if is_decorative:
                # 不删除，标记为装饰并排除向量索引（见 spec §7.4）
                metadata["is_decorative"] = True
                metadata["exclude_from_vector_index"] = True

            raw_data = None
            if config["image"]["extract_base64"] and config["image"]["storage_mode"] == "base64":
                raw_data = base64.b64encode(image_bytes).decode("utf-8")

            elem = _make_element(
                page_num, "image", counters,
                bbox=[bbox.x0, bbox.y0, bbox.x1, bbox.y1],
                content=f"图片({image_ext}, {width}x{height})",  # 语义描述留待视觉模型补充
                raw_data=raw_data, source="embedded_image", confidence=0.95,
                context=get_surrounding_text(page, bbox, radius=50),
                metadata=metadata,
            )
            elem["asset_id"] = metadata["asset_id"]
            # id 追加实例序号：p{page}_image_{idx:03d}_{occ:02d}（见 spec §12.1）
            elem["id"] = f"p{page_num}_image_{img_index:03d}_{occ:02d}"
            result.append(elem)
    return result


# ============================================================================
# 表格提取（见 spec §8）
# ============================================================================
def _extract_table_elements(doc, page, page_num, config, document_context, counters):
    if not config["table"]["enabled"]:
        return []
    result = []
    try:
        table_finder = page.find_tables()
    except AttributeError:
        # 旧版 PyMuPDF 不支持 find_tables，降级跳过（见 spec §26.4）
        return []

    tables = getattr(table_finder, "tables", table_finder)
    for tab_idx, table in enumerate(tables):
        try:
            data = table.extract()  # 单元格级二维数组（见 spec §8.2）
        except Exception:
            data = []
        data = [[_normalize_cell_text(c) for c in row] for row in data]

        markdown = _table_to_markdown(data)
        bbox = fitz.Rect(table.bbox)
        rows = len(data)
        cols = max((len(r) for r in data), default=0)

        result.append(_make_element(
            page_num, "table", counters,
            bbox=[bbox.x0, bbox.y0, bbox.x1, bbox.y1],
            content=markdown, source="pymupdf_table", confidence=0.9,
            context=get_surrounding_text(page, bbox, radius=50),
            metadata={"rows": rows, "cols": cols, "data": data, "header_rows": 1 if rows > 1 else 0},
        ))
    return result


def _table_to_markdown(data: List[List[str]]) -> str:
    if not data:
        return ""
    rows = ["| " + " | ".join(r) + " |" for r in data]
    if len(rows) > 1:
        sep = "| " + " | ".join(["---"] * len(data[0])) + " |"
        return "\n".join([rows[0], sep] + rows[1:])
    return "\n".join(rows)


def _normalize_cell_text(cell) -> str:
    if cell is None:
        return ""
    return re.sub(r"\s+", " ", str(cell)).strip()


# ============================================================================
# 公式提取（见 spec §9）
# ============================================================================
def _extract_formula_elements(doc, page, page_num, config, document_context, counters):
    if not config["formula"]["enabled"]:
        return []
    result = []
    threshold = config["formula"]["candidate_threshold"]
    page_width = page.rect.width

    # 以文本行为最小候选：合并同一行的多个 span，再评分（见 spec §9.3）
    for block in page.get_text("dict").get("blocks", []):
        if "lines" not in block:
            continue
        for line in block["lines"]:
            line_spans = line.get("spans", [])
            text = "".join(s.get("text", "") for s in line_spans).strip()
            if not text:
                continue
            score = _calculate_formula_score(text, line_spans, fitz.Rect(line["bbox"]), page_width)
            if score < threshold:
                continue

            lbbox = fitz.Rect(line["bbox"])
            result.append(_make_element(
                page_num, "formula", counters,
                bbox=[lbbox.x0, lbbox.y0, lbbox.x1, lbbox.y1],
                # 明确区分原始文本与 LaTeX：未转换前不冒充标准 LaTeX（见 spec §9.6）
                content=text, source="pdf_text", confidence=min(1.0, score / 6.0),
                context=get_surrounding_text(page, lbbox, radius=50),
                metadata={
                    "latex": None, "latex_status": "raw_text",
                    "formula_score": round(score, 2),
                    "fonts": sorted({s.get("font", "") for s in line_spans}),
                },
            ))
    return result


def _calculate_formula_score(text, spans, bbox, page_width) -> float:
    score = 0.0
    if MATH_SYMBOLS.search(text):
        score += 2.0
    if MATH_OPERATORS.search(text):
        score += 1.0
    if "=" in text:
        score += 1.0
    if _has_math_font(spans):
        score += 3.0
    if _has_super_or_subscript_layout(spans):
        score += 1.5
    if _is_centered_block(bbox, page_width):
        score += 0.5
    if _looks_like_bullet_or_decoration(text):
        score -= 3.0
    return score


def _has_math_font(spans) -> bool:
    for s in spans:
        font = (s.get("font") or "").lower()
        if any(kw in font for kw in MATH_FONT_KEYWORDS):
            return True
    return False


def _has_super_or_subscript_layout(spans) -> bool:
    """同一行内出现明显字号差异，粗略提示上下标结构（见 spec §9.4）。"""
    sizes = [round(s.get("size", 0), 1) for s in spans if s.get("text", "").strip()]
    return len(sizes) >= 2 and (max(sizes) - min(sizes)) >= 1.5


def _is_centered_block(bbox, page_width) -> bool:
    center = (bbox.x0 + bbox.x1) / 2
    return abs(center - page_width / 2) < page_width * 0.12


def _looks_like_bullet_or_decoration(text) -> bool:
    stripped = text.strip()
    if len(stripped) <= 2:
        return True
    return bool(re.match(r"^[•·▪◦‣\-–—*]\s", stripped))


# ============================================================================
# 矢量图 / 流程图 / 图表（见 spec §10）
# ============================================================================
def _extract_vector_elements(doc, page, page_num, config, document_context, counters):
    if not config["vector"]["enabled"] or not config["vector"]["cluster_drawings"]:
        return []
    try:
        drawings = page.get_drawings()
    except Exception:
        return []
    if not drawings:
        return []

    # 将绘图对象按空间邻近聚类，避免每条线生成一个高层元素（见 spec §10.2）
    rects = []
    for d in drawings:
        r = d.get("rect")
        if r is not None and not fitz.Rect(r).is_empty:
            rects.append(fitz.Rect(r))
    if not rects:
        return []

    clusters = _cluster_rects(rects, gap=20.0)
    result = []
    min_size = config["vector"]["min_cluster_size"]
    for cluster in clusters:
        if len(cluster) < min_size:
            continue  # 过小的绘图簇视为装饰/边框，跳过
        bbox = cluster[0]
        for r in cluster[1:]:
            bbox = bbox | r  # 并集
        result.append(_make_element(
            page_num, "vector_graphic", counters,
            bbox=[bbox.x0, bbox.y0, bbox.x1, bbox.y1],
            content="矢量图形（由 PDF 绘图命令生成，可能为流程图/图表/结构图）。",
            source="pdf_drawing", confidence=0.5,
            context=get_surrounding_text(page, bbox, radius=50),
            metadata={
                "visual_type": "unknown", "drawing_count": len(cluster),
                "visual_description": None,  # 留待视觉模型补充
            },
        ))
    return result


def _cluster_rects(rects: List["fitz.Rect"], gap: float) -> List[List["fitz.Rect"]]:
    """基于边界框距离的简单连通聚类（并查集思路的朴素实现）。"""
    n = len(rects)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        parent[find(a)] = find(b)

    for i in range(n):
        for j in range(i + 1, n):
            if _bbox_distance(rects[i], rects[j]) <= gap:
                union(i, j)

    groups: Dict[int, List["fitz.Rect"]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(rects[i])
    return list(groups.values())


# ============================================================================
# 上下文文本（见 spec §11）
# ============================================================================
def get_surrounding_text(page, bbox, radius: float = 50, exclude_bbox=None) -> str:
    """获取 bbox 向四周扩展 radius 后区域内的文本。

    修正原实现 `bbox + (r, r, r, r)`（会整体平移矩形）为真正的向四周扩展，
    并裁剪到页面范围内（见 spec §11.2）。
    """
    if bbox is None or bbox.is_empty:
        return ""
    expanded = fitz.Rect(bbox.x0 - radius, bbox.y0 - radius, bbox.x1 + radius, bbox.y1 + radius)
    expanded = expanded & page.rect
    if expanded.is_empty:
        return ""

    words = page.get_text("words", clip=expanded)
    filtered = []
    for word in words:
        if exclude_bbox is not None:
            wr = fitz.Rect(word[0], word[1], word[2], word[3])
            if not (wr & exclude_bbox).is_empty:
                continue
        filtered.append(word)
    filtered.sort(key=lambda w: (round(w[1], 1), w[0]))  # y 优先，再 x
    return " ".join(w[4] for w in filtered)


# ============================================================================
# 标题 / 图题 / 编号检测 + 交叉引用（见 spec §13-16）
# ============================================================================
def _detect_labels_and_captions(elements, relations, config) -> Dict[str, str]:
    """建立图题/表题与图/表的关系、公式编号与公式的关系，并返回 label_index。"""
    label_index: Dict[str, str] = {}
    norm_index: Dict[str, str] = {}  # 内部规范键 (kind, number) -> 元素 id
    if not config["relations"]["caption_matching"]:
        return label_index

    by_page: Dict[int, List[dict]] = {}
    for e in elements:
        by_page.setdefault(e["page"], []).append(e)

    for page, elems in by_page.items():
        captions = [e for e in elems if e["type"] == "caption"]
        images = [e for e in elems if e["type"] == "image"]
        tables = [e for e in elems if e["type"] == "table"]
        eq_numbers = [e for e in elems if e["type"] == "equation_number"]
        formulas = [e for e in elems if e["type"] == "formula"]

        # 图题在图片下方；表题在表格上方（见 spec §13.3）
        for cap in captions:
            ctype = cap["metadata"].get("caption_type")
            targets = images if ctype == "figure" else tables
            best = _match_caption_to_target(cap, targets, below=(ctype == "figure"))
            if best is None:
                continue
            _add_relation(relations, cap["id"], best["id"], "caption_of", 0.9,
                          evidence=cap["content"][:40], method="caption_geometry")
            label = cap["metadata"].get("label")
            if label:
                label_index[label] = best["id"]
                kind = "figure" if ctype == "figure" else "table"
                norm_index[_norm_key(kind, cap["metadata"].get("label_number", ""))] = best["id"]

        # 公式编号在公式右侧（见 spec §13.3）
        for num in eq_numbers:
            best = _match_equation_number(num, formulas)
            if best is None:
                continue
            _add_relation(relations, num["id"], best["id"], "equation_number_of", 0.9,
                          evidence=num["content"], method="equation_geometry")
            number = num["metadata"].get("label_number", "")
            if number:
                label_index[f"({number})"] = best["id"]
                norm_index[_norm_key("equation", number)] = best["id"]

    # 供 _build_cross_references 使用
    _detect_labels_and_captions._norm_index = norm_index  # type: ignore[attr-defined]
    return label_index


def _match_caption_to_target(caption, targets, below: bool):
    """在同页寻找与图题/表题最匹配的图/表：方向正确、水平重叠高、垂直距离最近。"""
    cbox = fitz.Rect(caption["bbox"]) if caption["bbox"] else None
    if cbox is None:
        return None
    best, best_gap = None, float("inf")
    for t in targets:
        if not t["bbox"]:
            continue
        tbox = fitz.Rect(t["bbox"])
        if _horizontal_overlap_ratio(cbox, tbox) < 0.3:
            continue
        if below:  # 图题应在图片下方 -> caption.y0 >= image.y1
            gap = cbox.y0 - tbox.y1
        else:      # 表题应在表格上方 -> table.y0 >= caption.y1
            gap = tbox.y0 - cbox.y1
        if gap < -5 or gap > 120:  # 允许少量重叠容差，超出阈值视为不相关
            continue
        if gap < best_gap:
            best, best_gap = t, gap
    return best


def _match_equation_number(number_elem, formulas):
    nbox = fitz.Rect(number_elem["bbox"]) if number_elem["bbox"] else None
    if nbox is None:
        return None
    best, best_dist = None, float("inf")
    ncy = (nbox.y0 + nbox.y1) / 2
    for f in formulas:
        if not f["bbox"]:
            continue
        fbox = fitz.Rect(f["bbox"])
        fcy = (fbox.y0 + fbox.y1) / 2
        if abs(ncy - fcy) > 15:            # 纵向中心接近
            continue
        if nbox.x0 < fbox.x1 - 5:          # 编号应在公式右侧
            continue
        dist = nbox.x0 - fbox.x1
        if dist < best_dist:
            best, best_dist = f, dist
    return best


def _build_cross_references(elements, relations, label_index, config):
    """正文显式引用（"如图2所示"）优先级最高（见 spec §15.3）。"""
    if not config["relations"]["explicit_reference"]:
        return
    norm_index = getattr(_detect_labels_and_captions, "_norm_index", {})

    for e in elements:
        # 仅扫描正文与标题：图题的链接职责由 caption_of 承担，不应再产生
        # 指向自身目标的 references（见 spec §15 正文显式引用）。
        if e["type"] not in ("text", "heading"):
            continue
        content = e["content"]
        for kind, pattern in REFERENCE_PATTERNS.items():
            for m in pattern.finditer(content):
                number = m.group(1)
                target_id = norm_index.get(_norm_key(kind, number))
                if not target_id or target_id == e["id"]:
                    continue
                _add_relation(
                    relations, e["id"], target_id, "references", 0.9,
                    evidence=m.group(0), method="explicit_label",
                    reference_label=m.group(0).strip(),
                )


def _build_spatial_relations(elements, relations, config):
    """同页近邻的空间关系（仅表示布局，不等价于语义引用，见 spec §16）。

    仅在同页内做两两比较，避免全局 O(n²)（见 spec §21.2）。
    """
    if not config["relations"]["spatial"]:
        return
    by_page: Dict[int, List[dict]] = {}
    for e in elements:
        if e["bbox"]:
            by_page.setdefault(e["page"], []).append(e)

    for elems in by_page.values():
        for i in range(len(elems)):
            for j in range(i + 1, len(elems)):
                a, b = elems[i], elems[j]
                ra, rb = fitz.Rect(a["bbox"]), fitz.Rect(b["bbox"])
                if _bbox_distance(ra, rb) < 60:
                    _add_relation(relations, a["id"], b["id"], "near", 0.4,
                                  method="spatial", reverse="near")


def _mirror_relations_to_elements(elements, relations):
    """将关系镜像回元素并派生 related_ids（related_ids 不再是主要语义来源，见 spec §14.4）。"""
    by_id = {e["id"]: e for e in elements}
    for e in elements:
        e.setdefault("relations", [])
    for rel in relations:
        src = by_id.get(rel["source_id"])
        if src is not None:
            src["relations"].append({
                "target_id": rel["target_id"], "type": rel["relation"],
                "confidence": rel["confidence"],
            })
    for e in elements:
        e["related_ids"] = sorted({r["target_id"] for r in e["relations"]})


# ============================================================================
# 关系表工具（见 spec §14）
# ============================================================================
_REVERSE_RELATION = {
    "caption_of": "has_caption", "has_caption": "caption_of",
    "equation_number_of": "has_equation_number", "has_equation_number": "equation_number_of",
    "references": "referenced_by", "referenced_by": "references",
    "contains": "inside", "inside": "contains",
    "near": "near",
}


def _add_relation(relations, source_id, target_id, relation, confidence,
                  evidence="", method="", reference_label=None, reverse=None):
    """追加一条关系，并自动建立反向关系（见 spec §14.3）。id 为确定性递增，避免随机。"""
    idx = len(relations) + 1
    metadata = {"method": method}
    if reference_label:
        metadata["reference_label"] = reference_label
    relations.append({
        "id": f"rel_{idx:06d}", "source_id": source_id, "target_id": target_id,
        "relation": relation, "confidence": confidence, "evidence": evidence,
        "metadata": metadata,
    })
    rev = reverse or _REVERSE_RELATION.get(relation)
    if rev:
        ridx = len(relations) + 1
        relations.append({
            "id": f"rel_{ridx:06d}", "source_id": target_id, "target_id": source_id,
            "relation": rev, "confidence": confidence, "evidence": evidence,
            "metadata": {"method": method, "derived": True},
        })


# ============================================================================
# 几何工具（见 spec §16）
# ============================================================================
def _bbox_distance(a, b) -> float:
    dx = max(a.x0 - b.x1, b.x0 - a.x1, 0)
    dy = max(a.y0 - b.y1, b.y0 - a.y1, 0)
    return (dx * dx + dy * dy) ** 0.5


def _horizontal_overlap_ratio(a, b) -> float:
    overlap = max(0.0, min(a.x1, b.x1) - max(a.x0, b.x0))
    return overlap / max(1.0, min(a.width, b.width))


# ============================================================================
# 文本切块：父子块 + 语义分块（见 scripts/chunking.py）
# ============================================================================
def _build_text_chunks(all_text: str, config) -> ChunkResult:
    """父子块 + 语义分块切分全文。

    父块由语义分块产生（语义相关句子聚为一块），子块在父块内递归字符切分。
    嵌入模型以工厂方式惰性传入：仅当真的要做语义分块时才加载模型，
    避免纯解析场景（如仅取 elements）也付出加载代价。
    """
    return build_parent_child_chunks(
        all_text,
        config=config.get("chunking"),
        embedding_model_factory=_get_chunking_embedding_model,
    )


def _get_chunking_embedding_model():
    """返回 bge-m3 嵌入（进程级单例），供语义分块复用。

    统一走 scripts/embeddings.get_embeddings()，与向量库写入、检索使用同一份
    向量口径，避免分块与检索用不同模型导致的向量空间不一致。
    """
    from .embeddings import get_embeddings

    return get_embeddings()


# ============================================================================
# 向量文档（见 spec §18）
# ============================================================================
def build_vector_documents(elements, relations=None) -> List[Dict[str, Any]]:
    """构建向量库文档列表。

    保持与 build_vectorstore 的契约：每个文档含 id / type / content / embedding / metadata，
    且 content 为有语义的文本。标记 exclude_from_vector_index 的元素被跳过（见 spec §18.3）。
    """
    relations = relations or []
    relation_map = _index_relations(relations)
    docs = []
    for elem in elements:
        metadata = elem.get("metadata", {})
        if metadata.get("exclude_from_vector_index"):
            continue
        content = _build_vector_content(elem)
        if not content.strip():
            continue
        docs.append({
            "id": elem["id"],
            "type": elem["type"],
            "content": content,
            "embedding": None,
            "metadata": {
                "page": elem["page"], "bbox": elem["bbox"],
                "source": elem.get("source"), "confidence": elem.get("confidence"),
                "context": elem.get("context", ""),
                "relations": relation_map.get(elem["id"], []),
                "related_ids": elem.get("related_ids", []),
                **{k: v for k, v in metadata.items() if k != "spans"},  # spans 太大，不入库
            },
        })
    return docs


def _build_vector_content(elem) -> str:
    """为不同类型元素生成有真实语义的向量内容（见 spec §18.2）。"""
    etype = elem["type"]
    meta = elem.get("metadata", {})
    if etype in ("text", "heading"):
        prefix = "标题：" if etype == "heading" else "正文："
        return f"{prefix}{elem['content']}"
    if etype == "image":
        label = meta.get("label", "")
        desc = meta.get("visual_description") or elem["content"]
        ocr = meta.get("ocr_text")
        parts = [f"{label}：{desc}" if label else desc]
        if ocr:
            parts.append(f"图片文字：{ocr}")
        if elem.get("context"):
            parts.append(f"上下文：{elem['context']}")
        return "\n".join(parts)
    if etype == "table":
        return f"表格：\n{elem['content']}\n上下文：{elem.get('context', '')}"
    if etype == "formula":
        latex = meta.get("latex")
        body = latex if latex else elem["content"]
        return f"公式：{body}\n上下文：{elem.get('context', '')}"
    if etype == "vector_graphic":
        return meta.get("visual_description") or elem["content"]
    if etype == "caption":
        return f"图表说明：{elem['content']}"
    # header/footer/page_number/equation_number 等默认不携带检索价值，返回原文
    return elem.get("content", "")


def _index_relations(relations) -> Dict[str, List[dict]]:
    index: Dict[str, List[dict]] = {}
    for rel in relations:
        index.setdefault(rel["source_id"], []).append({
            "target_id": rel["target_id"], "relation": rel["relation"],
            "confidence": rel["confidence"],
        })
    return index


# ============================================================================
# 元素构造 / 收尾
# ============================================================================
def _make_element(page, etype, counters, *, bbox, content, source, confidence,
                  raw_data=None, context="", metadata=None) -> Dict[str, Any]:
    """构造统一元素结构（见 spec §3.2），每种类型在同页内单独计数。"""
    idx = counters.get((page, etype), 0)
    counters[(page, etype)] = idx + 1
    return {
        "id": f"p{page}_{etype}_{idx:03d}",
        "type": etype,
        "page": page,
        "bbox": bbox,
        "content": content,
        "raw_data": raw_data,
        "context": context,
        "metadata": metadata or {},
        "relations": [],
        "confidence": confidence,
        "source": source,
    }


def _finalize_state(state: PPTState) -> None:
    """收尾：确保 error 字段存在且不误报（本节点未致命失败时保持原值/空）。"""
    if "error" not in state:
        state["error"] = ""


# ============================================================================
# 可选能力：扫描页判断（OCR 接口占位，见 spec §6.1）
# ============================================================================
def _should_run_ocr(page, text_elements, config) -> bool:
    """判断是否疑似扫描页。实际 OCR 为可选依赖，此处仅用于触发降级告警。"""
    if not config["ocr"]["enabled"]:
        # 即便未启用，也检测扫描页以便上层决定是否补充 OCR
        pass
    text = "\n".join(
        e["content"] for e in text_elements
        if e["type"] in {"text", "heading", "caption"}
    ).strip()
    return len(text) < config["ocr"]["min_text_chars"]


# ============================================================================
# 辅助：语言 / 前缀 / 规范键 / 中位数
# ============================================================================
def _guess_lang(text: str) -> str:
    return "zh" if re.search(r"[一-鿿]", text) else "en"


def _norm_prefix(raw: str) -> str:
    r = raw.strip().lower()
    if r.startswith(("图",)):
        return "图"
    if r.startswith(("表",)):
        return "表"
    if r.startswith(("fig",)):
        return "Figure "
    if r.startswith(("table",)):
        return "Table "
    return raw.strip() + " "


def _norm_key(kind: str, number: str) -> str:
    """引用/编号规范键：统一大小写与空白，处理罗马数字/子图后缀。"""
    num = number.strip().lower().replace(" ", "")
    num = re.sub(r"[（）()]", "", num)
    return f"{kind}:{num}"


def _median(values: List[float]) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    n = len(s)
    mid = n // 2
    return s[mid] if n % 2 else (s[mid - 1] + s[mid]) / 2
