"""ragas_eval 的核心数据模型（Pydantic v2）。

输入 :class:`EvalSample` 的字段刻意与 ragas ``SingleTurnSample`` 同名，减少适配层
代码（规范 §2）。输出为结构化、可直接 JSON 序列化的 :class:`SampleResult` /
:class:`EvalReport`，含逐指标分数、解释、状态与整体/分层聚合（需求 #2）。
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


# ---------------------------------------------------------------------------
# 输入
# ---------------------------------------------------------------------------
class EvalSample(BaseModel):
    """一次 RAG 评测的输入样本。

    必填：``user_input``、``response``、``retrieved_contexts``。
    ``reference``（标准答案）可选——缺失时仍可计算 Faithfulness / Answer
    Relevancy，而 Context Precision / Recall 会跳过并记为 None（规范 §16）。
    其余字段用于分层聚合与可追溯性。
    """

    user_input: str = Field(..., description="用户原始问题")
    response: str = Field(..., description="RAG 系统生成的回答")
    retrieved_contexts: List[str] = Field(
        ..., description="RAG 实际检索回的上下文片段（有序）"
    )
    reference: Optional[str] = Field(
        None, description="标准答案（ground truth）；Context Precision/Recall 需要"
    )

    # ---- 可选的可追溯 / 聚合元数据 ----
    sample_id: Optional[str] = Field(None, description="样本唯一 ID")
    paper_id: Optional[str] = Field(None, description="来源论文/文档 ID")
    level: Optional[str] = Field(None, description="难度层级 L1/L2/L3/L4")
    question_type: Optional[str] = Field(None, description="问题类型，用于分组聚合")
    retrieved_context_ids: Optional[List[str]] = Field(
        None, description="检索片段的 chunk id（可选，用于确定性检索诊断）"
    )
    reference_context_ids: Optional[List[str]] = Field(
        None, description="标准证据的 chunk id（可选）"
    )

    @field_validator("user_input", "response")
    @classmethod
    def _not_blank(cls, v: str, info) -> str:
        if v is None or not str(v).strip():
            raise ValueError(f"{info.field_name} 不能为空字符串")
        return v

    @field_validator("retrieved_contexts")
    @classmethod
    def _contexts_valid(cls, v: List[str]) -> List[str]:
        if not isinstance(v, list) or len(v) == 0:
            raise ValueError("retrieved_contexts 必须是非空字符串列表")
        cleaned = [c for c in v if isinstance(c, str) and c.strip()]
        if not cleaned:
            raise ValueError("retrieved_contexts 中不存在任何非空上下文片段")
        return cleaned

    @field_validator("reference")
    @classmethod
    def _reference_blank_to_none(cls, v: Optional[str]) -> Optional[str]:
        # 把空串/纯空白当作「未提供」，避免下游把空 reference 误判为有效。
        if v is None or not str(v).strip():
            return None
        return v

    def has_reference(self) -> bool:
        return self.reference is not None


# ---------------------------------------------------------------------------
# 输出
# ---------------------------------------------------------------------------
class MetricScore(BaseModel):
    """单个指标的评测结果。

    ``status`` 三态语义（规范 §30）：

    - ``ok``      ：评测完成，``value`` 为 0~1 分数。
    - ``skipped`` ：因缺少前置条件（如无 reference）而未计算，``value`` 为 None。
    - ``failed``  ：评测过程出错或返回 NaN，``value`` 为 None，``error`` 记录原因。

    关键约束：NaN **绝不** 折算为 0——0 表示「评估完成但表现极差」，NaN/failed 表示
    「评估未成功」，两者含义完全不同。
    """

    name: str
    value: Optional[float] = None
    status: str = "ok"  # ok | skipped | failed
    explanation: str = ""
    error: Optional[str] = None


class SampleResult(BaseModel):
    """单样本的四指标结果 + 元数据 + 计时。"""

    sample_id: Optional[str] = None
    paper_id: Optional[str] = None
    level: Optional[str] = None
    question_type: Optional[str] = None

    faithfulness: Optional[float] = None
    answer_relevancy: Optional[float] = None
    context_precision: Optional[float] = None
    context_recall: Optional[float] = None

    metrics: Dict[str, MetricScore] = Field(default_factory=dict)
    errors: List[str] = Field(default_factory=list)
    elapsed_seconds: float = 0.0

    def summary_text(self) -> str:
        """人类可读的一行式概览。"""

        def fmt(x: Optional[float]) -> str:
            return f"{x:.3f}" if isinstance(x, (int, float)) else "N/A"

        return (
            f"忠实度={fmt(self.faithfulness)} "
            f"答案相关性={fmt(self.answer_relevancy)} "
            f"上下文精确率={fmt(self.context_precision)} "
            f"上下文召回率={fmt(self.context_recall)}"
        )


class MetricStats(BaseModel):
    """一组样本在单指标上的聚合统计。"""

    mean: Optional[float] = None
    median: Optional[float] = None
    std: Optional[float] = None
    min: Optional[float] = None
    max: Optional[float] = None
    valid_count: int = 0
    failed_count: int = 0


class EvalReport(BaseModel):
    """一次评测运行的完整报告：逐样本 + 整体 + 分层聚合 + 运行清单。"""

    results: List[SampleResult] = Field(default_factory=list)
    overall: Dict[str, MetricStats] = Field(default_factory=dict)
    by_level: Dict[str, Dict[str, MetricStats]] = Field(default_factory=dict)
    by_question_type: Dict[str, Dict[str, MetricStats]] = Field(default_factory=dict)
    run_manifest: Dict[str, Any] = Field(default_factory=dict)

    def to_json(self, *, indent: int = 2) -> str:
        """序列化为 JSON 字符串（需求 #2 的结构化返回）。"""
        return self.model_dump_json(indent=indent)


def is_nan(x: Any) -> bool:
    """判断值是否为 NaN（float('nan') 或 numpy.nan 皆可）。"""
    try:
        return isinstance(x, float) and math.isnan(x)
    except (TypeError, ValueError):
        return False
