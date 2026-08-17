"""gold_qa 核心数据模型（Pydantic v2，规范 §27）。

关键关系链（规范 §42）：

    Question  ↕  Required Claims  ↕  Gold Evidence

三者之间必须可追踪、可验证：每个 claim 都指向支撑它的 evidence_id，
每个 evidence_id 都能在 Evidence Repository 中定位到原文段落。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator

# 四个层级的合法取值。
LEVELS = ("L1", "L2", "L3", "L4")

# 各层级允许的 question_type（规范 §23）。L1 面向论文特有的具体对象，
# L4 面向可迁移到任意论文的通用推理问题（用户需求 §3.1）。
QUESTION_TYPES: Dict[str, tuple] = {
    "L1": (
        "specific_formula",        # 具体公式的定义/组成
        "specific_figure_table",   # 具体图表呈现的内容
        "specific_parameter",      # 具体参数/数值/配置
        "specific_module",         # 具体模块/组件的构成
        "specific_claim",          # 论文中的具体论断
    ),
    "L2": (
        "multi_section_aggregation",
        "method_result_integration",
        "advantages_disadvantages",
        "comparison",
    ),
    "L3": (
        "semantic_paraphrase",
        "implicit_concept",
        "terminology_mapping",
        "causal_synthesis",
    ),
    "L4": (
        "innovation_summary",      # 论文的创新点
        "limitation_inference",    # 当前工作的不足
        "tradeoff_reasoning",
        "bottleneck_inference",
        "conditional_reasoning",
        "counterfactual_reasoning",
    ),
}


# ---------------------------------------------------------------------------
# Gold Evidence
# ---------------------------------------------------------------------------
class Evidence(BaseModel):
    """一条 Gold Evidence：论文中一个带层级定位的语义单元（规范 §3.2）。

    ``evidence_id`` 必须稳定且唯一——同一 PDF 重复解析应得到同样的 ID，
    否则数据集无法复现，claim ↔ evidence 的映射也会在重跑后失效。
    """

    evidence_id: str
    paper_id: str
    page: Optional[int] = None
    section: Optional[str] = None
    subsection: Optional[str] = None
    paragraph_index: Optional[int] = None
    text: str

    # 该段落中出现的图/表/公式引用，用于 L1 定位具体对象。
    figure_refs: List[str] = Field(default_factory=list)
    table_refs: List[str] = Field(default_factory=list)
    equation_refs: List[str] = Field(default_factory=list)

    # 元素类型：text / table / formula / caption，便于按类型挑选 L1 证据。
    element_type: str = "text"

    def locator(self) -> str:
        """人类可读的定位串，用于 prompt 中标注证据出处。"""
        parts = []
        if self.section:
            parts.append(self.section)
        if self.subsection:
            parts.append(self.subsection)
        loc = " / ".join(parts) if parts else "正文"
        if self.page:
            loc += f"（第 {self.page} 页）"
        return loc

    def has_specific_object(self) -> bool:
        """是否引用了公式/图/表等论文特有的具体对象（L1 优先挑选这类证据）。"""
        return bool(self.figure_refs or self.table_refs or self.equation_refs)


# ---------------------------------------------------------------------------
# Claim / Gold Sample
# ---------------------------------------------------------------------------
class Claim(BaseModel):
    """Reference 答案拆出的最小可验证事实单元（规范 §8.1）。"""

    claim_id: str
    claim: str
    # direct = 证据中直接陈述；inference = 由证据推理得出（仅 L4 允许）。
    support_type: str = "direct"
    supporting_evidence_ids: List[str] = Field(default_factory=list)

    @field_validator("support_type")
    @classmethod
    def _valid_support_type(cls, v: str) -> str:
        if v not in ("direct", "inference"):
            raise ValueError(f"support_type 必须是 direct 或 inference，得到 {v!r}")
        return v


class VerificationResult(BaseModel):
    """独立审核结论（规范 §9）。"""

    passed: bool = False
    detected_level: Optional[str] = None
    answerable: bool = False
    complete: bool = False
    fully_grounded: bool = False
    external_knowledge_required: bool = True
    irrelevant_evidence_ids: List[str] = Field(default_factory=list)
    unsupported_claims: List[str] = Field(default_factory=list)
    missing_evidence: List[str] = Field(default_factory=list)
    issues: List[str] = Field(default_factory=list)
    verifier_model: Optional[str] = None

    def accepted(self, expected_level: str) -> bool:
        """自动接收条件（规范 §9 的 accept 表达式）。"""
        return (
            self.passed is True
            and self.detected_level == expected_level
            and self.answerable is True
            and self.complete is True
            and self.fully_grounded is True
            and self.external_knowledge_required is False
        )


class AblationResult(BaseModel):
    """证据消融测试结论（规范 §10）。"""

    ran: bool = False
    minimal_evidence_verified: bool = False
    # 单独喂入即可完整回答问题的证据 → 说明这不是真多跳/多前提问题。
    redundant_evidence_ids: List[str] = Field(default_factory=list)
    detail: List[Dict[str, Any]] = Field(default_factory=list)


class GoldSample(BaseModel):
    """一条完整的 Gold Benchmark 样本（规范 §2 的推荐结构）。"""

    sample_id: str
    paper_id: str
    level: str
    question_type: str

    user_input: str
    reference: str

    required_claims: List[Claim] = Field(default_factory=list)
    reference_context_ids: List[str] = Field(default_factory=list)
    reference_contexts: List[str] = Field(default_factory=list)

    # 生成过程可追溯（规范 §2 的 generation_metadata）。
    generation_metadata: Dict[str, Any] = Field(default_factory=dict)

    verification: VerificationResult = Field(default_factory=VerificationResult)
    ablation: AblationResult = Field(default_factory=AblationResult)

    verified: bool = False
    minimal_evidence_verified: bool = False

    @field_validator("level")
    @classmethod
    def _valid_level(cls, v: str) -> str:
        if v not in LEVELS:
            raise ValueError(f"level 必须是 {LEVELS} 之一，得到 {v!r}")
        return v

    def to_eval_sample_stub(self) -> Dict[str, Any]:
        """导出可直接喂给 ragas_eval.EvalSample 的字段（缺 response/contexts）。

        被测 RAG 只能收到 ``user_input``——Gold Context 绝不传给它，
        否则检索器被绕过、Context Precision/Recall 失去意义（规范 §17 / §40.3）。
        """
        return {
            "user_input": self.user_input,
            "reference": self.reference,
            "sample_id": self.sample_id,
            "paper_id": self.paper_id,
            "level": self.level,
            "question_type": self.question_type,
            "reference_context_ids": list(self.reference_context_ids),
        }


class RejectedCandidate(BaseModel):
    """被拒样本，落盘用于诊断数据集产出率（规范 §24 的 failures.jsonl）。"""

    stage: str            # question_generation | reference | verification | ablation
    level: str
    reason: str
    question: Optional[str] = None
    evidence_ids: List[str] = Field(default_factory=list)
    detail: Dict[str, Any] = Field(default_factory=dict)
