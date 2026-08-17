"""四层问题生成、Reference 生成、独立审核、证据消融的执行逻辑（规范 §6-10）。

每个环节都把「模型判定不合格」视为预期路径，抛 :class:`CandidateRejected`
（携带 stage/reason），由流水线记入 RejectedCandidate 并继续，不中断整体（规范 §30）。
真正的调用故障（重试后仍失败）抛 LLMCallError。
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from . import prompts
from .config import GoldQAConfig
from .exceptions import CandidateRejected
from .llm_client import LLMClient
from .logging_utils import get_logger, truncate
from .models import (
    AblationResult,
    Claim,
    Evidence,
    QUESTION_TYPES,
    VerificationResult,
)

logger = get_logger()


def _require(cond: bool, stage: str, reason: str, detail: Optional[dict] = None) -> None:
    if not cond:
        raise CandidateRejected(stage, reason, detail)


class QuestionGenerator:
    """按层级生成问题。返回原始问题 dict（含 question / question_type / evidence_ids）。"""

    def __init__(self, client: LLMClient, config: GoldQAConfig):
        self.client = client
        self.config = config

    async def generate(self, level: str, evidences: List[Evidence]) -> Dict[str, Any]:
        system, user_tmpl = prompts.LEVEL_PROMPTS[level]
        user = user_tmpl.format(evidence_json=prompts._format_evidence(evidences))
        data = await self.client.complete_json(
            model=self.config.model_for_level(level),
            system=system,
            user=user,
            temperature=self.config.generation_temperature,
            label=f"qgen:{level}",
        )
        if not isinstance(data, dict):
            _require(False, "question_generation", f"{level} 返回非对象", {"raw": truncate(str(data))})

        if data.get("valid") is False:
            raise CandidateRejected(
                "question_generation",
                f"{level} 模型判定无法出题：{data.get('reason', '未说明')}",
                {"level": level},
            )

        question = (data.get("question") or "").strip()
        _require(bool(question), "question_generation", f"{level} 未产出问题")

        # 校验引用的 evidence_id 真实存在（模型可能编造）。
        valid_ids = {e.evidence_id for e in evidences}
        used_ids = [i for i in (data.get("evidence_ids") or []) if i in valid_ids]
        _require(
            bool(used_ids),
            "question_generation",
            f"{level} 引用的 evidence_id 都不在候选证据中",
            {"claimed": data.get("evidence_ids"), "valid": sorted(valid_ids)},
        )

        # 多证据层级至少要真的用到两条。
        if level in ("L2", "L4"):
            _require(
                len(used_ids) >= 2,
                "question_generation",
                f"{level} 只引用了 {len(used_ids)} 条证据，需 ≥2",
                {"used_ids": used_ids},
            )

        # 出题铁律的轻量本地兜底（真正把关交给独立审核，这里先滤掉明显违规）。
        self._local_rule_check(level, question)

        qtype = data.get("question_type") or QUESTION_TYPES[level][0]
        if qtype not in QUESTION_TYPES[level]:
            qtype = QUESTION_TYPES[level][0]

        data["question"] = question
        data["evidence_ids"] = used_ids
        data["question_type"] = qtype
        return data

    @staticmethod
    def _local_rule_check(level: str, question: str) -> None:
        q = question.strip()
        # 选择题：出现「A.」「（1）...（2）」式罗列 + 「哪一个/以下」
        if ("以下" in q or "下列" in q) and ("正确" in q or "选项" in q):
            raise CandidateRejected("question_generation", "疑似选择题", {"q": q})
        # 复合题：明显的多问拼接
        if q.count("？") + q.count("?") > 1:
            raise CandidateRejected("question_generation", "疑似复合题（多个问号）", {"q": q})
        # 是非题：含「是否/是不是/能否/能不能」，或以「对吗/对不对/正确吗」收尾
        if any(w in q for w in ("是否", "是不是", "能否", "能不能", "有没有")):
            raise CandidateRejected("question_generation", "疑似是非题（含是否/能否）", {"q": q})
        if any(q.rstrip("？?").endswith(w) for w in ("对吗", "对不对", "正确吗", "吗")):
            raise CandidateRejected("question_generation", "疑似是非题（吗字收尾）", {"q": q})


class ReferenceGenerator:
    """只看 question + 选定证据生成带 atomic claims 的标准答案（规范 §8）。"""

    def __init__(self, client: LLMClient, config: GoldQAConfig):
        self.client = client
        self.config = config

    async def generate(
        self, level: str, question: str, evidences: List[Evidence]
    ) -> Dict[str, Any]:
        user = prompts.REFERENCE_USER.format(
            question=question,
            level=level,
            evidence_json=prompts._format_evidence(evidences),
        )
        data = await self.client.complete_json(
            model=self.config.reference_model,
            system=prompts.REFERENCE_SYSTEM,
            user=user,
            temperature=0.2,   # 标注要稳，但保留一点灵活性
            label=f"ref:{level}",
        )
        _require(isinstance(data, dict), "reference", "Reference 返回非对象")

        answer = (data.get("reference_answer") or "").strip()
        _require(bool(answer), "reference", "未产出 reference_answer")

        if data.get("external_knowledge_used") is True:
            raise CandidateRejected("reference", "标注承认使用了外部知识")

        valid_ids = {e.evidence_id for e in evidences}
        claims: List[Claim] = []
        for i, c in enumerate(data.get("claims") or [], start=1):
            if not isinstance(c, dict) or not (c.get("claim") or "").strip():
                continue
            support = c.get("support_type", "direct")
            if support not in ("direct", "inference"):
                support = "direct"
            # L1/L2/L3 不允许 inference 型 claim（那是 L4 的专利）。
            if level != "L4" and support == "inference":
                support = "direct"
            ev_ids = [i for i in (c.get("supporting_evidence_ids") or []) if i in valid_ids]
            claims.append(Claim(
                claim_id=c.get("claim_id") or f"C{i}",
                claim=c["claim"].strip(),
                support_type=support,
                supporting_evidence_ids=ev_ids,
            ))
        _require(bool(claims), "reference", "未产出任何有效 claim")
        _require(
            any(c.supporting_evidence_ids for c in claims),
            "reference",
            "所有 claim 都没有指向有效证据",
        )

        data["reference_answer"] = answer
        data["parsed_claims"] = claims
        return data


class Verifier:
    """独立审核（规范 §9）。用与生成器不同系列的模型。"""

    def __init__(self, client: LLMClient, config: GoldQAConfig):
        self.client = client
        self.config = config

    async def verify(
        self,
        level: str,
        question: str,
        reference: str,
        claims: List[Claim],
        evidences: List[Evidence],
    ) -> VerificationResult:
        claims_json = json.dumps(
            [{"claim_id": c.claim_id, "claim": c.claim,
              "support_type": c.support_type,
              "supporting_evidence_ids": c.supporting_evidence_ids} for c in claims],
            ensure_ascii=False, indent=2,
        )
        user = prompts.VERIFIER_USER.format(
            level=level,
            question=question,
            reference=reference,
            claims_json=claims_json,
            evidence_json=prompts._format_evidence(evidences),
        )
        data = await self.client.complete_json(
            model=self.config.verifier_model,
            system=prompts.VERIFIER_SYSTEM,
            user=user,
            temperature=self.config.verification_temperature,
            label=f"verify:{level}",
        )
        if not isinstance(data, dict):
            return VerificationResult(
                passed=False, issues=["审核返回非对象"],
                verifier_model=self.config.verifier_model,
            )
        return VerificationResult(
            passed=bool(data.get("pass")),
            detected_level=data.get("detected_level"),
            answerable=bool(data.get("answerable")),
            complete=bool(data.get("complete")),
            fully_grounded=bool(data.get("fully_grounded")),
            external_knowledge_required=bool(data.get("external_knowledge_required", True)),
            irrelevant_evidence_ids=list(data.get("irrelevant_evidence_ids") or []),
            unsupported_claims=list(data.get("unsupported_claims") or []),
            missing_evidence=list(data.get("missing_evidence") or []),
            issues=list(data.get("issues") or []),
            verifier_model=self.config.verifier_model,
        )


class AblationTester:
    """证据消融（规范 §10）：逐一「只留一条证据」问模型能否完整回答。

    若某条单独证据即可完整回答一道 L2/L4 题 → 说明它不是真多跳/多前提，拒绝该样本。
    """

    def __init__(self, client: LLMClient, config: GoldQAConfig):
        self.client = client
        self.config = config

    async def run(
        self, question: str, evidences: List[Evidence]
    ) -> AblationResult:
        detail: List[Dict[str, Any]] = []
        redundant: List[str] = []
        for e in evidences:
            user = prompts.ABLATION_USER.format(
                question=question, evidence_text=e.text
            )
            try:
                data = await self.client.complete_json(
                    model=self.config.ablation_model,
                    system=prompts.ABLATION_SYSTEM,
                    user=user,
                    temperature=0.0,
                    label="ablation",
                )
            except Exception as exc:  # 消融调用失败不应否决样本，仅记录
                detail.append({"evidence_id": e.evidence_id, "error": repr(exc)})
                continue
            can = bool(data.get("can_fully_answer")) if isinstance(data, dict) else False
            detail.append({
                "evidence_id": e.evidence_id,
                "can_fully_answer": can,
                "reason": (data or {}).get("reason", "") if isinstance(data, dict) else "",
            })
            if can:
                redundant.append(e.evidence_id)

        # 没有任何单条证据能独立回答 → minimal evidence 成立（真多跳）。
        return AblationResult(
            ran=True,
            minimal_evidence_verified=(len(redundant) == 0),
            redundant_evidence_ids=redundant,
            detail=detail,
        )
