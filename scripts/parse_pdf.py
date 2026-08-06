import fitz  # PyMuPDF
import base64
import re
from typing import List, Dict, Any, Optional
from .utils import PPTState

# 数学符号正则（用于辅助识别公式）
MATH_SYMBOLS = re.compile(r'[\u2200-\u22FF\u25A0-\u25FF]|∑|∫|∂|√|∞|π|θ|λ|μ|σ|τ|φ|ψ|ω|Γ|Δ|Θ|Λ|Ξ|Π|Σ|Φ|Ψ|Ω')

def parse_pdf(state: PPTState) -> PPTState:
    pdf_path = state.get("pdf_path")
    if not pdf_path:
        state["error"] = "缺少 pdf_path"
        return state

    try:
        doc = fitz.open(pdf_path)
        all_elements = []          # 存储所有提取的元素
        all_text = ""              # 保留全文（用于原有分块逻辑）
        element_id_counter = 0

        for page_num, page in enumerate(doc, start=1):
            # ----- 1. 提取全文文本（用于上下文和原有分块）-----
            page_text = page.get_text()
            all_text += page_text

            # ----- 2. 提取图片 -----
            image_list = page.get_images(full=True)
            for img_index, img_info in enumerate(image_list):
                xref = img_info[0]      # 图像 XREF
                base_image = doc.extract_image(xref)
                image_bytes = base_image["image"]
                image_ext = base_image["ext"]
                # 将图片转为 base64 以便存储，也可保存为文件
                img_b64 = base64.b64encode(image_bytes).decode('utf-8')

                # 获取图片在页面上的位置（使用 get_image_bbox 可能不准，这里用 get_images 返回的 bbox）
                # 注意：get_images 不直接返回位置，需通过 get_image_rects 或自己查找
                # 更可靠：遍历页面的显示列表，但简单起见我们使用 get_image_bbox 方法（PyMuPDF 1.18.0+）
                try:
                    bbox = page.get_image_bbox(img_info)
                except AttributeError:
                    # 兼容旧版本，手动搜索
                    bbox = fitz.Rect(0, 0, 0, 0)  # 占位

                # 获取图片周围的文本（基于 bbox 扩展范围）
                context_text = get_surrounding_text(page, bbox, radius=50)

                elem = {
                    "id": f"p{page_num}_img{img_index}",
                    "type": "image",
                    "page": page_num,
                    "bbox": [bbox.x0, bbox.y0, bbox.x1, bbox.y1] if bbox else None,
                    "content": f"<image> {image_ext} size={len(image_bytes)}",  # 可加入 OCR 文本
                    "raw_data": img_b64,   # base64 原始数据
                    "context": context_text,
                    "metadata": {
                        "width": base_image.get("width"),
                        "height": base_image.get("height"),
                        "colorspace": base_image.get("colorspace"),
                    }
                }
                all_elements.append(elem)
                element_id_counter += 1

            # ----- 3. 提取表格（使用 find_tables）-----
            try:
                tables = page.find_tables()
                for tab_idx, tab in enumerate(tables):
                    # 提取表格内容为 Markdown 格式
                    markdown_rows = []
                    for row in tab.rows:
                        row_cells = [cell.text.strip() for cell in row.cells]
                        markdown_rows.append("| " + " | ".join(row_cells) + " |")
                    if len(markdown_rows) > 1:
                        # 添加表头分隔线
                        header = markdown_rows[0]
                        separator = "| " + " | ".join(["---"] * len(row_cells)) + " |"
                        markdown_table = "\n".join([header, separator] + markdown_rows[1:])
                    else:
                        markdown_table = "\n".join(markdown_rows)

                    # 表格周围文本
                    context_text = get_surrounding_text(page, tab.bbox, radius=50)

                    elem = {
                        "id": f"p{page_num}_tab{tab_idx}",
                        "type": "table",
                        "page": page_num,
                        "bbox": [tab.bbox.x0, tab.bbox.y0, tab.bbox.x1, tab.bbox.y1],
                        "content": markdown_table,
                        "raw_data": None,
                        "context": context_text,
                        "metadata": {
                            "rows": len(tab.rows),
                            "cols": len(tab.rows[0].cells) if tab.rows else 0,
                        }
                    }
                    all_elements.append(elem)
                    element_id_counter += 1
            except AttributeError:
                # 如果 PyMuPDF 版本过低，跳过表格提取
                pass

            # ----- 4. 提取公式（基于文本块字体和特殊符号）-----
            # 获取所有文本块（包含字体信息）
            blocks = page.get_text("dict")["blocks"]
            for block in blocks:
                if "lines" not in block:
                    continue
                for line in block["lines"]:
                    for span in line["spans"]:
                        text = span["text"].strip()
                        if not text:
                            continue
                        # 判断是否可能为公式：字体名含 Math 或包含数学符号
                        font_name = span.get("font", "")
                        is_math_font = any(key in font_name.lower() for key in ["math", "symbol", "mt", "cm"])
                        has_math_symbol = bool(MATH_SYMBOLS.search(text))
                        if is_math_font or has_math_symbol:
                            # 收集同一行/块的公式文本（去除普通文本）
                            formula_text = text
                            # 构造简单的 LaTeX 样式（这里只是原样保留，可后续用 OCR 或转换）
                            elem = {
                                "id": f"p{page_num}_formula{element_id_counter}",
                                "type": "formula",
                                "page": page_num,
                                "bbox": [span["bbox"][0], span["bbox"][1], span["bbox"][2], span["bbox"][3]],
                                "content": f"$$ {formula_text} $$",   # 伪 LaTeX
                                "raw_data": None,
                                "context": get_surrounding_text(page, fitz.Rect(span["bbox"]), radius=50),
                                "metadata": {
                                    "font": font_name,
                                    "size": span["size"],
                                }
                            }
                            all_elements.append(elem)
                            element_id_counter += 1
                            # 注意：一个 span 可能包含公式和普通文本混合，但此处简化

        doc.close()

        # ----- 5. 原有分块逻辑（保留，基于全文）-----
        chunk_size = 500
        overlap = 50
        chunks = []
        start = 0
        while start < len(all_text):
            end = min(start + chunk_size, len(all_text))
            chunks.append(all_text[start:end])
            start += (chunk_size - overlap)
        state["chunks"] = chunks

        # ----- 6. 存储所有元素到 state 并建立元素间的关联（如引用关系）-----
        # 为每个元素添加上下文中的其他元素 ID（基于位置和文本相似度，此处简化为同页相邻元素）
        for i, elem in enumerate(all_elements):
            elem["related_ids"] = []
            for j, other in enumerate(all_elements):
                if i == j:
                    continue
                if elem["page"] == other["page"]:
                    # 简单关联：距离小于 200 像素
                    b1 = fitz.Rect(elem["bbox"]) if elem["bbox"] else None
                    b2 = fitz.Rect(other["bbox"]) if other["bbox"] else None
                    if b1 and b2 and abs(b1.y0 - b2.y0) < 200 and abs(b1.x0 - b2.x0) < 200:
                        elem["related_ids"].append(other["id"])

        state["elements"] = all_elements

        # 为向量数据库准备接口：生成可插入的文档列表
        state["vector_docs"] = build_vector_documents(all_elements)

    except Exception as e:
        state["error"] = f"PDF解析失败: {str(e)}"
    return state


# ---------- 辅助函数 ----------
def get_surrounding_text(page: fitz.Page, bbox: fitz.Rect, radius: float = 50) -> str:
    """获取指定边界框周围扩展半径内的所有文本"""
    if bbox.is_empty:
        return ""
    expanded = bbox + (radius, radius, radius, radius)   # 向四周扩展
    # 获取扩展区域内的文本
    words = page.get_text("words", clip=expanded)
    # 按 y 坐标排序，组合成段落
    words.sort(key=lambda w: (w[1], w[0]))  # y 优先
    return " ".join([w[4] for w in words])


def build_vector_documents(elements: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    构建适合向量数据库的文档列表，每个文档包含：
      - id, type, content, metadata, embedding (占位)
    """
    docs = []
    for elem in elements:
        doc = {
            "id": elem["id"],
            "type": elem["type"],
            "content": elem["content"],          # 文本描述，用于生成向量
            "embedding": None,                   # 后续调用嵌入模型填充
            "metadata": {
                "page": elem["page"],
                "bbox": elem["bbox"],
                "context": elem.get("context", ""),
                "related_ids": elem.get("related_ids", []),
                **elem.get("metadata", {})
            }
        }
        docs.append(doc)
    return docs