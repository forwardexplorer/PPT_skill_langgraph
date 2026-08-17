"""gold_qa —— 面向学术 PDF 的四层 Gold QA 数据集生成流水线。

与 :mod:`scripts.ragas_eval`（四指标评测器）配套：本模块负责规范
《自动化 RAGAS 评测系统开发规范》(markdown/instruction_RAGas.md) 的
**数据集构造**半边——从与被测 RAG 相同的 PDF 出发，evidence-first 地构建
L1/L2/L3/L4 四层问题、带 atomic claims 的标准答案，并经独立模型审核与
证据消融，产出可复现的 Gold Benchmark。

严格分离（规范 §1）：本模块只生成 question / reference / gold evidence，
绝不把 Gold Context 喂给被测 RAG。被测 RAG 的实际检索与回答由
run_ragas_eval 阶段完成，两者只共享原始 PDF。
"""

from __future__ import annotations

from .config import GoldQAConfig, PROMPT_VERSIONS
from .models import (
    Evidence,
    Claim,
    GoldSample,
    VerificationResult,
    AblationResult,
    RejectedCandidate,
    LEVELS,
    QUESTION_TYPES,
)
from .evidence import extract_evidence, EvidenceRepository
from .exceptions import (
    GoldQAError,
    EvidenceExtractionError,
    LLMCallError,
    JSONParseError,
    CandidateRejected,
)

__all__ = [
    "GoldQAConfig",
    "PROMPT_VERSIONS",
    "Evidence",
    "Claim",
    "GoldSample",
    "VerificationResult",
    "AblationResult",
    "RejectedCandidate",
    "LEVELS",
    "QUESTION_TYPES",
    "extract_evidence",
    "EvidenceRepository",
    "GoldQAError",
    "EvidenceExtractionError",
    "LLMCallError",
    "JSONParseError",
    "CandidateRejected",
]

__version__ = "0.1.0"
