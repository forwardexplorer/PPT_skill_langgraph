"""混合检索模块：Milvus 向量检索 + BM25 关键词检索，经 LangChain EnsembleRetriever 融合。

检索链路与父子块切分严格对应：

    query
      ├─ 向量检索  : Milvus 在【子块】向量库上做 COSINE 检索        -> 子块候选
      ├─ BM25 检索 : BM25Retriever 在【子块】语料上做关键词检索     -> 子块候选
      ├─ 融合      : EnsembleRetriever 用 RRF（倒数排名融合）合并两路 -> 融合排序子块
      └─ 父块归并  : 命中子块上卷到所属【父块】，返回父块完整上下文

为什么用 EnsembleRetriever 而不再自研融合：
    需求 §2.3 明确要求优先使用成熟现成组件、禁止重复造轮子。
    EnsembleRetriever 内置 RRF 融合，量纲无关、无需手工 min-max 归一化，
    是 LangChain 官方的混合检索标准做法。

为什么在子块上检索、返回父块：子块短、语义集中，向量与关键词匹配都更准；
父块长、上下文完整，交给 LLM 时信息不残缺。这就是父子块策略的核心收益。

对外接口（供 generate_outline 等上层节点调用，签名保持不变）：
    hybrid_search(vectorstore, query, k=5, ...) -> List[dict]   # 父块级结果
    retrieve_context(vectorstore, query, k=5, ...) -> str       # 拼好的上下文文本
    build_ensemble_retriever(milvus_vs, child_documents, ...)   # 供 build_vectorstore 调用

对旧结构（含 index/documents/model 的 FAISS 字典）向后兼容：
    检测到缺少 retriever 时，退化为“直接用 vectorstore 的向量检索”。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from langchain_core.documents import Document

from .chunking import tokenize_for_bm25

# 融合权重：向量 0.6 / BM25 0.4。向量权重更高是因为本项目查询多为语义描述
# （“主要内容 关键观点”），但保留 BM25 以精确命中专有名词、公式编号、指标名。
DEFAULT_VECTOR_WEIGHT = 0.6
DEFAULT_BM25_WEIGHT = 0.4

# 候选池倍数：融合前每路多取一些子块，避免两路交集过小导致融合退化。
FETCH_MULTIPLIER = 6
MIN_FETCH = 20


# ============================================================================
# 检索器构建（供 build_vectorstore 调用）
# ============================================================================
def build_ensemble_retriever(
    milvus_vectorstore: Any,
    child_documents: Sequence[Document],
    vector_weight: float = DEFAULT_VECTOR_WEIGHT,
    bm25_weight: float = DEFAULT_BM25_WEIGHT,
    fetch_k: int = MIN_FETCH,
) -> Any:
    """构建 EnsembleRetriever（Milvus 向量 + BM25 关键词）。

    - 向量分支：Milvus.as_retriever()，COSINE 相似度。
    - BM25 分支：BM25Retriever，preprocess_func 用项目统一的中文分词
      （tokenize_for_bm25），否则整段中文会被当成一个 token，关键词召回失效。
    两路都在【子块】语料上，行号/文档口径一致。
    """
    from langchain_classic.retrievers import EnsembleRetriever
    from langchain_community.retrievers import BM25Retriever

    vector_retriever = milvus_vectorstore.as_retriever(search_kwargs={"k": fetch_k})

    bm25_retriever = BM25Retriever.from_documents(
        list(child_documents),
        preprocess_func=tokenize_for_bm25,
    )
    bm25_retriever.k = fetch_k

    return EnsembleRetriever(
        retrievers=[vector_retriever, bm25_retriever],
        weights=[vector_weight, bm25_weight],
    )


# ============================================================================
# 主检索入口
# ============================================================================
def hybrid_search(
    vectorstore: Dict[str, Any],
    query: str,
    k: int = 5,
    return_dicts: bool = True,
    **kwargs: Any,
) -> List[Any]:
    """混合检索：EnsembleRetriever 融合后，将命中子块上卷为 top-k 父块。

    参数:
        vectorstore  : build_vectorstore 产出的字典（backend="milvus"）
        query        : 查询串
        k            : 返回父块数量
        return_dicts : True 返回 dict 列表（默认）

    返回: 按融合排名的父块列表。vectorstore 缺失或检索异常时返回 []。
    """
    if not vectorstore or not query:
        return []

    child_docs = _retrieve_children(vectorstore, query, k)
    if not child_docs:
        return []

    parents = _rollup_to_parents(vectorstore, child_docs, k)
    return [p for p in parents] if return_dicts else parents


def retrieve_context(
    vectorstore: Dict[str, Any],
    query: str,
    k: int = 5,
    separator: str = "\n\n",
    max_chars: Optional[int] = None,
    **kwargs: Any,
) -> str:
    """检索并拼接为可直接注入 prompt 的上下文文本。

    上层节点（如 generate_outline）最常用的入口：签名保持
    (vectorstore, query, k)，返回 str，替换调用方时无需改动结构。
    """
    docs = hybrid_search(vectorstore, query, k=k, **kwargs)
    parts: List[str] = []
    total = 0
    for d in docs:
        content = (d.get("content") or "").strip() if isinstance(d, dict) else str(d)
        if not content:
            continue
        if max_chars is not None and total + len(content) > max_chars:
            remain = max_chars - total
            if remain > 0:
                parts.append(content[:remain])
            break
        parts.append(content)
        total += len(content)
    return separator.join(parts)


# ============================================================================
# 单路 / 融合检索：优先用预建的 EnsembleRetriever
# ============================================================================
def _retrieve_children(vectorstore: Dict[str, Any], query: str, k: int) -> List[Document]:
    """返回融合排序后的子块 Document 列表（已按相关度降序、去重）。"""
    fetch_k = max(MIN_FETCH, k * FETCH_MULTIPLIER)

    retriever = vectorstore.get("retriever")
    if retriever is not None:
        try:
            return retriever.invoke(query)
        except Exception:
            pass  # 融合检索异常时退化到纯向量检索

    # 退化路径：直接用 Milvus 向量库检索（无 BM25 融合）
    milvus_vs = vectorstore.get("vectorstore")
    if milvus_vs is not None and hasattr(milvus_vs, "similarity_search"):
        try:
            return milvus_vs.similarity_search(query, k=fetch_k)
        except Exception:
            return []
    return []


# ============================================================================
# 子块 -> 父块归并
# ============================================================================
def _rollup_to_parents(
    vectorstore: Dict[str, Any], child_docs: List[Document], k: int
) -> List[Dict[str, Any]]:
    """把命中的子块上卷为父块，保留 EnsembleRetriever 的融合排名顺序。

    融合结果已按相关度降序，故父块按“其首个命中子块的排名”定序；
    同一父块的后续命中子块只登记 matched_children，不改变父块位置。
    """
    child_to_parent: Dict[str, str] = vectorstore.get("child_to_parent") or {}
    docstore: Dict[str, dict] = vectorstore.get("docstore") or {}

    ordered: List[str] = []
    agg: Dict[str, Dict[str, Any]] = {}

    for doc in child_docs:
        child_id = (doc.metadata or {}).get("child_id") or (doc.metadata or {}).get("parent_id")
        parent_id = child_to_parent.get(child_id) if child_id else None

        if parent_id and parent_id in docstore:
            parent = docstore[parent_id]
            content = parent.get("content", "")
            metadata = parent.get("metadata", {})
        else:
            # 无父块信息：直接返回命中的子块本身
            parent_id = child_id or f"doc_{len(ordered)}"
            content = doc.page_content
            metadata = doc.metadata or {}

        existing = agg.get(parent_id)
        if existing is None:
            agg[parent_id] = {
                "id": parent_id,
                "content": content,
                "metadata": metadata,
                "matched_children": [child_id] if child_id else [],
            }
            ordered.append(parent_id)
        elif child_id:
            existing["matched_children"].append(child_id)

        if len(ordered) >= k:
            break

    return [agg[p] for p in ordered[:k]]


# ============================================================================
# BM25 分词复用（向后兼容旧导入：build_bm25_index 仍被个别旧代码引用）
# ============================================================================
def build_bm25_index(contents: Sequence[str]) -> Dict[str, Any]:
    """[已弃用] 旧的自研 BM25 索引入口。

    混合检索现由 EnsembleRetriever + BM25Retriever 承担（见 build_ensemble_retriever），
    本函数仅为兼容可能残留的旧导入而保留，返回分词后的语料。
    """
    return {"corpus_tokens": [tokenize_for_bm25(c) for c in contents], "backend": "deprecated"}
