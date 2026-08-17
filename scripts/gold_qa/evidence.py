"""Gold Evidence 抽取：把学术 PDF 切成带层级定位、带稳定 ID 的语义单元。

与被测 RAG 的关系（规范 §3.1）——**只共享原始 PDF，不共享 chunk**：

- Target RAG 继续用它自己的 parse_pdf + 父子块 + bge-m3 索引；
- Gold Evidence 用这里更结构化的按「章 → 节 → 段」切分；
- 绝不能用 Gold Evidence 替换 Retriever 的检索结果（规范 §40.3）。

为什么不复用 scripts/parse_pdf.py 的 chunks：
    parse_pdf 的标题识别针对中文/阿拉伯数字编号（``HEADING_NUMBER_PATTERN``），
    识别不出 IEEE 论文的 "III. METHOD" / "B. Descriptor Refinement" 罗马数字与
    斜体字母编号，因此拿不到 section/subsection 元数据。而 Gold Evidence 的价值
    正在于这份层级定位——没有它就无法为 claim 标注可追溯的出处。

稳定 ID：``{paper_id}_s{章序号:02d}_{节序号:02d}_p{段序号:03d}``。
同一 PDF 重复解析得到完全一致的 ID（解析顺序确定、不含随机量）。
"""

from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional, Tuple

import fitz  # PyMuPDF

from .exceptions import EvidenceExtractionError
from .logging_utils import get_logger, truncate
from .models import Evidence

logger = get_logger()

# ---------------------------------------------------------------------------
# 结构识别正则
# ---------------------------------------------------------------------------
# 章标题：罗马数字 + 点 + 全大写标题（IEEE 惯例）。例："III. METHOD"
SECTION_PATTERN = re.compile(r"^\s*([IVXLC]+)\.\s+([A-Z][A-Z\s\-&,:]{2,60})\s*$")

# 节标题：单个大写字母 + 点 + Title Case 标题。例："B. Descriptor Refinement Network"
SUBSECTION_PATTERN = re.compile(r"^\s*([A-Z])\.\s+([A-Z][A-Za-z0-9\s\-&,:()/]{2,80})\s*$")

# 中文/数字编号章节（兼容非 IEEE 排版的论文）
NUMERIC_SECTION_PATTERN = re.compile(r"^\s*(\d+)\.?\s+([^\s].{2,60})\s*$")
NUMERIC_SUBSECTION_PATTERN = re.compile(r"^\s*(\d+\.\d+)\.?\s+([^\s].{2,80})\s*$")

# 图题 / 表题
FIGURE_CAPTION = re.compile(r"^\s*(?:Fig\.?|Figure|图)\s*(\d+)", re.IGNORECASE)
TABLE_CAPTION = re.compile(r"^\s*(?:TABLE|Table|表)\s*([IVXLC]+|\d+)", re.IGNORECASE)

# 正文中的交叉引用
REF_FIGURE = re.compile(r"(?:Fig\.?|Figure|图)\s*(\d+)", re.IGNORECASE)
REF_TABLE = re.compile(r"(?:TABLE|Table|表)\s*([IVXLC]+|\d+)", re.IGNORECASE)
REF_EQUATION = re.compile(r"(?:Eq\.?|Equation|式|公式)\s*[\(（]?(\d+)[\)）]?", re.IGNORECASE)
# 裸公式编号引用，例 "in (12)"。限制 1~2 位数字，避免误吞年份与文献号。
REF_BARE_EQ = re.compile(r"(?<![\w])\((\d{1,2})\)(?![\w])")

# 参考文献 / 致谢等尾部章节：不作为 Gold Evidence（无问答价值）
TAIL_SECTIONS = ("REFERENCES", "ACKNOWLEDGMENT", "ACKNOWLEDGEMENT", "APPENDIX",
                 "参考文献", "致谢")

# 文献条目：形如 "[12] A. Author, ..."
BIB_ENTRY = re.compile(r"^\s*\[\d+\]\s")


def _clean_text(text: str) -> str:
    """规整 PDF 文本：修复连字断行、压缩空白、去掉替换字符。

    PDF 抽出的文本里，行尾连字符断词（"recogni-\ntion"）若不修复，
    会让证据原文出现不存在的词，模型据此出题就会问到假词。
    """
    if not text:
        return ""
    # 连字符 + 换行 → 合并单词
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)
    # 其余换行视为空格
    text = text.replace("\n", " ")
    # PDF 编码缺失产生的替换字符
    text = text.replace("�", "").replace("", "")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _roman_to_int(roman: str) -> int:
    vals = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
    total, prev = 0, 0
    for ch in reversed(roman.upper()):
        v = vals.get(ch, 0)
        total += -v if v < prev else v
        prev = max(prev, v)
    return total


def _is_body_block(text: str, bbox, page_rect) -> bool:
    """过滤页眉/页脚/页码/期刊信息等非正文块。"""
    if not text:
        return False
    # 位置带过滤
    if bbox[3] < page_rect.height * 0.06 or bbox[1] > page_rect.height * 0.955:
        if len(text) < 120:
            return False
    # 纯数字（页码）
    if re.fullmatch(r"[\s\-—–]*\d+[\s\-—–]*", text):
        return False
    # 期刊页眉
    if "IEEE TRANSACTIONS" in text.upper() and len(text) < 160:
        return False
    return True


def _extract_refs(text: str) -> Tuple[List[str], List[str], List[str]]:
    """抽取段落中引用的图/表/公式编号。"""
    figs = sorted({f"Fig. {m.group(1)}" for m in REF_FIGURE.finditer(text)})
    tabs = sorted({f"Table {m.group(1).upper()}" for m in REF_TABLE.finditer(text)})
    eqs = {f"Eq. ({m.group(1)})" for m in REF_EQUATION.finditer(text)}
    eqs |= {f"Eq. ({m.group(1)})" for m in REF_BARE_EQ.finditer(text)}
    return figs, tabs, sorted(eqs)


class EvidenceRepository:
    """Gold Evidence 仓库：按层级组织的证据集合 + 按 ID 查询。"""

    def __init__(self, paper_id: str, evidences: List[Evidence]):
        self.paper_id = paper_id
        self.evidences = evidences
        self._by_id: Dict[str, Evidence] = {e.evidence_id: e for e in evidences}

    def __len__(self) -> int:
        return len(self.evidences)

    def get(self, evidence_id: str) -> Optional[Evidence]:
        return self._by_id.get(evidence_id)

    def get_many(self, ids: List[str]) -> List[Evidence]:
        """按给定 ID 顺序取证据，忽略不存在的 ID（模型可能编造 ID）。"""
        return [self._by_id[i] for i in ids if i in self._by_id]

    def sections(self) -> Dict[str, List[Evidence]]:
        grouped: Dict[str, List[Evidence]] = {}
        for e in self.evidences:
            grouped.setdefault(e.section or "（未分节）", []).append(e)
        return grouped

    def with_specific_objects(self) -> List[Evidence]:
        """引用了图/表/公式的证据——L1 需要「针对论文具体对象」的问题。"""
        return [e for e in self.evidences if e.has_specific_object()]

    def stats(self) -> Dict[str, Any]:
        by_section = {k: len(v) for k, v in self.sections().items()}
        return {
            "paper_id": self.paper_id,
            "evidence_count": len(self.evidences),
            "sections": by_section,
            "with_specific_objects": len(self.with_specific_objects()),
            "total_chars": sum(len(e.text) for e in self.evidences),
        }


def extract_evidence(
    pdf_path: str,
    *,
    paper_id: Optional[str] = None,
    min_chars: int = 120,
    max_chars: int = 2000,
) -> EvidenceRepository:
    """从 PDF 抽取 Gold Evidence 仓库。

    切分层级：章(Section) → 节(Subsection) → 段(Paragraph)。图题/表题单独成条，
    以便 L1 直接就某张图/某张表提问。
    """
    if not os.path.exists(pdf_path):
        raise EvidenceExtractionError(f"PDF 不存在：{pdf_path}")

    pid = paper_id or os.path.splitext(os.path.basename(pdf_path))[0]

    evidences: List[Evidence] = []
    sec_no = 0
    sub_no = 0
    para_no = 0
    section_title: Optional[str] = None
    subsection_title: Optional[str] = None
    in_tail = False

    # 待合并的段落缓冲：PDF 里一个自然段常被切成多个 block（跨列/跨页）。
    buf_text = ""
    buf_page = None

    def flush() -> None:
        """把缓冲区的段落定稿为一条 Evidence。"""
        nonlocal buf_text, buf_page, para_no
        text = _clean_text(buf_text)
        buf_text = ""
        if len(text) < min_chars:
            return
        if len(text) > max_chars:
            # 超长段落按句子截断，保证不在词中间断开
            cut = text[:max_chars]
            last_stop = max(cut.rfind(". "), cut.rfind("。"))
            text = cut[: last_stop + 1] if last_stop > max_chars * 0.5 else cut
        para_no += 1
        figs, tabs, eqs = _extract_refs(text)
        evidences.append(
            Evidence(
                evidence_id=f"{pid}_s{sec_no:02d}_{sub_no:02d}_p{para_no:03d}",
                paper_id=pid,
                page=buf_page,
                section=section_title,
                subsection=subsection_title,
                paragraph_index=para_no,
                text=text,
                figure_refs=figs,
                table_refs=tabs,
                equation_refs=eqs,
                element_type="text",
            )
        )

    try:
        with fitz.open(pdf_path) as doc:
            for page_num, page in enumerate(doc, start=1):
                page_rect = page.rect
                blocks = page.get_text("dict", sort=True).get("blocks", [])

                for block in blocks:
                    if block.get("type") != 0:
                        continue

                    lines: List[str] = []
                    italic_first = False
                    for li, line in enumerate(block.get("lines", [])):
                        spans = line.get("spans", [])
                        lt = "".join(s.get("text", "") for s in spans).strip()
                        if not lt:
                            continue
                        if li == 0 and spans:
                            font = (spans[0].get("font") or "").lower()
                            italic_first = "ital" in font
                        lines.append(lt)
                    if not lines:
                        continue

                    raw = "\n".join(lines)
                    bbox = block.get("bbox", (0, 0, 0, 0))
                    if not _is_body_block(raw.strip(), bbox, page_rect):
                        continue

                    first_line = lines[0].strip()

                    # ---- 章标题 ----
                    m_sec = SECTION_PATTERN.match(first_line) or \
                        NUMERIC_SECTION_PATTERN.match(first_line)
                    if m_sec and len(lines) <= 2:
                        title = _clean_text(m_sec.group(2))
                        if any(t in title.upper() for t in TAIL_SECTIONS):
                            flush()
                            in_tail = True
                            continue
                        flush()
                        in_tail = False
                        num = m_sec.group(1)
                        sec_no = _roman_to_int(num) if num.isalpha() else int(float(num))
                        sub_no = 0
                        section_title = f"{num}. {title}"
                        subsection_title = None
                        continue

                    if in_tail:
                        continue

                    # ---- 节标题（斜体字母编号，或 x.y 数字编号）----
                    m_sub = SUBSECTION_PATTERN.match(first_line)
                    m_sub_num = NUMERIC_SUBSECTION_PATTERN.match(first_line)
                    if (m_sub and italic_first and len(lines) <= 2) or m_sub_num:
                        flush()
                        if m_sub_num:
                            subsection_title = _clean_text(first_line)
                            sub_no += 1
                        else:
                            letter = m_sub.group(1)
                            subsection_title = f"{letter}. {_clean_text(m_sub.group(2))}"
                            sub_no = ord(letter) - ord("A") + 1
                        continue

                    # ---- 文献条目：跳过（可能出现在 REFERENCES 之前的脚注）----
                    if BIB_ENTRY.match(first_line):
                        continue

                    # ---- 图题 / 表题：独立成条证据 ----
                    if FIGURE_CAPTION.match(first_line) or TABLE_CAPTION.match(first_line):
                        flush()
                        cap_text = _clean_text(raw)
                        # 图题通常较短，用独立的更低门槛（40 字符）避免全被丢掉
                        if len(cap_text) >= 40:
                            para_no += 1
                            figs, tabs, eqs = _extract_refs(cap_text)
                            is_fig = bool(FIGURE_CAPTION.match(first_line))
                            evidences.append(
                                Evidence(
                                    evidence_id=(
                                        f"{pid}_s{sec_no:02d}_{sub_no:02d}_p{para_no:03d}"
                                    ),
                                    paper_id=pid,
                                    page=page_num,
                                    section=section_title,
                                    subsection=subsection_title,
                                    paragraph_index=para_no,
                                    text=cap_text,
                                    figure_refs=figs or ([] if not is_fig else []),
                                    table_refs=tabs,
                                    equation_refs=eqs,
                                    element_type="caption",
                                )
                            )
                        continue

                    # ---- 正文段落：累积到缓冲 ----
                    if buf_page is None:
                        buf_page = page_num
                    cleaned = _clean_text(raw)
                    if buf_text:
                        buf_text += " " + cleaned
                    else:
                        buf_text = cleaned
                        buf_page = page_num

                    # 段落以句末标点收尾 → 定稿；否则继续等下一个 block（跨列续接）
                    if re.search(r"[.。!?！？]\s*$", cleaned) and len(buf_text) >= min_chars:
                        flush()
                        buf_page = None

            flush()

            # 表格单独抽取：数值型证据是 L1「具体参数」类问题的好素材
            _append_tables(doc, evidences, pid, min_chars)

    except EvidenceExtractionError:
        raise
    except Exception as exc:
        raise EvidenceExtractionError(f"PDF 解析失败：{exc!r}") from exc

    if not evidences:
        raise EvidenceExtractionError(
            f"未从 {pdf_path} 抽取到任何 Gold Evidence（可能是扫描版 PDF 或排版无法识别）"
        )

    repo = EvidenceRepository(pid, evidences)
    logger.info(
        "Gold Evidence 抽取完成：paper=%s 条数=%d 章节数=%d 含图表公式引用=%d",
        pid, len(evidences), len(repo.sections()), len(repo.with_specific_objects()),
    )
    return repo


def _append_tables(doc, evidences: List[Evidence], pid: str, min_chars: int) -> None:
    """把 PDF 表格转 markdown 追加为证据。表格失败仅告警，不影响正文证据。"""
    tbl_no = 0
    for page_num, page in enumerate(doc, start=1):
        try:
            finder = page.find_tables()
        except Exception:
            continue
        tables = getattr(finder, "tables", finder)
        for table in tables:
            try:
                data = table.extract()
            except Exception:
                continue
            rows = [
                [re.sub(r"\s+", " ", str(c or "")).strip() for c in row] for row in data
            ]
            rows = [r for r in rows if any(c for c in r)]
            if len(rows) < 2:
                continue
            md_lines = ["| " + " | ".join(r) + " |" for r in rows]
            sep = "| " + " | ".join(["---"] * len(rows[0])) + " |"
            md = "\n".join([md_lines[0], sep] + md_lines[1:])
            if len(md) < min_chars:
                continue
            tbl_no += 1
            evidences.append(
                Evidence(
                    evidence_id=f"{pid}_tbl_{tbl_no:02d}",
                    paper_id=pid,
                    page=page_num,
                    section="表格",
                    subsection=None,
                    paragraph_index=tbl_no,
                    text=md,
                    element_type="table",
                )
            )
