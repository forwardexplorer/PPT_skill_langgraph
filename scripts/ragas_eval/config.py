"""ragas_eval 配置。

一切模型 ID、provider、并发、超时、重试都从环境变量（``.env``）读取，绝不硬编码
到业务逻辑（开发规范 §5.2 / §40）。默认值面向本项目的 DashScope 兼容端点：

- 评测 LLM（Judge）：``qwen-max``（强 Judge，适配 L3/L4 的 claim 分解与 NLI）
- 评测 Embedding：``text-embedding-v4``（DashScope 上 Qwen3-Embedding 系列的别名；
  注意 ``qwen3-embedding-4b`` 不是兼容端点的合法 model id）

评测 Judge 与 Embedding 一经固定不应随实验中途更换，否则不同运行的分数不可横向
比较（规范 §11 / §13.3）。本配置对象会被完整写入 run_manifest，保证可复现。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, asdict
from typing import Any, Dict

from dotenv import load_dotenv

# 复用项目既有的 .env（与 scripts/utils.py 一致）。
load_dotenv()


def _get(key: str, default: str) -> str:
    """读环境变量，空串按未设置处理（避免 .env 里留空覆盖默认值）。"""
    val = os.getenv(key)
    return val if val else default


def _get_float(key: str, default: float) -> float:
    raw = os.getenv(key)
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _get_int(key: str, default: int) -> int:
    raw = os.getenv(key)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


# DashScope 兼容端点默认地址（与参考实现、项目其余部分保持一致）。
_DEFAULT_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"


@dataclass
class RagasEvalConfig:
    """评测器运行配置。用 :meth:`from_env` 构造。

    所有字段均可被环境变量覆盖；字段值会进入 run_manifest 以保证实验可复现。
    """

    # ---- 接入 DashScope 的凭据与端点 ----
    api_key: str = ""
    base_url: str = _DEFAULT_BASE_URL

    # ---- 评测 Judge LLM ----
    judge_provider: str = "openai"          # 固定 openai：走 DashScope 兼容接口
    judge_model: str = "qwen3.7-plus"
    # ragas 默认 1024 不足以容纳结构化评测输出；上调至 qwen-max 允许的上限 8192
    # （注意 qwen-max 的 max_tokens 上限为 8192，超过会返回 400 InvalidParameter）。
    judge_max_tokens: int = 8192

    # ---- 评测 Embedding（仅 Answer Relevancy 使用；与检索侧 bge-m3 无关）----
    embedding_provider: str = "openai"
    embedding_model: str = "text-embedding-v4"
    embedding_dimensions: int = 1024        # text-embedding-v4 支持 64~2048，默认 1024
    embedding_interface: str = "modern"

    # ---- 并发 / 稳定性（规范 §31）----
    max_concurrency: int = 8
    max_retries: int = 3
    request_timeout_seconds: int = 120
    retry_base_delay_seconds: float = 1.0   # 指数退避基数

    # ---- Answer Relevancy 反问严格度（ragas AnswerRelevancy.strictness）----
    answer_relevancy_strictness: int = 3

    # ---- 分数保留小数位 ----
    score_round_digits: int = 3

    def __post_init__(self) -> None:
        if not self.api_key:
            raise ValueError(
                "未找到 DASHSCOPE_API_KEY。请在项目 .env 中配置 DASHSCOPE_API_KEY "
                "（RAGAS 评测复用与大纲生成相同的 DashScope 凭据）。"
            )

    @classmethod
    def from_env(cls) -> "RagasEvalConfig":
        """从环境变量构造配置。

        凭据优先读取 ``RAGAS_API_KEY``，回退到项目通用的 ``DASHSCOPE_API_KEY``，
        使评测工具默认零额外配置即可复用现有 DashScope key。
        """
        api_key = os.getenv("RAGAS_API_KEY") or os.getenv("DASHSCOPE_API_KEY") or ""
        base_url = (
            os.getenv("RAGAS_BASE_URL")
            or os.getenv("DASHSCOPE_BASE_URL")
            or _DEFAULT_BASE_URL
        )
        return cls(
            api_key=api_key,
            base_url=base_url,
            judge_provider=_get("RAGAS_JUDGE_PROVIDER", "openai"),
            judge_model=_get("RAGAS_JUDGE_MODEL", "qwen3.7-plus"),
            judge_max_tokens=_get_int("RAGAS_JUDGE_MAX_TOKENS", 8192),  # 原来10000报错
            embedding_provider=_get("RAGAS_EMBEDDING_PROVIDER", "openai"),
            embedding_model=_get("RAGAS_EMBEDDING_MODEL", "text-embedding-v4"),
            embedding_dimensions=_get_int("RAGAS_EMBEDDING_DIMENSIONS", 1024),
            embedding_interface=_get("RAGAS_EMBEDDING_INTERFACE", "modern"),
            max_concurrency=_get_int("RAGAS_MAX_CONCURRENCY", 8),
            max_retries=_get_int("RAGAS_MAX_RETRIES", 3),
            request_timeout_seconds=_get_int("RAGAS_REQUEST_TIMEOUT", 120),
            retry_base_delay_seconds=_get_float("RAGAS_RETRY_BASE_DELAY", 1.0),
            answer_relevancy_strictness=_get_int("RAGAS_AR_STRICTNESS", 3),
            score_round_digits=_get_int("RAGAS_SCORE_DIGITS", 3),
        )

    def manifest(self) -> Dict[str, Any]:
        """返回可写入 run_manifest 的可复现配置快照（脱敏，不含 api_key）。"""
        data = asdict(self)
        data.pop("api_key", None)
        return data
