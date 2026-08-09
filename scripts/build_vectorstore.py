from sentence_transformers import SentenceTransformer
import faiss
import numpy as np
from typing import Dict, List, Any, Optional
from .utils import PPTState

# 使用轻量级中文模型（延迟加载：避免在 import 时阻塞 MCP 握手）
_EMBEDDING_MODEL: Optional[SentenceTransformer] = None


def get_embedding_model() -> SentenceTransformer:
    """首次调用时才加载模型，之后复用全局缓存，避免重复加载。"""
    global _EMBEDDING_MODEL
    if _EMBEDDING_MODEL is None:
        _EMBEDDING_MODEL = SentenceTransformer("shibing624/text2vec-base-chinese")
    return _EMBEDDING_MODEL

def build_vectorstore(state: PPTState) -> PPTState:
    """
    构建向量数据库，支持：
    - 优先使用 parse_pdf 生成的 vector_docs（包含图片/表格/公式的文本描述和元数据）
    - 若不存在，则回退到原有的文本 chunks（兼容旧流程）
    输出：更新 state["vectorstore"]，包含索引、文档ID、元数据列表等。
    """
    if state.get("error"):
        return state

    # 1. 准备待向量化的文档列表
    docs = state.get("vector_docs")
    if docs and isinstance(docs, list) and len(docs) > 0:
        # 使用结构化元素文档（含图片、表格、公式等）
        contents = [doc["content"] for doc in docs]
        doc_ids = [doc["id"] for doc in docs]
        metadatas = [doc.get("metadata", {}) for doc in docs]
    else:
        # 回退：仅使用纯文本块（兼容旧逻辑）
        chunks = state.get("chunks", [])
        if not chunks:
            state["error"] = "没有可用的文本块或结构化文档"
            return state
        contents = chunks
        doc_ids = [f"chunk_{i}" for i in range(len(chunks))]
        metadatas = [{} for _ in chunks]

    # 2. 向量化
    try:
        embeddings = get_embedding_model().encode(
            contents, 
            normalize_embeddings=True,   # 内积即余弦相似度
            show_progress_bar=False
        )
    except Exception as e:
        state["error"] = f"向量化失败: {str(e)}"
        return state

    dim = embeddings.shape[1]
    index = faiss.IndexFlatIP(dim)       # 内积相似度（已归一化）
    index.add(np.array(embeddings).astype('float32'))

    # 3. 存储到 state（保持与原有 vectorstore 结构兼容）
    state["vectorstore"] = {
        "index": index,
        "doc_ids": doc_ids,
        "documents": contents,           # 内容列表（与 doc_ids 顺序一致）
        "metadatas": metadatas,
        "model": get_embedding_model()   # 也可不存，节省空间
    }
    # 保留原有 chunks 字段（可能被后续节点使用），但不再重复存储向量
    return state