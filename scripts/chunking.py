"""父子块 + 语义分块的文本切分模块。

本模块是项目唯一的文本切分实现来源。切分策略分两级：

    父块（parent）：语义分块（SemanticChunker，按句向量距离找断点），
                    保留完整上下文，用于最终返回给 LLM。
    子块（child） ：在父块内部做递归字符切分（小块），
                    用于建立向量索引与 BM25 索引，提高匹配精度。

对外契约（供 parse_pdf / build_vectorstore 使用）：

    build_parent_child_chunks(text, config) -> ChunkResult
        .parents  -> List[dict]  {id, content, metadata}
        .children -> List[dict]  {id, parent_id, content, metadata}
        .warnings -> List[dict]  降级告警（分级，不抛异常）

设计约束（与 spec §5.5 的兼容要求一致）：
    - 任何依赖（langchain_experimental / 嵌入模型）缺失时都必须降级为
      递归字符切分，只写 warning，绝不抛异常终止解析。
    - 语义分块需要对每个句子做一次嵌入，成本随文本长度线性增长；
      因此对超长文档设置硬上限，超出后自动降级（见 _should_use_semantic）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence

# 中英文混排的递归切分分隔符（从粗到细），中文标点必须显式列出，
# 否则默认分隔符只有 "\n\n"/"\n"/" "/""，中文长段会被硬切在词中间。
CJK_SEPARATORS: List[str] = [
    "\n\n", "\n", "。", "！", "？", "；", "…", ".", "!", "?", ";", "，", ",", " ", "",
]

# 语义分块的句子边界：兼容中文标点与英文句末，避免默认正则 `(?<=[.?!])\s+`
# 对中文完全失效（中文句子之间通常没有空白符）。
SENTENCE_SPLIT_REGEX = r"(?<=[。！？；!?;\n])\s*"

# 默认切分参数。父块远大于子块是父子块策略的关键：
# 子块负责"被检索到"，父块负责"提供足够上下文"。
DEFAULT_CHUNKING_CONFIG: Dict[str, Any] = {
    "mode": "parent_child_semantic",   # parent_child_semantic | fixed
    "parent_chunk_size": 1000,         # 父块目标字符数（语义块超限时按此二次切分）
    "parent_chunk_overlap": 100,
    "child_chunk_size": 200,           # 子块字符数（用于向量/BM25 索引）
    "child_chunk_overlap": 20,
    "semantic": {
        "enabled": True,
        "breakpoint_threshold_type": "percentile",
        "breakpoint_threshold_amount": 90,
        "buffer_size": 1,
        "min_chunk_size": 200,         # 过短的语义块与相邻块合并
        "max_text_chars": 120_000,     # 超过此长度放弃语义分块（成本保护）
    },
    # 兼容旧配置键：仍被读取，作为 fixed 模式与降级路径的参数
    "chunk_size": 500,
    "overlap": 50,
}


@dataclass
class ChunkResult:
    """父子块切分结果。"""

    parents: List[Dict[str, Any]] = field(default_factory=list)
    children: List[Dict[str, Any]] = field(default_factory=list)
    warnings: List[Dict[str, Any]] = field(default_factory=list)
    strategy: str = "parent_child_semantic"

    @property
    def parent_texts(self) -> List[str]:
        """父块纯文本列表 —— 即旧 state["chunks"] 的 List[str] 契约。"""
        return [p["content"] for p in self.parents]


# ============================================================================
# 嵌入适配器：统一到 bge-m3（scripts/embeddings.py）
# ============================================================================
def _coerce_embeddings(obj: Any) -> Any:
    """把传入对象规整为 LangChain `Embeddings`。

    - 已实现 embed_documents 的对象（如 bge-m3 的 Embeddings）：原样返回。
    - 仅有 encode 的裸 SentenceTransformer：用 SentenceTransformerEmbeddings 适配。
    这样既兼容旧的“工厂返回裸模型”调用方式，又允许直接传 bge-m3 Embeddings。
    """
    if obj is None:
        return None
    if hasattr(obj, "embed_documents"):
        return obj
    if hasattr(obj, "encode"):
        return SentenceTransformerEmbeddings(obj)
    return obj


class SentenceTransformerEmbeddings:
    """将裸 SentenceTransformer 适配为 LangChain `Embeddings` 接口。

    语义分块器（SemanticChunker）只依赖 `embed_documents`/`embed_query`。
    正常路径下嵌入由 scripts/embeddings.get_embeddings() 提供（bge-m3），
    此适配器仅用于兼容“工厂直接返回裸模型”的旧调用方式。
    """

    def __init__(self, model: Any) -> None:
        self._model = model

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        vectors = self._model.encode(
            list(texts), normalize_embeddings=True, show_progress_bar=False
        )
        return [list(map(float, v)) for v in vectors]

    def embed_query(self, text: str) -> List[float]:
        return self.embed_documents([text])[0]


# ============================================================================
# 主入口
# ============================================================================
def build_parent_child_chunks(
    text: str,
    config: Optional[Dict[str, Any]] = None,
    embeddings: Optional[Any] = None,
    embedding_model_factory: Optional[Callable[[], Any]] = None,
) -> ChunkResult:
    """把长文本切成父子块。

    参数:
        text                    : 全文（多页拼接后的文本）
        config                  : 切分配置，缺省键用 DEFAULT_CHUNKING_CONFIG 补齐
        embeddings              : 已构造好的 LangChain Embeddings（可选）
        embedding_model_factory : 延迟构造嵌入模型的工厂（可选），
                                  仅在确实要做语义分块时才调用，避免无谓加载模型。

    返回: ChunkResult。任何失败都降级并记入 warnings，不抛异常。
    """
    cfg = _merge_chunking_config(config)
    result = ChunkResult()

    if not text or not text.strip():
        result.strategy = "empty"
        return result

    # ---- 第一级：父块 ----
    parent_texts, strategy = _split_parents(text, cfg, embeddings, embedding_model_factory, result.warnings)
    result.strategy = strategy

    # ---- 第二级：子块（在每个父块内部切分，保证 parent_id 归属明确）----
    child_splitter = _make_recursive_splitter(
        cfg["child_chunk_size"], cfg["child_chunk_overlap"], result.warnings
    )

    for p_idx, p_text in enumerate(parent_texts):
        parent_id = f"parent_{p_idx:04d}"
        result.parents.append({
            "id": parent_id,
            "content": p_text,
            "metadata": {
                "parent_index": p_idx,
                "char_count": len(p_text),
                "chunk_strategy": strategy,
            },
        })

        pieces = _split_one(child_splitter, p_text, cfg["child_chunk_size"], cfg["child_chunk_overlap"])
        for c_idx, c_text in enumerate(pieces):
            if not c_text.strip():
                continue
            result.children.append({
                "id": f"{parent_id}_child_{c_idx:04d}",
                "parent_id": parent_id,
                "content": c_text,
                "metadata": {
                    "parent_index": p_idx,
                    "child_index": c_idx,
                    "char_count": len(c_text),
                    "chunk_strategy": strategy,
                },
            })

    return result


def split_documents_parent_child(
    docs: Sequence[Dict[str, Any]],
    config: Optional[Dict[str, Any]] = None,
    embeddings: Optional[Any] = None,
    embedding_model_factory: Optional[Callable[[], Any]] = None,
) -> ChunkResult:
    """对已结构化的元素文档（parse_pdf 的 vector_docs）做父子块切分。

    与 build_parent_child_chunks 的区别：这里每个输入文档自带 id/metadata，
    需要保留来源信息（页码、元素类型、关系等），因此逐文档切分而非全文拼接。
    短文档（如图题、公式）本身即一个父块，不再语义切分。
    """
    cfg = _merge_chunking_config(config)
    result = ChunkResult(strategy="parent_child_semantic_elementwise")

    child_splitter = _make_recursive_splitter(
        cfg["child_chunk_size"], cfg["child_chunk_overlap"], result.warnings
    )
    parent_max = cfg["parent_chunk_size"]
    lazy_embeddings = _LazyEmbeddings(embeddings, embedding_model_factory, result.warnings)

    for doc in docs:
        content = (doc.get("content") or "").strip()
        if not content:
            continue
        source_id = doc.get("id") or f"doc_{len(result.parents):04d}"
        base_meta = dict(doc.get("metadata") or {})
        base_meta.setdefault("element_type", doc.get("type"))
        base_meta["source_element_id"] = source_id

        # 只有明显超过父块尺寸的长正文才值得语义切分；
        # 表格/公式/图题等短元素保持整体，避免破坏其结构语义。
        if len(content) > parent_max and doc.get("type") in ("text", "heading", None):
            parent_texts, strategy = _split_parents(
                content, cfg, lazy_embeddings.get(len(content)), None, result.warnings
            )
        else:
            parent_texts, strategy = [content], "atomic_element"

        for p_idx, p_text in enumerate(parent_texts):
            parent_id = source_id if len(parent_texts) == 1 else f"{source_id}_p{p_idx:02d}"
            result.parents.append({
                "id": parent_id,
                "content": p_text,
                "metadata": {**base_meta, "chunk_strategy": strategy, "char_count": len(p_text)},
            })
            pieces = _split_one(child_splitter, p_text, cfg["child_chunk_size"], cfg["child_chunk_overlap"])
            for c_idx, c_text in enumerate(pieces):
                if not c_text.strip():
                    continue
                result.children.append({
                    "id": f"{parent_id}_child_{c_idx:04d}",
                    "parent_id": parent_id,
                    "content": c_text,
                    "metadata": {
                        **base_meta,
                        "chunk_strategy": strategy,
                        "child_index": c_idx,
                        "char_count": len(c_text),
                    },
                })

    return result


# ============================================================================
# 父块切分：语义分块优先，失败/超限则降级为递归字符切分
# ============================================================================
def _split_parents(text, cfg, embeddings, embedding_model_factory, warnings):
    """返回 (parent_texts, strategy)。"""
    if cfg.get("mode") == "fixed":
        return _recursive_split(text, cfg, warnings), "fixed_recursive"

    sem = cfg["semantic"]
    if not sem.get("enabled", True):
        return _recursive_split(text, cfg, warnings), "recursive"

    if not _should_use_semantic(text, sem, warnings):
        return _recursive_split(text, cfg, warnings), "recursive_fallback_size"

    emb = _coerce_embeddings(embeddings)
    if emb is None and embedding_model_factory is not None:
        try:
            emb = _coerce_embeddings(embedding_model_factory())
        except Exception as e:
            warnings.append(_warn("EMBEDDING_MODEL_UNAVAILABLE",
                                  f"语义分块所需嵌入模型加载失败，降级为递归字符切分: {e}", e))
            emb = None
    if emb is None:
        return _recursive_split(text, cfg, warnings), "recursive_fallback_no_embeddings"

    try:
        from langchain_experimental.text_splitter import SemanticChunker
    except Exception as e:
        warnings.append(_warn("SEMANTIC_CHUNKER_UNAVAILABLE",
                              f"langchain_experimental 不可用，降级为递归字符切分: {e}", e))
        return _recursive_split(text, cfg, warnings), "recursive_fallback_no_semantic"

    try:
        splitter = SemanticChunker(
            embeddings=emb,
            breakpoint_threshold_type=sem["breakpoint_threshold_type"],
            breakpoint_threshold_amount=sem["breakpoint_threshold_amount"],
            buffer_size=sem["buffer_size"],
            sentence_split_regex=SENTENCE_SPLIT_REGEX,
        )
        semantic_chunks = [c for c in splitter.split_text(text) if c and c.strip()]
    except Exception as e:
        warnings.append(_warn("SEMANTIC_CHUNKING_FAILED",
                              f"语义分块执行失败，降级为递归字符切分: {e}", e))
        return _recursive_split(text, cfg, warnings), "recursive_fallback_semantic_error"

    if not semantic_chunks:
        return _recursive_split(text, cfg, warnings), "recursive_fallback_empty_semantic"

    merged = _merge_short_chunks(semantic_chunks, sem.get("min_chunk_size", 0), cfg["parent_chunk_size"])
    bounded = _enforce_max_size(merged, cfg, warnings)
    return bounded, "semantic"


def _should_use_semantic(text: str, sem: Dict[str, Any], warnings) -> bool:
    """语义分块要为每个句子算一次向量，超长文本成本不可接受，故设硬上限。"""
    limit = sem.get("max_text_chars") or 0
    if limit and len(text) > limit:
        warnings.append(_warn(
            "SEMANTIC_CHUNKING_SKIPPED",
            f"全文长度 {len(text)} 超过语义分块上限 {limit}，降级为递归字符切分。",
        ))
        return False
    return True


def _merge_short_chunks(chunks: List[str], min_size: int, max_size: int) -> List[str]:
    """把过短的语义块并入前一块，避免出现大量碎片父块。"""
    if min_size <= 0:
        return chunks
    merged: List[str] = []
    for chunk in chunks:
        if merged and len(chunk) < min_size and len(merged[-1]) + len(chunk) <= max_size * 1.5:
            merged[-1] = f"{merged[-1]}\n{chunk}"
        else:
            merged.append(chunk)
    return merged


def _enforce_max_size(chunks: List[str], cfg, warnings) -> List[str]:
    """语义块可能远超父块目标尺寸，对超限块做一次递归字符切分。"""
    hard_max = int(cfg["parent_chunk_size"] * 1.5)
    splitter = _make_recursive_splitter(cfg["parent_chunk_size"], cfg["parent_chunk_overlap"], warnings)
    out: List[str] = []
    for chunk in chunks:
        if len(chunk) <= hard_max:
            out.append(chunk)
            continue
        out.extend(_split_one(splitter, chunk, cfg["parent_chunk_size"], cfg["parent_chunk_overlap"]))
    return [c for c in out if c and c.strip()]


def _recursive_split(text: str, cfg, warnings) -> List[str]:
    size = cfg.get("parent_chunk_size") or cfg.get("chunk_size", 500)
    overlap = cfg.get("parent_chunk_overlap") or cfg.get("overlap", 50)
    splitter = _make_recursive_splitter(size, overlap, warnings)
    return [c for c in _split_one(splitter, text, size, overlap) if c and c.strip()]


# ============================================================================
# 切分器构造与降级
# ============================================================================
def _make_recursive_splitter(chunk_size: int, chunk_overlap: int, warnings) -> Optional[Any]:
    """构造 RecursiveCharacterTextSplitter；不可用时返回 None（调用方走纯字符切分）。"""
    try:
        from langchain_text_splitters import RecursiveCharacterTextSplitter
    except Exception as e:
        warnings.append(_warn("TEXT_SPLITTER_UNAVAILABLE",
                              f"langchain_text_splitters 不可用，降级为定长字符切分: {e}", e))
        return None
    try:
        return RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separators=CJK_SEPARATORS,
            keep_separator=True,
        )
    except Exception as e:
        warnings.append(_warn("TEXT_SPLITTER_INIT_FAILED", str(e), e))
        return None


def _split_one(splitter, text: str, chunk_size: int, overlap: int) -> List[str]:
    if splitter is None:
        return _fixed_char_split(text, chunk_size, overlap)
    try:
        return splitter.split_text(text)
    except Exception:
        return _fixed_char_split(text, chunk_size, overlap)


def _fixed_char_split(text: str, chunk_size: int, overlap: int) -> List[str]:
    """最后的兜底：原项目的定长字符切分逻辑（滑窗 + 重叠）。"""
    if chunk_size <= 0:
        return [text]
    step = max(1, chunk_size - max(0, overlap))
    chunks, start = [], 0
    while start < len(text):
        chunks.append(text[start:start + chunk_size])
        start += step
    return chunks


class _LazyEmbeddings:
    """按需构造嵌入对象，并缓存结果（含失败缓存，避免反复重试加载模型）。"""

    def __init__(self, embeddings, factory, warnings):
        self._embeddings = _coerce_embeddings(embeddings)
        self._factory = factory
        self._warnings = warnings
        self._tried = embeddings is not None

    def get(self, _hint_len: int = 0):
        if self._tried or self._factory is None:
            return self._embeddings
        self._tried = True
        try:
            self._embeddings = _coerce_embeddings(self._factory())
        except Exception as e:
            self._warnings.append(_warn("EMBEDDING_MODEL_UNAVAILABLE",
                                        f"嵌入模型加载失败，语义分块降级: {e}", e))
            self._embeddings = None
        return self._embeddings


# ============================================================================
# 配置与告警工具
# ============================================================================
def _merge_chunking_config(config: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """用默认值补齐缺失键，同时兼容旧的 chunk_size/overlap 配置。"""
    import copy

    cfg = copy.deepcopy(DEFAULT_CHUNKING_CONFIG)
    if not isinstance(config, dict):
        return cfg
    for k, v in config.items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        elif v is not None:
            cfg[k] = v
    return cfg


def _warn(code: str, message: str, exc: Optional[BaseException] = None) -> Dict[str, Any]:
    return {
        "code": code,
        "message": message,
        "page": None,
        "element_id": None,
        "exception_type": type(exc).__name__ if exc is not None else None,
    }


# ============================================================================
# 中文友好的 BM25 分词（供 retrieval 模块复用，放在此处以便切分/检索共享口径）
# ============================================================================
_TOKEN_PATTERN = re.compile(r"[a-zA-Z0-9_]+")


def tokenize_for_bm25(text: str) -> List[str]:
    """BM25 分词：中文用 jieba，缺失时退化为单字切分 + 英文词。

    关键点：中文必须切词或切字，否则 BM25 只能按空白切分，
    整段中文会变成一个 token，关键词召回完全失效。
    """
    if not text:
        return []
    lowered = text.lower()
    try:
        import jieba

        tokens = [t.strip() for t in jieba.lcut(lowered) if t.strip()]
        if tokens:
            return tokens
    except Exception:
        pass
    tokens = _TOKEN_PATTERN.findall(lowered)
    tokens.extend(ch for ch in lowered if "一" <= ch <= "鿿")
    return tokens
