"""bge-m3 嵌入统一入口。

本模块是项目唯一的嵌入向量来源，产出符合 LangChain `Embeddings` 接口的对象，
供以下三处复用同一份向量口径：
    - 语义分块 SemanticChunker（scripts/chunking.py）
    - 向量库写入 Milvus（scripts/build_vectorstore.py）
    - 混合检索的向量分支（scripts/retrieval.py，经 Milvus 检索间接使用）

为什么统一到 bge-m3：
    bge-m3 面向中英文混排与长文本，单模型同时提供高质量稠密向量，
    检索精度在多语言场景显著优于原先的 bge-small-zh，满足需求 §2.1。

两种后端（按优先级）：
    1. API 后端（首选）：任何 OpenAI 兼容的 bge-m3 Embedding 服务
       （如 SiliconFlow 的 `BAAI/bge-m3`、DashScope 兼容端点）。
       通过环境变量启用，无需本地下载 2GB+ 模型。
    2. 本地后端（离线兜底）：sentence-transformers 加载 `BAAI/bge-m3`。
       无网络/无 API-Key 时自动启用；首次运行会下载权重。

对外契约：
    get_embeddings() -> Embeddings   进程级单例，线程内复用
    EMBED_DIM = 1024                 bge-m3 稠密向量维度（建 Milvus collection 用）

任一后端不可用时，会尝试下一个后端；全部失败才抛出 RuntimeError，
由调用方（build_vectorstore）转成 state["error"]，不静默降级到别的模型。
"""

from __future__ import annotations

import os
from typing import List, Optional

from langchain_core.embeddings import Embeddings

# bge-m3 稠密向量固定为 1024 维；建 Milvus collection 的 dim 必须与此一致。
EMBED_DIM = 1024

# 本地模型 ID（sentence-transformers / HuggingFace 命名）。
# 注意：旧代码里的 "bge-m3" 不是合法的 HF 仓库名，会静默失败并回退到
# bge-small-zh —— 这正是本次要修复的根因，故这里用完整仓库名。
LOCAL_MODEL_ID = os.getenv("EMBEDDING_LOCAL_MODEL", "BAAI/bge-m3")

# API 后端配置（OpenAI 兼容）。EMBEDDING_API_KEY 存在即启用 API 后端。
_API_KEY = os.getenv("EMBEDDING_API_KEY")
_API_BASE = os.getenv("EMBEDDING_API_BASE", "https://api.siliconflow.cn/v1")
_API_MODEL = os.getenv("EMBEDDING_MODEL", "BAAI/bge-m3")

_EMBEDDINGS: Optional[Embeddings] = None


def get_embeddings() -> Embeddings:
    """返回进程级唯一的 bge-m3 Embeddings 单例。

    首次调用时按 API -> 本地 的顺序构造；成功后缓存复用，
    避免重复建连或重复加载本地模型。
    """
    global _EMBEDDINGS
    if _EMBEDDINGS is not None:
        return _EMBEDDINGS

    errors: List[str] = []

    if _API_KEY:
        try:
            _EMBEDDINGS = _build_api_embeddings()
            return _EMBEDDINGS
        except Exception as e:  # noqa: BLE001 — 汇总所有后端错误后统一抛出
            errors.append(f"API({_API_MODEL}@{_API_BASE}): {e}")

    try:
        _EMBEDDINGS = _build_local_embeddings()
        return _EMBEDDINGS
    except Exception as e:  # noqa: BLE001
        errors.append(f"local({LOCAL_MODEL_ID}): {e}")

    raise RuntimeError(
        "bge-m3 嵌入初始化失败，所有后端均不可用：" + " | ".join(errors)
    )


def _build_api_embeddings() -> Embeddings:
    """OpenAI 兼容的 bge-m3 Embedding 服务。

    复用 langchain_openai.OpenAIEmbeddings：它本身就是 OpenAI 兼容协议客户端，
    指向任意兼容 /embeddings 的 base_url 即可，无需自研 HTTP 逻辑。
    check_embedding_ctx_length=False 关闭 OpenAI 专有的 tiktoken 分块，
    bge-m3 服务不需要它，开启反而会因未知模型名报错。
    """
    from langchain_openai import OpenAIEmbeddings

    return OpenAIEmbeddings(
        model=_API_MODEL,
        api_key=_API_KEY,
        base_url=_API_BASE,
        check_embedding_ctx_length=False,
    )


def _build_local_embeddings() -> Embeddings:
    """本地 bge-m3（sentence-transformers）。

    优先用 langchain_community.HuggingFaceEmbeddings（标准封装）；
    该封装不可用时退回一个直接包裹 SentenceTransformer 的最小适配器，
    保证离线环境也拿得到合法的 Embeddings 对象。
    """
    try:
        from langchain_community.embeddings import HuggingFaceEmbeddings

        return HuggingFaceEmbeddings(
            model_name=LOCAL_MODEL_ID,
            encode_kwargs={"normalize_embeddings": True},
        )
    except Exception:
        return _SentenceTransformerEmbeddings(LOCAL_MODEL_ID)


class _SentenceTransformerEmbeddings(Embeddings):
    """把 SentenceTransformer 适配成 LangChain Embeddings 的最小实现。

    仅在 HuggingFaceEmbeddings 不可用时兜底使用。归一化后内积即余弦相似度，
    与 Milvus 的 COSINE / IP 度量口径一致。
    """

    def __init__(self, model_id: str) -> None:
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(model_id)

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        vectors = self._model.encode(
            list(texts), normalize_embeddings=True, show_progress_bar=False
        )
        return [list(map(float, v)) for v in vectors]

    def embed_query(self, text: str) -> List[float]:
        return self.embed_documents([text])[0]
