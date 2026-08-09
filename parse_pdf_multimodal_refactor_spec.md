# `parse_pdf.py` 多模态 PDF 解析与交叉引用能力改造规格书

## 1. 文档目的

本文档用于指导 Claude Code 对项目中的 `parse_pdf.py` 进行系统性改造，使其从基础 PDF 内容提取器升级为结构化、多模态文档解析模块。

改造后应能够：

1. 稳定提取普通文本、图片、表格和公式；
2. 识别扫描页、矢量图、流程图、图表、图题、表题、公式编号、页眉、页脚和水印；
3. 为所有元素建立统一、稳定、可追踪的 ID；
4. 建立正文、图片、表格、公式、标题和说明文字之间的交叉引用；
5. 输出适合向量数据库、知识图谱、PPT 自动生成、文档重建和多模态问答的数据；
6. 保留原有 `state["chunks"]`、`state["elements"]` 和 `state["vector_docs"]`，尽量不破坏现有调用链。

本文档以当前 `parse_pdf.py` 的实际实现为基础，保持原分析中的技术判断、结构层级和修改方向，并将其扩展为可直接执行的工程规格。

---

## 2. 当前代码处理流程

当前 `parse_pdf(state: PPTState) -> PPTState` 的主要流程为：

1. 从 `state["pdf_path"]` 获取 PDF 路径；
2. 使用 PyMuPDF 打开 PDF；
3. 按页调用 `page.get_text()` 提取全文文本；
4. 调用 `page.get_images(full=True)` 和 `doc.extract_image(xref)` 提取嵌入图片；
5. 调用 `page.find_tables()` 提取表格并转换为 Markdown；
6. 调用 `page.get_text("dict")`，依据字体名称和数学符号正则识别公式候选；
7. 将全文按 500 字符、50 字符重叠进行切块；
8. 依据同页元素左上角坐标距离建立 `related_ids`；
9. 将元素转换为 `vector_docs`。

当前实现已经具备基础框架，但仍存在关键限制：

- 普通正文未进入 `all_elements`；
- 图片仅保存格式、大小和 Base64，没有语义描述；
- 表格只保存 Markdown，没有稳定的单元格结构；
- 公式按单个 `span` 判断，容易拆碎和误判；
- `$$ 原始文本 $$` 并不是真正的 LaTeX；
- 扫描页没有 OCR；
- 矢量图、流程图和绘制图表无法通过 `get_images()` 完整识别；
- 元素关联没有关系类型、方向、置信度和证据；
- 无法表达“正文引用图 2”“图题属于图片”“公式编号对应公式”等关系；
- 向量文档缺少正文和非文本元素的有效语义。

---

# 3. 改造目标

## 3.1 元素类型

改造后至少支持以下 `type`：

| 内容 | `type` |
|---|---|
| 普通正文 | `text` |
| 标题 | `heading` |
| 嵌入图片 | `image` |
| 矢量图形 | `vector_graphic` |
| 表格 | `table` |
| 公式 | `formula` |
| 图题或表题 | `caption` |
| 公式编号 | `equation_number` |
| 页眉 | `header` |
| 页脚 | `footer` |
| 页码 | `page_number` |
| 水印 | `watermark` |

OCR 识别出的元素仍使用对应业务类型，通过 `source="ocr"` 区分来源。

## 3.2 统一元素结构

每个元素至少包含：

```python
{
    "id": str,
    "type": str,
    "page": int,
    "bbox": [float, float, float, float] | None,
    "content": str,
    "raw_data": str | None,
    "context": str,
    "metadata": dict,
    "relations": list,
    "confidence": float | None,
    "source": str,
}
```

字段含义：

- `id`：稳定、可读、可复现的元素 ID；
- `type`：元素业务类型；
- `page`：从 1 开始的页码；
- `bbox`：PDF 页面坐标；
- `content`：展示、检索和向量化使用的文本；
- `raw_data`：Base64、文件路径或资源引用；
- `context`：元素附近正文；
- `metadata`：字体、图片尺寸、表格结构、OCR 信息等；
- `relations`：与其他元素的有类型关系；
- `confidence`：识别置信度；
- `source`：`pdf_text`、`embedded_image`、`pymupdf_table`、`ocr`、`math_ocr` 等。

## 3.3 `state` 输出

必须保留：

```python
state["chunks"]
state["elements"]
state["vector_docs"]
state["error"]
```

建议新增：

```python
state["relations"]
state["label_index"]
state["page_metadata"]
state["warnings"]
state["parser_version"]
```

---

# 4. 总体架构改造

建议将当前单个大函数拆分为独立职责函数。主流程建议如下：

```python
def parse_pdf(state: PPTState) -> PPTState:
    validate_input(state)
    initialize_output(state)

    with fitz.open(state["pdf_path"]) as doc:
        document_context = analyze_document_context(doc)

        for page_num, page in enumerate(doc, start=1):
            page_result = parse_page(
                doc=doc,
                page=page,
                page_num=page_num,
                config=get_parser_config(state),
                document_context=document_context,
            )
            merge_page_result(state, page_result)

    normalize_elements(state)
    detect_labels_and_captions(state)
    build_cross_references(state)
    build_spatial_relations(state)
    build_semantic_relations(state)
    build_text_chunks(state)

    state["vector_docs"] = build_vector_documents(
        state["elements"],
        state.get("relations", []),
    )
    finalize_state(state)
    return state
```

页面级解析建议：

```python
def parse_page(doc, page, page_num, config, document_context):
    text_elements = extract_text_elements(page, page_num, config)
    image_elements = extract_image_elements(doc, page, page_num, config)
    table_elements = extract_table_elements(page, page_num, config)
    formula_elements = extract_formula_elements(page, page_num, config)
    vector_elements = extract_vector_elements(page, page_num, config)

    ocr_elements = []
    if should_run_ocr(page, text_elements, config):
        ocr_elements = extract_ocr_elements(page, page_num, config)

    return {
        "page": page_num,
        "elements": (
            text_elements
            + image_elements
            + table_elements
            + formula_elements
            + vector_elements
            + ocr_elements
        ),
        "page_metadata": collect_page_metadata(page),
        "warnings": [],
    }
```

---

# 5. 文本提取改造

## 5.1 当前问题

当前代码只将 `page.get_text()` 拼接到 `all_text`，普通正文没有进入 `all_elements`，导致：

- 正文没有独立 ID；
- 无法保存字体、字号和坐标；
- 无法识别标题；
- 无法建立正文到图、表、公式的引用；
- `vector_docs` 中缺少正文；
- 固定字符切块可能跨段落、跨标题和跨页面。

## 5.2 必须修改

使用：

```python
page.get_text("dict", sort=True)
```

按 `block -> line -> span` 提取文本，并将正文加入元素列表。

建议实现：

```python
def extract_text_elements(page, page_num, config):
    result = []
    text_dict = page.get_text("dict", sort=True)
    text_index = 0

    for block in text_dict.get("blocks", []):
        if block.get("type") != 0 or "lines" not in block:
            continue

        spans = []
        lines = []

        for line in block["lines"]:
            current_line = []

            for span in line.get("spans", []):
                text = span.get("text", "")
                if not text:
                    continue

                current_line.append(text)
                spans.append({
                    "text": text,
                    "font": span.get("font"),
                    "size": span.get("size"),
                    "flags": span.get("flags"),
                    "color": span.get("color"),
                    "origin": span.get("origin"),
                    "bbox": list(span.get("bbox", [])),
                })

            line_text = "".join(current_line).strip()
            if line_text:
                lines.append(line_text)

        content = "\n".join(lines).strip()
        if not content:
            continue

        element_type = classify_text_element(
            content=content,
            spans=spans,
            bbox=fitz.Rect(block["bbox"]),
            page=page,
            config=config,
        )

        result.append({
            "id": f"p{page_num}_{element_type}_{text_index:03d}",
            "type": element_type,
            "page": page_num,
            "bbox": list(block["bbox"]),
            "content": content,
            "raw_data": None,
            "context": "",
            "relations": [],
            "confidence": 1.0,
            "source": "pdf_text",
            "metadata": {
                "spans": spans,
                "line_count": len(lines),
            },
        })

        text_index += 1

    return result
```

## 5.3 标题识别

标题判断应采用评分，而不是单一条件。可参考：

- 字号大于正文中位数字号；
- 粗体；
- 行宽较短；
- 位于页面上部；
- 与上下块距离较大；
- 以章节编号开头；
- 内容符合 `1. 引言`、`2.3 系统设计`、`Abstract` 等样式。

需要先统计页面或文档正文常用字号，再分类为 `heading` 或 `text`。

## 5.4 阅读顺序

`sort=True` 只解决基础排序。双栏论文还应：

1. 检测单栏或双栏；
2. 将文本块按栏聚类；
3. 按“左栏从上到下，再右栏从上到下”排序；
4. 单独处理跨栏标题；
5. 排除页眉页脚对正文顺序的干扰。

## 5.5 文本切块

保留原固定字符切块作为兼容模式，同时新增结构化切块：

1. 优先按标题和段落分组；
2. 图题、表题和对应元素尽量进入同一语义块；
3. 显式引用句应保留被引用元素的描述或 ID；
4. 超长段落再按字符切分；
5. 支持 `target_chars`、`max_chars`、`overlap_chars` 配置。

---

# 6. 扫描页和 OCR

## 6.1 扫描页判断

不能只看 `page.get_text()` 是否为空，还应综合：

- 可打印字符数量；
- 文本块数量；
- 页面图片覆盖率；
- 字符编码异常比例。

建议：

```python
def should_run_ocr(page, text_elements, config):
    if not config["ocr"]["enabled"]:
        return False

    text = "\n".join(
        e["content"] for e in text_elements
        if e["type"] in {"text", "heading", "caption"}
    ).strip()

    return (
        len(text) < config["ocr"]["min_text_chars"]
        or estimate_image_coverage(page)
        > config["ocr"]["image_coverage_threshold"]
    )
```

## 6.2 OCR 流程

1. 使用 `page.get_pixmap()` 以 200～300 DPI 渲染页面；
2. 先执行版面检测；
3. 将页面划分为文本、图片、表格和公式区域；
4. 对不同区域调用对应识别器；
5. 将像素坐标映射回 PDF 坐标；
6. 保存 OCR 置信度；
7. 避免与现有文本层重复。

坐标映射：

```python
def pixel_bbox_to_pdf_bbox(pixel_bbox, image_width, image_height, page_rect):
    x0, y0, x1, y1 = pixel_bbox
    sx = page_rect.width / image_width
    sy = page_rect.height / image_height

    return [
        page_rect.x0 + x0 * sx,
        page_rect.y0 + y0 * sy,
        page_rect.x0 + x1 * sx,
        page_rect.y0 + y1 * sy,
    ]
```

OCR 元素建议包含：

```python
{
    "source": "ocr",
    "confidence": 0.93,
    "metadata": {
        "ocr_engine": "...",
        "ocr_language": "chi_sim+eng",
        "image_dpi": 300,
    },
}
```

## 6.3 可选依赖

OCR、数学 OCR 和视觉模型必须为可选依赖。缺少组件时：

- 不终止基础解析；
- 将警告写入 `state["warnings"]`；
- 使用原有文本层或图片信息降级。

---

# 7. 图片提取改造

## 7.1 保留当前基础逻辑

继续使用：

```python
page.get_images(full=True)
doc.extract_image(xref)
```

保留图片格式、字节数、宽高、色彩空间和 Base64。

## 7.2 区分图片资源和页面实例

同一 XREF 可能出现多次，应区分：

- `asset_id`：二进制资源，例如 `xref_47`；
- `id`：页面上的一次具体出现。

使用：

```python
rects = page.get_image_rects(xref)
```

而不是只依赖单个 `get_image_bbox()`。

示例：

```python
{
    "id": "p3_image_002_00",
    "asset_id": "xref_47",
    "type": "image",
    "page": 3,
    "bbox": [...],
}
```

## 7.3 图片语义识别

图片 `content` 不应仅为：

```text
<image> png size=123456
```

应分层补充：

### 图片 OCR

提取图片中的：

- 标题；
- 坐标轴；
- 图例；
- 流程图节点；
- 软件界面文字；
- 扫描文字。

### 图片类型

建议：

```text
photograph
chart
diagram
flowchart
architecture_diagram
screenshot
logo
decorative
scanned_text
formula_image
unknown
```

### 图片描述

若视觉模型可用，生成事实性的简短描述，例如：

```text
系统架构图，展示终端、边缘控制节点、实时网络和云端大模型服务之间的数据流。
```

保存：

```python
"metadata": {
    "ocr_text": "...",
    "visual_type": "architecture_diagram",
    "visual_description": "...",
    "vision_confidence": 0.91,
}
```

## 7.4 装饰图片

小图标、重复页眉图、Logo 和水印不应直接删除，应标记：

```python
"metadata": {
    "is_decorative": True,
    "exclude_from_vector_index": True,
}
```

---

# 8. 表格提取改造

## 8.1 当前问题

当前代码直接遍历 `tab.rows` 和 `row.cells`，不同 PyMuPDF 版本可能存在接口差异。只保存 Markdown 还会丢失单元格级结构。

## 8.2 推荐实现

优先使用：

```python
table_finder = page.find_tables()
for table in table_finder.tables:
    data = table.extract()
```

标准化：

```python
def normalize_cell_text(cell):
    if cell is None:
        return ""
    return re.sub(r"\s+", " ", str(cell)).strip()
```

表格元素至少保存：

```python
{
    "id": "p4_table_000",
    "type": "table",
    "page": 4,
    "bbox": [...],
    "content": "...Markdown...",
    "source": "pymupdf_table",
    "metadata": {
        "rows": 5,
        "cols": 4,
        "data": [
            ["指标", "方法A", "方法B", "方法C"],
            ["准确率", "95%", "93%", "90%"],
        ],
        "header_rows": 1,
    },
}
```

## 8.3 单元格结构

尽可能保存：

```python
{
    "row": 0,
    "col": 0,
    "rowspan": 1,
    "colspan": 1,
    "text": "指标",
    "bbox": [...],
}
```

这对以下功能必要：

- PowerPoint 表格重建；
- 按列检索；
- 数值分析；
- 正文引用特定行列；
- 保留合并单元格。

## 8.4 无边框和扫描表格

增强模式可使用：

- 文本列对齐检测；
- `page.get_drawings()` 提取表格线；
- 图像中的水平线和垂直线检测；
- 单元格级 OCR；
- 行列结构重建。

来源应区分：

```text
pymupdf_table
layout_table
table_ocr
```

---

# 9. 公式提取改造

## 9.1 当前问题

当前公式识别存在：

- 单个 `span` 导致公式拆碎；
- `"mt"`、`"cm"` 字体匹配过宽；
- 项目符号和箭头可能误判；
- 上下标、分式、根号无法恢复；
- 图片和矢量公式无法识别；
- 伪 LaTeX 被误当成正式 LaTeX；
- 公式编号没有单独元素。

## 9.2 数学字体匹配

使用更精确的字体关键词：

```python
MATH_FONT_KEYWORDS = (
    "cambria math",
    "symbol",
    "cmsy",
    "cmmi",
    "cmex",
    "stix",
    "asana math",
    "latin modern math",
    "mathjax",
)
```

不要仅用 `"mt"` 或 `"cm"` 进行宽泛匹配。

## 9.3 以文本行为最小候选

将同一行中的多个 `span` 合并，再计算公式分数。评分因素：

- 数学符号数量；
- 运算符数量；
- 是否有等号；
- 变量、数字和运算符的组合；
- 数学字体；
- 上标和下标布局；
- 是否居中；
- 是否像列表符号或装饰字符。

示例：

```python
def calculate_formula_score(text, spans, bbox, page_width):
    score = 0.0

    if MATH_SYMBOLS.search(text):
        score += 2.0
    if re.search(r"[=+\-*/<>≤≥≈≠±×÷]", text):
        score += 1.0
    if "=" in text:
        score += 1.0
    if has_math_font(spans):
        score += 3.0
    if has_super_or_subscript_layout(spans):
        score += 1.5
    if is_centered_block(bbox, page_width):
        score += 0.5
    if looks_like_bullet_or_decoration(text):
        score -= 3.0

    return score
```

## 9.4 上标和下标

根据字号、基线和纵坐标识别：

- 位于主基线上方且字号更小：上标；
- 位于主基线下方且字号更小：下标；
- 与相邻变量水平距离很小：属于同一表达式。

例如将中间结构：

```python
{"base": "x", "subscript": "i", "superscript": "2"}
```

转换为：

```latex
x_i^2
```

## 9.5 多行公式

当相邻行满足以下条件时可合并：

- 水平中心接近；
- 行间距较小；
- 上一行以运算符结束；
- 下一行以变量或运算符开始；
- 多行共享同一公式编号；
- 位于同一独立显示区域。

## 9.6 区分原始文本和 LaTeX

必须明确：

```python
{
    "content": original_text,
    "metadata": {
        "latex": None,
        "latex_status": "raw_text",
    },
}
```

只有完成转换后才写：

```python
{
    "content": r"\sum_{i=1}^{n} x_i",
    "metadata": {
        "original_text": "∑ i=1 n xi",
        "latex_status": "math_ocr",
    },
}
```

建议状态：

```text
raw_text
heuristic_latex
math_ocr
verified
failed
```

未经转换的原始字符不得包装为 `$$ ... $$` 后声称是标准 LaTeX。

## 9.7 图片公式

对无法从文本层恢复的公式：

1. 裁剪公式候选区域；
2. 高 DPI 渲染；
3. 调用数学 OCR；
4. 保存公式图片；
5. 保存 LaTeX、置信度和原始文本；
6. 低置信度标记 `requires_review=True`。

---

# 10. 矢量图、流程图和图表

## 10.1 使用 `page.get_drawings()`

`get_images()` 无法覆盖由 PDF 绘图命令生成的：

- 流程图；
- 箭头；
- 结构图；
- 柱状图；
- 折线图；
- 图标；
- 表格边框；
- 文本框；
- 字符轮廓公式。

应增加：

```python
drawings = page.get_drawings()
```

## 10.2 绘图对象聚类

不要将每条线保存为一个高层元素，应按以下因素聚类：

- 边界框相交或距离；
- 相同颜色和线宽；
- 共同位于一个图形区域；
- 是否存在箭头连接；
- 是否与附近文本框构成流程图节点；
- 是否形成坐标轴和曲线。

输出示例：

```python
{
    "type": "vector_graphic",
    "content": "包含多个节点和箭头的流程图。",
    "metadata": {
        "visual_type": "flowchart",
        "drawing_count": 42,
        "text_node_ids": [...],
    },
}
```

## 10.3 图表描述

第一阶段不必完整恢复图表数据，但至少应识别：

- 图表类型；
- 横纵轴名称；
- 图例；
- 数据系列数量；
- 可见趋势；
- 图表标题。

可将整个图表区域渲染后交给视觉模型辅助描述。

---

# 11. 修正 `get_surrounding_text`

## 11.1 当前问题

当前：

```python
expanded = bbox + (radius, radius, radius, radius)
```

可能导致矩形整体平移，而不是向四周扩展。

## 11.2 必须修改

```python
def get_surrounding_text(
    page,
    bbox,
    radius=50,
    exclude_bbox=None,
):
    if bbox is None or bbox.is_empty:
        return ""

    expanded = fitz.Rect(
        bbox.x0 - radius,
        bbox.y0 - radius,
        bbox.x1 + radius,
        bbox.y1 + radius,
    )
    expanded = expanded & page.rect

    words = page.get_text("words", clip=expanded)
    filtered = []

    for word in words:
        word_rect = fitz.Rect(word[0], word[1], word[2], word[3])

        if exclude_bbox is not None:
            overlap = word_rect & exclude_bbox
            if not overlap.is_empty:
                continue

        filtered.append(word)

    filtered.sort(key=lambda w: (round(w[1], 1), w[0]))
    return " ".join(w[4] for w in filtered)
```

## 11.3 方向性上下文

建议保存：

```python
"metadata": {
    "context_before": "...",
    "context_after": "...",
    "context_above": "...",
    "context_below": "...",
}
```

原因：

- 图题通常在图片下方；
- 表题通常在表格上方；
- 公式编号通常在公式右侧；
- 说明段落可能在对象前后。

---

# 12. 元素 ID

## 12.1 推荐格式

```text
p{page}_{type}_{index}
```

示例：

```text
p1_heading_000
p1_text_001
p1_image_000_00
p1_table_000
p1_formula_000
p1_caption_000
p1_equation_number_000
```

每种类型单独计数。图片实例可增加 occurrence index。

## 12.2 图片资源

图片资源另设：

```python
"asset_id": "xref_47"
```

避免同一图片重复存储，同时保留每次出现的位置。

## 12.3 稳定性

如需跨重新解析保持稳定，可增加：

```python
"content_hash": sha256(
    normalized_content + normalized_bbox + element_type
).hexdigest()
```

哈希用于校验，不应完全替代可读 ID。

---

# 13. 图题、表题和公式编号

## 13.1 正则表达式

```python
FIGURE_CAPTION_PATTERN = re.compile(
    r"^\s*(图|Figure|Fig\.?)\s*"
    r"([0-9IVX一二三四五六七八九十.-]+)"
    r"[\s:：.\-]*(.*)$",
    re.IGNORECASE,
)

TABLE_CAPTION_PATTERN = re.compile(
    r"^\s*(表|Table)\s*"
    r"([0-9IVX一二三四五六七八九十.-]+)"
    r"[\s:：.\-]*(.*)$",
    re.IGNORECASE,
)

EQUATION_NUMBER_PATTERN = re.compile(
    r"^\s*[\(（]\s*"
    r"([0-9]+(?:[.\-][0-9]+)*)"
    r"\s*[\)）]\s*$"
)
```

## 13.2 标题结构

```python
{
    "id": "p3_caption_001",
    "type": "caption",
    "page": 3,
    "bbox": [...],
    "content": "系统总体架构",
    "source": "pdf_text",
    "metadata": {
        "caption_type": "figure",
        "label": "图2",
        "label_number": "2",
        "language": "zh",
    },
}
```

## 13.3 匹配规则

### 图题与图片

- 图题位于图片下方；
- 垂直距离较小；
- 水平重叠率高；
- 文本以“图/Figure/Fig.”开头；
- 没有更近的竞争图片。

### 表题与表格

- 表题通常位于表格上方；
- 垂直距离较小；
- 水平重叠率高；
- 文本以“表/Table”开头。

### 公式编号与公式

- 编号位于公式右侧；
- 纵向中心接近；
- 文本为括号数字；
- 接近页面右边界。

---

# 14. 交叉引用关系

## 14.1 独立关系表

新增：

```python
state["relations"] = [
    {
        "id": "rel_000001",
        "source_id": "p3_text_004",
        "target_id": "p3_image_001_00",
        "relation": "references",
        "confidence": 0.99,
        "evidence": "如图2所示",
        "metadata": {
            "reference_label": "图2",
            "method": "explicit_label",
        },
    }
]
```

## 14.2 关系类型

建议支持：

```text
references
referenced_by
caption_of
has_caption
equation_number_of
has_equation_number
contains
inside
above
below
left_of
right_of
near
continues
part_of
same_asset
semantically_related
derived_from
```

## 14.3 双向关系

建立：

```text
caption_of
```

时自动建立：

```text
has_caption
```

建立：

```text
references
```

时自动建立：

```text
referenced_by
```

## 14.4 兼容 `related_ids`

可以继续保留 `related_ids`，但应由正式关系表派生：

```python
elem["related_ids"] = sorted({
    rel["target_id"]
    for rel in elem["relations"]
})
```

`related_ids` 不再作为主要语义来源。

---

# 15. 正文显式引用

## 15.1 正则

```python
REFERENCE_PATTERNS = {
    "figure": re.compile(
        r"(?:图|Figure|Fig\.?)\s*"
        r"([0-9IVX一二三四五六七八九十.-]+)",
        re.IGNORECASE,
    ),
    "table": re.compile(
        r"(?:表|Table)\s*"
        r"([0-9IVX一二三四五六七八九十.-]+)",
        re.IGNORECASE,
    ),
    "equation": re.compile(
        r"(?:式|公式|Equation|Eq\.?)\s*"
        r"[\(（]?"
        r"([0-9]+(?:[.\-][0-9]+)*)"
        r"[\)）]?",
        re.IGNORECASE,
    ),
}
```

支持：

```text
如图2所示
见表 3
由式（5）可得
参见图 2(a)
according to Fig. 4
shown in Table II
from Eq. (7)
```

## 15.2 标签索引

建立：

```python
state["label_index"] = {
    "图2": "p3_image_001_00",
    "Figure 2": "p3_image_001_00",
    "表1": "p4_table_000",
    "Table I": "p4_table_000",
    "式(3)": "p5_formula_002",
    "Eq. (3)": "p5_formula_002",
}
```

标签应规范化，以处理空格、中文括号、英文括号、罗马数字和子图编号。

## 15.3 优先级

显式引用优先级最高：

1. 找到正文标签；
2. 在 `label_index` 中唯一匹配；
3. 建立高置信度 `references`；
4. 保存原始证据；
5. 多候选时记录歧义，不随意选择。

---

# 16. 空间关系

## 16.1 边界框距离

```python
def bbox_distance(a, b):
    dx = max(a.x0 - b.x1, b.x0 - a.x1, 0)
    dy = max(a.y0 - b.y1, b.y0 - a.y1, 0)
    return (dx * dx + dy * dy) ** 0.5
```

## 16.2 水平重叠率

```python
def horizontal_overlap_ratio(a, b):
    overlap = max(
        0.0,
        min(a.x1, b.x1) - max(a.x0, b.x0),
    )
    return overlap / max(1.0, min(a.width, b.width))
```

## 16.3 包含关系

```python
def rect_contains(outer, inner, tolerance=1.0):
    return (
        outer.x0 - tolerance <= inner.x0
        and outer.y0 - tolerance <= inner.y0
        and outer.x1 + tolerance >= inner.x1
        and outer.y1 + tolerance >= inner.y1
    )
```

空间关系只能表示布局，不能自动等价于：

```text
references
caption_of
contains
```

业务关系必须使用专门规则判断。

---

# 17. 语义关系

当不存在明确标签时，可比较：

- 正文；
- 图题；
- 图片 OCR；
- 图片描述；
- 表格内容；
- 公式上下文；
- 章节标题。

建议先缩小候选范围：

- 同页；
- 相邻页；
- 同章节；
- 合理类型组合。

可综合：

```python
confidence = (
    semantic_similarity * 0.7
    + spatial_score * 0.2
    + same_section_score * 0.1
)
```

语义关系应命名为：

```text
semantically_related
```

不能覆盖显式引用。

---

# 18. 向量文档

## 18.1 当前问题

图片的格式和字节数没有语义；普通正文未进入元素列表。

## 18.2 推荐内容

### 文本

```text
章节：系统设计
正文：……
```

### 图片

```text
图2：工业网络与智能控制架构。
图中包含终端、边缘节点、实时网络和云端服务。
图片文字：……
```

### 表格

```text
表1：性能指标对比。
列：方法、准确率、时延。
数据：……
```

### 公式

```text
公式(3)：\sum_{i=1}^{n} x_i。
上下文：该公式用于……
```

## 18.3 构建函数

```python
def build_vector_documents(elements, relations):
    relation_map = index_relations(relations)
    docs = []

    for elem in elements:
        metadata = elem.get("metadata", {})

        if metadata.get("exclude_from_vector_index"):
            continue

        vector_content = build_vector_content(
            elem=elem,
            relation_map=relation_map,
        )

        if not vector_content.strip():
            continue

        docs.append({
            "id": elem["id"],
            "type": elem["type"],
            "content": vector_content,
            "embedding": None,
            "metadata": {
                "page": elem["page"],
                "bbox": elem["bbox"],
                "source": elem.get("source"),
                "confidence": elem.get("confidence"),
                "context": elem.get("context", ""),
                "relations": relation_map.get(elem["id"], []),
                **metadata,
            },
        })

    return docs
```

若支持多模态嵌入，应区分：

```python
"text_embedding": None,
"image_embedding": None,
```

---

# 19. 配置设计

建议默认配置：

```python
DEFAULT_PARSER_CONFIG = {
    "text": {
        "extract_spans": True,
        "detect_headings": True,
        "detect_columns": True,
    },
    "image": {
        "extract_base64": True,
        "storage_mode": "base64",
        "run_ocr": False,
        "run_visual_description": False,
        "min_width": 16,
        "min_height": 16,
    },
    "table": {
        "enabled": True,
        "detect_borderless": False,
        "run_ocr": False,
    },
    "formula": {
        "enabled": True,
        "candidate_threshold": 3.5,
        "run_math_ocr": False,
    },
    "vector": {
        "enabled": True,
        "cluster_drawings": True,
    },
    "ocr": {
        "enabled": False,
        "dpi": 300,
        "min_text_chars": 20,
        "image_coverage_threshold": 0.75,
    },
    "relations": {
        "explicit_reference": True,
        "caption_matching": True,
        "spatial": True,
        "semantic": False,
        "semantic_threshold": 0.78,
    },
    "chunking": {
        "mode": "structure_aware",
        "target_chars": 800,
        "max_chars": 1200,
        "overlap_chars": 100,
    },
}
```

配置优先级：

```text
state 中的调用配置 > 项目配置文件 > 默认配置
```

---

# 20. 错误处理

## 20.1 分级处理

### 文档级错误

例如：

- 文件不存在；
- PDF 无法打开；
- 文件损坏；
- 密码保护无法处理。

写入：

```python
state["error"]
```

### 页面级错误

某页失败时：

- 写入警告；
- 使用降级策略或跳过；
- 继续解析后续页面。

### 元素级错误

某张图片或某个表格失败时：

- 记录页码和资源 ID；
- 跳过该元素；
- 不终止整页。

## 20.2 警告结构

```python
state["warnings"] = [
    {
        "code": "TABLE_EXTRACTION_FAILED",
        "message": "...",
        "page": 4,
        "element_id": None,
        "exception_type": "ValueError",
    }
]
```

使用：

```python
with fitz.open(pdf_path) as doc:
    ...
```

保证异常时也释放文档资源。

---

# 21. 性能和内存

## 21.1 图片存储

Base64 会增加内存，应支持：

```text
base64
file_path
asset_store
none
```

由配置决定。

## 21.2 避免 O(n²)

当前全元素两两比较为 `O(n²)`。建议：

- 先按页索引；
- 再按空间网格筛选候选；
- 显式引用通过标签哈希表查询；
- 语义关系只比较同页、相邻页或同章节元素。

## 21.3 重复资源

使用 `asset_id` 去重图片二进制。页面元素只保存资源引用和实例坐标。

---

# 22. 推荐模块结构

```text
pdf_parser/
├── __init__.py
├── parser.py
├── config.py
├── models.py
├── text_extractor.py
├── image_extractor.py
├── table_extractor.py
├── formula_extractor.py
├── vector_extractor.py
├── ocr_adapter.py
├── layout.py
├── captions.py
├── references.py
├── relations.py
├── chunking.py
├── vector_docs.py
└── geometry.py
```

若暂时不能拆文件，也应先按这些职责拆分函数。

---

# 23. 数据类型

建议使用 `TypedDict`、`dataclass` 或 Pydantic：

```python
from typing import Any, Literal, TypedDict


ElementType = Literal[
    "text",
    "heading",
    "image",
    "vector_graphic",
    "table",
    "formula",
    "caption",
    "equation_number",
    "header",
    "footer",
    "page_number",
    "watermark",
]


class Relation(TypedDict, total=False):
    id: str
    source_id: str
    target_id: str
    relation: str
    confidence: float
    evidence: str
    metadata: dict[str, Any]


class DocumentElement(TypedDict, total=False):
    id: str
    type: ElementType
    page: int
    bbox: list[float] | None
    content: str
    raw_data: str | None
    context: str
    relations: list[dict[str, Any]]
    confidence: float | None
    source: str
    metadata: dict[str, Any]
```

---

# 24. 实施阶段

## 阶段一：基础结构化

完成：

1. 普通正文加入 `state["elements"]`；
2. 统一元素字段；
3. 统一 ID；
4. 修正 `get_surrounding_text`；
5. 使用上下文管理器打开 PDF；
6. 添加 `warnings`；
7. 保留原有 `chunks` 和 `vector_docs`。

验收：

- 正文、图片、表格和公式均有 ID；
- 单元素失败不终止全文；
- 下游仍可读取原字段。

## 阶段二：标题和交叉引用

完成：

1. 标题检测；
2. 图题、表题和公式编号检测；
3. `label_index`；
4. 正文显式引用；
5. `relations`；
6. 反向关系；
7. 从关系表派生 `related_ids`。

验收：

- “如图2所示”能链接到图 2；
- 表题能链接到表格；
- 公式编号能链接到公式。

## 阶段三：公式增强

完成：

1. 行级公式候选；
2. 公式评分；
3. 合并多个 span；
4. 上下标初步识别；
5. 区分原始文本和 LaTeX；
6. 公式编号关联；
7. 数学 OCR 插件接口。

## 阶段四：扫描件和表格增强

完成：

1. 扫描页检测；
2. OCR 接口；
3. OCR 坐标映射；
4. OCR 去重；
5. 扫描表格；
6. 无边框表格。

## 阶段五：矢量图和多模态

完成：

1. `page.get_drawings()`；
2. 绘图聚类；
3. 流程图和图表候选；
4. 图片语义描述接口；
5. 多模态向量；
6. 语义关联。

---

# 25. 测试要求

## 25.1 单元测试

### 文本

- 单栏；
- 双栏；
- 中文和英文；
- 多字号标题；
- 空白页；
- 文本乱码。

### 图片

- 单图；
- 同一 XREF 多次出现；
- 同一资源跨页；
- 透明图片；
- 小图标；
- 位置获取失败的降级逻辑。

### 表格

- 有边框表格；
- 三线表；
- 空单元格；
- 合并单元格；
- 单行表格；
- 无表格页面；
- 旧 PyMuPDF 不支持 `find_tables`。

### 公式

- 行内公式；
- 独立公式；
- 多 span；
- 上下标；
- 希腊字母；
- 项目符号非公式；
- 公式编号；
- 图片公式。

### 引用

- `如图2所示`；
- `见表 3`；
- `由式（5）可得`；
- `Fig. 4`；
- `Table II`；
- `Eq. (7)`；
- 标签重复；
- 标签不存在；
- 跨页引用。

## 25.2 集成测试样例

至少准备：

1. 普通中文报告；
2. 双栏英文学术论文；
3. 扫描版合同或书籍；
4. 含大量图表的技术白皮书；
5. 含复杂公式的论文；
6. 含矢量流程图的产品文档。

## 25.3 稳定性测试

对同一 PDF 重复解析，应验证：

- 元素数量基本一致；
- 元素 ID 稳定；
- 标签映射一致；
- 显式引用关系一致；
- 不受字典遍历顺序影响。

---

# 26. 验收标准

## 26.1 基础验收

- `state["elements"]` 包含正文、图片、表格和公式；
- 每个元素都有 `id`、`type`、`page`、`bbox`、`content`；
- 正文不再只存在于 `all_text`；
- 上下文边界框向四周正确扩展；
- 原有输出字段继续可用；
- OCR 和数学 OCR 不可用时能安全降级。

## 26.2 引用验收

输入正文：

```text
如图2所示，系统由三层组成。
```

输出至少包含：

```python
{
    "source_id": "<正文元素ID>",
    "target_id": "<图2元素ID>",
    "relation": "references",
    "confidence": 0.9,
    "evidence": "如图2所示",
}
```

图题和图之间：

```text
caption_of
has_caption
```

公式和编号之间：

```text
equation_number_of
has_equation_number
```

## 26.3 检索验收

查询“系统总体架构图”时，应召回图片语义，而不是仅召回：

```text
<image> png size=...
```

查询“性能指标对比表”时，应召回表题、表格内容和相关正文。

## 26.4 降级验收

以下情况不能导致全文解析失败：

- OCR 库未安装；
- 数学 OCR 未配置；
- 视觉模型不可用；
- PyMuPDF 不支持 `find_tables`；
- 某张图片提取失败；
- 某一页文本层损坏。

---

# 27. 最终 `state` 示例

```python
state = {
    "pdf_path": "...",
    "chunks": ["..."],
    "elements": [
        {
            "id": "p3_image_001_00",
            "asset_id": "xref_47",
            "type": "image",
            "page": 3,
            "bbox": [80.0, 150.0, 520.0, 430.0],
            "content": (
                "图2：工业网络与智能控制架构。"
                "图中包括终端、边缘控制节点、实时网络和云端服务。"
            ),
            "raw_data": "...",
            "context": "如图2所示，系统由三层组成。",
            "relations": [
                {
                    "target_id": "p3_caption_001",
                    "type": "has_caption",
                    "confidence": 0.99,
                },
                {
                    "target_id": "p3_text_004",
                    "type": "referenced_by",
                    "confidence": 0.98,
                },
            ],
            "confidence": 0.95,
            "source": "embedded_image",
            "metadata": {
                "label": "图2",
                "visual_type": "architecture_diagram",
                "ocr_text": "...",
                "width": 1200,
                "height": 800,
            },
        }
    ],
    "relations": [
        {
            "id": "rel_000001",
            "source_id": "p3_text_004",
            "target_id": "p3_image_001_00",
            "relation": "references",
            "confidence": 0.98,
            "evidence": "如图2所示",
            "metadata": {
                "method": "explicit_label",
                "reference_label": "图2",
            },
        }
    ],
    "label_index": {
        "图2": "p3_image_001_00",
        "表1": "p4_table_000",
        "式(3)": "p5_formula_002",
    },
    "page_metadata": {
        1: {
            "width": 595.0,
            "height": 842.0,
            "rotation": 0,
            "layout": "single_column",
        }
    },
    "vector_docs": [],
    "warnings": [],
    "error": None,
    "parser_version": "2.0",
}
```

---

# 28. Claude Code 执行约束

Claude Code 实施时必须：

1. 先阅读 `PPTState` 定义和所有 `parse_pdf` 调用位置；
2. 检查 `state["chunks"]`、`state["elements"]`、`state["vector_docs"]` 的下游用途；
3. 采用向后兼容方式增加字段；
4. 不一次性引入强制 OCR、视觉或数学 OCR 依赖；
5. 每完成一个阶段同步补充测试；
6. 为 PyMuPDF 版本差异提供兼容逻辑；
7. 不将原始公式字符冒充标准 LaTeX；
8. 不只依赖空间距离建立语义引用；
9. 显式编号引用优先于空间和语义推断；
10. 推断关系必须保存置信度、方法和证据；
11. 单页或单元素失败不得终止全文解析；
12. 页眉、页脚、水印和装饰图默认标记，不应直接丢弃；
13. 图片 Base64 存储必须可配置；
14. 大型 PDF 不得进行无约束的全元素两两比较；
15. 修改完成后更新类型注解、注释和开发文档。

---

# 29. 最优先的五项修改

若不能一次完成全部工作，按以下优先级实施：

1. **将普通正文加入统一元素列表。**  
   这是正文与图、表、公式建立引用的基础。

2. **修正 `get_surrounding_text`。**  
   明确向四周扩展坐标，避免矩形平移。

3. **新增正式 `relations`。**  
   关系必须包含类型、方向、置信度和证据。

4. **将公式识别从单个 `span` 升级到文本行或区域。**  
   区分原始文本、启发式 LaTeX、数学 OCR 和已验证公式。

5. **增加扫描页和矢量图识别接口。**  
   解决仅依赖文本层和嵌入图片无法覆盖真实 PDF 的问题。

---

# 30. 预期成果

完成改造后，模块应能够：

- 将 PDF 转换为统一多模态元素集合；
- 独立索引文本、图片、表格、公式和矢量图；
- 识别图题、表题和公式编号；
- 建立正文到图、表和公式的显式引用；
- 在无显式标签时，以较低优先级建立空间和语义关系；
- 支持扫描件和复杂学术论文；
- 为向量检索生成有真实语义的内容；
- 为知识图谱生成有方向、有类型的关系边；
- 为 PPT 自动生成、文档重建和多模态问答提供稳定数据基础；
- 在可选组件缺失时安全降级；
- 保持原项目调用链的兼容性。

最终目标不是简单增加更多提取代码，而是将当前实现改造成具备统一数据模型、可解释关系、可扩展识别器、稳定输出契约和可靠降级机制的文档解析基础设施。
