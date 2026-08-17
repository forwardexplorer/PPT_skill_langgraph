"""向量库构建节点：父子块索引 + Milvus 向量检索 + BM25 关键词检索。

索引结构（父子块策略，保持不变）：
    - 向量索引 / BM25 索引都建立在【子块】上：子块短、语义集中，匹配更准。
    - 父块原文存于内存 docstore：检索命中子块后上卷返回父块，保证上下文完整。

与旧实现（FAISS + 自研融合）的差异：
    - 嵌入：bge-m3（scripts/embeddings），中英文/长文本质量更高。
    - 向量库：FAISS 内存索引 -> Milvus 服务（scripts/utils.MILVUS_* 配置）。
    - 混合检索：自研 min-max 融合 -> LangChain EnsembleRetriever（见 scripts/retrieval）。

state["vectorstore"] 结构（对上层保持“字典”形态，字段随迁移调整）：
    backend         : "milvus"
    vectorstore     : langchain_milvus.Milvus 实例（子块向量库）
    retriever       : EnsembleRetriever（向量 + BM25），检索时直接调用
    embeddings      : bge-m3 Embeddings（供 query 向量化 / 复用）
    child_documents : List[langchain_core.documents.Document]  子块（BM25 语料）
    docstore        : {parent_id: {"content":..., "metadata":...}}  父块原文
    child_to_parent : {child_id: parent_id}
    parent_ids      : List[str]
    collection_name : str   Milvus collection 名
    chunk_strategy  : str   实际生效的切分策略

上层节点不直接读 index/documents，而应调用
scripts/retrieval.hybrid_search / retrieve_context 获取父块上下文。
"""

from typing import Any, Dict, List, Optional

from langchain_core.documents import Document

from .chunking import split_documents_parent_child
from .embeddings import get_embeddings
from .retrieval import build_ensemble_retriever
from .utils import (
    MILVUS_COLLECTION,
    MILVUS_DB_NAME,
    MILVUS_TOKEN,
    MILVUS_URI,
    PPTState,
)

# Milvus 元数据只保留检索/上卷必需的扁平字段，避免嵌套结构（relations 等）
# 撑爆 collection schema；父块完整元数据留在内存 docstore 中。
_MILVUS_META_KEYS = ("child_id", "parent_id", "chunk_strategy", "page", "element_type")


def _milvus_connection_args() -> Dict[str, Any]:
    args: Dict[str, Any] = {"uri": MILVUS_URI, "db_name": MILVUS_DB_NAME}
    if MILVUS_TOKEN:
        args["token"] = MILVUS_TOKEN
    return args


def build_vectorstore(state: PPTState) -> PPTState:
    """构建向量数据库（父子块 + Milvus 向量 + BM25，混合检索）。

    输入优先级（与旧实现一致）：
    1. state["vector_docs"]（parse_pdf 的结构化元素）-> 逐元素父子块切分
    2. state["text_parents"] / state["text_children"]（已切好的全文父子块）
    3. state["chunks"]（纯文本块）-> 视作父块，再切子块

    输出：更新 state["vectorstore"]（结构见模块 docstring）。
    """
    if state.get("error"):
        return state

    warnings: List[Dict[str, Any]] = []

    # 1. 组装父子块
    try:
        parents, children, strategy = _collect_parent_child(state, warnings)
    except Exception as e:
        state["error"] = f"父子块构建失败: {str(e)}"
        return state

    if not children:
        state["error"] = "没有可用的文本块或结构化文档"
        return state

    # 2. 子块转 LangChain Document（向量库与 BM25 共用同一份语料，行号口径一致）
    child_documents = [
        Document(page_content=c["content"], metadata=_flat_child_meta(c))
        for c in children
    ]

    # 3. 嵌入模型（bge-m3）
    try:
        embeddings = get_embeddings()
    except Exception as e:
        state["error"] = f"嵌入模型初始化失败: {str(e)}"
        return state

    # 4. 写入 Milvus（子块向量库）。drop_old=True 保证每次构建是干净的 collection，
    #    避免上一次运行的残留向量污染本次检索。
    try:
        from langchain_milvus import Milvus

        vectorstore = Milvus.from_documents(
            documents=child_documents,
            embedding=embeddings,
            collection_name=MILVUS_COLLECTION,
            connection_args=_milvus_connection_args(),
            drop_old=True,
            auto_id=True,
            index_params={"metric_type": "COSINE", "index_type": "AUTOINDEX"},
        )
    except Exception as e:
        state["error"] = (
            f"Milvus 向量库写入失败（请确认 Milvus 服务已启动，MILVUS_URI={MILVUS_URI}）: {str(e)}"
        )
        return state

    # 5. 构建混合检索器：Milvus 向量检索 + BM25 关键词检索（LangChain EnsembleRetriever）
    try:
        retriever = build_ensemble_retriever(vectorstore, child_documents)
    except Exception as e:
        retriever = None
        warnings.append({
            "code": "ENSEMBLE_RETRIEVER_FAILED",
            "message": f"混合检索器构建失败，将退化为纯向量检索: {e}",
            "page": None, "element_id": None, "exception_type": type(e).__name__,
        })

    # 6. 存入 state（父块 docstore / child_to_parent 留在内存，供子块->父块上卷）
    state["vectorstore"] = {
        "backend": "milvus",
        "vectorstore": vectorstore,
        "retriever": retriever,
        "embeddings": embeddings,
        "child_documents": child_documents,
        "docstore": {p["id"]: {"content": p["content"], "metadata": p.get("metadata", {})}
                     for p in parents},
        "child_to_parent": {c["id"]: c["parent_id"] for c in children},
        "parent_ids": [p["id"] for p in parents],
        "collection_name": MILVUS_COLLECTION,
        "chunk_strategy": strategy,
    }

    if warnings:
        state.setdefault("warnings", [])
        state["warnings"].extend(warnings)

    return state


def _flat_child_meta(child: Dict[str, Any]) -> Dict[str, Any]:
    """从子块中抽取写入 Milvus 的扁平元数据（child_id 必带，用于上卷父块）。"""
    meta = child.get("metadata", {}) or {}
    flat: Dict[str, Any] = {
        "child_id": child["id"],
        "parent_id": child.get("parent_id", ""),
    }
    for k in _MILVUS_META_KEYS:
        if k in ("child_id", "parent_id"):
            continue
        v = meta.get(k)
        if v is None:
            continue
        # Milvus 动态字段要求标量类型，非标量一律转字符串
        flat[k] = v if isinstance(v, (str, int, float, bool)) else str(v)
    return flat


def _collect_parent_child(state: PPTState, warnings: List[Dict[str, Any]]):
    """按输入优先级组装 (parents, children, strategy)。"""
    parser_config = state.get("parser_config") or {}
    chunk_config = parser_config.get("chunking") if isinstance(parser_config, dict) else None

    # 优先级 1：结构化元素文档 —— 逐元素切分以保留页码/类型/关系元数据
    docs = state.get("vector_docs")
    if docs and isinstance(docs, list):
        result = split_documents_parent_child(
            docs, config=chunk_config, embedding_model_factory=get_embeddings
        )
        warnings.extend(result.warnings)
        if result.children:
            return result.parents, result.children, result.strategy

    # 优先级 2：parse_pdf 已切好的全文父子块，直接复用，避免重复切分
    parents = state.get("text_parents")
    children = state.get("text_children")
    if parents and children:
        return list(parents), list(children), state.get("chunk_strategy", "parent_child_semantic")

    # 优先级 3：仅有纯文本 chunks（旧流程）—— 视为父块，就地切出子块
    chunks = state.get("chunks") or []
    if not chunks:
        return [], [], "empty"

    from .chunking import _merge_chunking_config, _make_recursive_splitter, _split_one

    cfg = _merge_chunking_config(chunk_config)
    splitter = _make_recursive_splitter(cfg["child_chunk_size"], cfg["child_chunk_overlap"], warnings)
    parents_out, children_out = [], []
    for i, text in enumerate(chunks):
        parent_id = f"chunk_{i}"
        parents_out.append({
            "id": parent_id,
            "content": text,
            "metadata": {"parent_index": i, "char_count": len(text)},
        })
        pieces = _split_one(splitter, text, cfg["child_chunk_size"], cfg["child_chunk_overlap"])
        for j, piece in enumerate(pieces):
            if not piece.strip():
                continue
            children_out.append({
                "id": f"{parent_id}_child_{j:04d}",
                "parent_id": parent_id,
                "content": piece,
                "metadata": {"parent_index": i, "child_index": j},
            })
    return parents_out, children_out, "legacy_chunks_parent_child"
