"""gold_qa 异常层次。

单个样本的生成失败不应中断整个数据集构建——流水线会捕获这些异常、
记入 RejectedCandidate 并继续（规范 §30 的隔离原则）。
"""

from __future__ import annotations


class GoldQAError(Exception):
    """gold_qa 的异常基类。"""


class EvidenceExtractionError(GoldQAError):
    """PDF 解析或 Gold Evidence 构建失败（文档级，通常致命）。"""


class LLMCallError(GoldQAError):
    """模型调用重试后仍失败。"""


class JSONParseError(GoldQAError):
    """模型输出无法解析为 JSON。"""


class CandidateRejected(GoldQAError):
    """候选样本被生成器/审核器/消融测试判为不合格（预期路径，非故障）。"""

    def __init__(self, stage: str, reason: str, detail: dict | None = None):
        super().__init__(f"[{stage}] {reason}")
        self.stage = stage
        self.reason = reason
        self.detail = detail or {}
