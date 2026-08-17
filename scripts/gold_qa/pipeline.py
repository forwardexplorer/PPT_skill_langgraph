"""Gold QA 生成流水线编排（规范 §28-29 的一条样本完整生命周期）。

    Evidence 抽取 → 分层采样候选 → 问题生成 → Reference(atomic claims)
    → 独立审核 → 证据消融 → 通过则定稿为 GoldSample

按 40/30/20/10 配额（用户需求 §3.2）分层生成，每层持续尝试直到配额满或
候选证据耗尽。单个候选失败/被拒不影响其它候选（规范 §30）。
"""

from __future__ import annotations

import asyncio
import random
from typing import Any, Dict, List, Optional, Tuple

from .config import GoldQAConfig
from .evidence import EvidenceRepository, extract_evidence
from .exceptions import CandidateRejected, GoldQAError
from .generators import (
    AblationTester,
    QuestionGenerator,
    ReferenceGenerator,
    Verifier,
)
from .llm_client import LLMClient
from .logging_utils import get_logger
from .models import Evidence, GoldSample, RejectedCandidate

logger = get_logger()


class GoldQAResult:
    """流水线产物：通过审核的样本 + 被拒候选 + 证据统计 + 运行清单。"""

    def __init__(
        self,
        samples: List[GoldSample],
        rejected: List[RejectedCandidate],
        evidence_stats: Dict[str, Any],
        run_manifest: Dict[str, Any],
    ):
        self.samples = samples
        self.rejected = rejected
        self.evidence_stats = evidence_stats
        self.run_manifest = run_manifest

    def level_counts(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for s in self.samples:
            counts[s.level] = counts.get(s.level, 0) + 1
        return counts


class GoldQAPipeline:
    def __init__(self, config: Optional[GoldQAConfig] = None):
        self.config = config or GoldQAConfig.from_env()
        self.client = LLMClient(self.config)
        self.qgen = QuestionGenerator(self.client, self.config)
        self.refgen = ReferenceGenerator(self.client, self.config)
        self.verifier = Verifier(self.client, self.config)
        self.ablation = AblationTester(self.client, self.config)
        self._rng = random.Random(self.config.seed)

    # ------------------------------------------------------------------
    # 证据采样：为每个层级挑选合适的候选证据组
    # ------------------------------------------------------------------
    def _sample_candidates(
        self, repo: EvidenceRepository, level: str, n_groups: int
    ) -> List[List[Evidence]]:
        """为某层级生成 n_groups 组候选证据。

        - L1：优先挑「含图/表/公式引用」的单条证据（针对具体对象）；不足时用长正文段。
        - L2/L3：同章节或跨章节的多条证据组（互补）。
        - L4：跨全文的宏观证据（引言/方法/实验/结论各取），支撑通用推理。
        """
        count = self.config.evidence_count_for_level(level)
        groups: List[List[Evidence]] = []

        if level == "L1":
            pool = repo.with_specific_objects() or list(repo.evidences)
            # 过滤掉标题/作者等无实质内容的短块
            pool = [e for e in pool if len(e.text) >= self.config.min_evidence_chars
                    or e.element_type in ("table", "caption")]
            self._rng.shuffle(pool)
            for e in pool[: n_groups * 2]:
                groups.append([e])
            return groups

        if level == "L4":
            # 宏观证据：按章节分桶，每组从不同章节各抽一条，覆盖全文。
            by_sec = repo.sections()
            buckets = [v for k, v in by_sec.items() if v]
            for _ in range(n_groups * 2):
                picked: List[Evidence] = []
                secs = [b for b in buckets if b]
                self._rng.shuffle(secs)
                for bucket in secs[:count]:
                    picked.append(self._rng.choice(bucket))
                if len(picked) >= 2:
                    groups.append(picked)
            return groups

        # L2 / L3：优先同章节相邻证据（互补性更强），部分跨章节。
        pool = [e for e in repo.evidences if len(e.text) >= self.config.min_evidence_chars]
        for _ in range(n_groups * 2):
            if len(pool) < count:
                break
            anchor = self._rng.choice(pool)
            same_sec = [e for e in pool if e.section == anchor.section and e is not anchor]
            self._rng.shuffle(same_sec)
            group = [anchor] + same_sec[: count - 1]
            if len(group) < 2:
                extra = [e for e in pool if e not in group]
                self._rng.shuffle(extra)
                group += extra[: count - len(group)]
            if len(group) >= 2:
                groups.append(group)
        return groups

    # ------------------------------------------------------------------
    # 单候选：生成 → reference → 审核 → 消融
    # ------------------------------------------------------------------
    async def _build_one(
        self, repo: EvidenceRepository, level: str, seq: int, candidate: List[Evidence]
    ) -> Tuple[Optional[GoldSample], Optional[RejectedCandidate]]:
        cand_ids = [e.evidence_id for e in candidate]
        try:
            q = await self.qgen.generate(level, candidate)
            question = q["question"]
            used_ids = q["evidence_ids"]
            used_ev = repo.get_many(used_ids)

            ref = await self.refgen.generate(level, question, used_ev)
            claims = ref["parsed_claims"]

            # claim 实际用到的证据并集，作为最终 Gold Context（规范 §8 minimal set）。
            claim_ev_ids = sorted({
                eid for c in claims for eid in c.supporting_evidence_ids
            }) or used_ids
            gold_ev = repo.get_many(claim_ev_ids)

            verification = await self.verifier.verify(
                level, question, ref["reference_answer"], claims, gold_ev
            )
            if not verification.accepted(level):
                return None, RejectedCandidate(
                    stage="verification", level=level, reason="审核未通过",
                    question=question, evidence_ids=claim_ev_ids,
                    detail=verification.model_dump(),
                )

            # 证据消融：仅对多证据层级（L2/L4）执行。
            ablation_res = None
            if self.config.run_ablation and level in ("L2", "L4") and len(gold_ev) >= 2:
                ablation_res = await self.ablation.run(question, gold_ev)
                if not ablation_res.minimal_evidence_verified:
                    return None, RejectedCandidate(
                        stage="ablation", level=level,
                        reason="存在可独立回答的证据（伪多跳/伪多前提）",
                        question=question, evidence_ids=claim_ev_ids,
                        detail=ablation_res.model_dump(),
                    )

            sample = GoldSample(
                sample_id=f"{repo.paper_id}_{level}_{seq:04d}",
                paper_id=repo.paper_id,
                level=level,
                question_type=q["question_type"],
                user_input=question,
                reference=ref["reference_answer"],
                required_claims=claims,
                reference_context_ids=claim_ev_ids,
                reference_contexts=[e.text for e in gold_ev],
                generation_metadata={
                    "question_generator": self.config.model_for_level(level),
                    "reference_generator": self.config.reference_model,
                    "verifier": self.config.verifier_model,
                    "candidate_evidence_ids": cand_ids,
                    "difficulty_reason": q.get("difficulty_reason"),
                },
                verification=verification,
                ablation=ablation_res or self.ablation_stub(),
                verified=True,
                minimal_evidence_verified=(
                    ablation_res.minimal_evidence_verified if ablation_res else True
                ),
            )
            return sample, None

        except CandidateRejected as rej:
            return None, RejectedCandidate(
                stage=rej.stage, level=level, reason=rej.reason,
                evidence_ids=cand_ids, detail=rej.detail,
            )
        except Exception as exc:  # LLMCallError 等：记录并跳过该候选
            logger.warning("候选构建异常 level=%s seq=%d：%r", level, seq, exc)
            return None, RejectedCandidate(
                stage="error", level=level, reason=repr(exc), evidence_ids=cand_ids,
            )

    @staticmethod
    def ablation_stub():
        from .models import AblationResult
        return AblationResult(ran=False, minimal_evidence_verified=True)

    # ------------------------------------------------------------------
    # 单层级：不断消费候选直到配额满
    # ------------------------------------------------------------------
    async def _build_level(
        self, repo: EvidenceRepository, level: str, quota: int
    ) -> Tuple[List[GoldSample], List[RejectedCandidate]]:
        if quota <= 0:
            return [], []
        # 多准备候选：审核/消融会拒掉一部分，候选需超额。
        candidates = self._sample_candidates(repo, level, quota * 3)
        accepted: List[GoldSample] = []
        rejected: List[RejectedCandidate] = []
        seq = 1
        idx = 0
        # 分批并发，每批大小 = 剩余配额，避免一次点燃过多请求。
        while idx < len(candidates) and len(accepted) < quota:
            batch = candidates[idx: idx + max(1, quota - len(accepted))]
            idx += len(batch)
            results = await asyncio.gather(*[
                self._build_one(repo, level, seq + i, c) for i, c in enumerate(batch)
            ])
            for sample, rej in results:
                if sample is not None and len(accepted) < quota:
                    sample.sample_id = f"{repo.paper_id}_{level}_{len(accepted)+1:04d}"
                    accepted.append(sample)
                elif rej is not None:
                    rejected.append(rej)
            seq += len(batch)

        logger.info(
            "层级 %s 完成：接受 %d/%d（拒绝 %d）",
            level, len(accepted), quota, len(rejected),
        )
        return accepted, rejected

    # ------------------------------------------------------------------
    # 主入口
    # ------------------------------------------------------------------
    async def build(
        self, pdf_path: str, *, paper_id: Optional[str] = None
    ) -> GoldQAResult:
        repo = extract_evidence(
            pdf_path,
            paper_id=paper_id,
            min_chars=self.config.min_evidence_chars,
            max_chars=self.config.max_evidence_chars,
        )
        quota = self.config.level_quota()
        logger.info("目标配额：%s（共 %d 题）", quota, self.config.target_samples)

        all_samples: List[GoldSample] = []
        all_rejected: List[RejectedCandidate] = []
        # 层级之间串行（各层内部并发），避免总并发失控。
        for level in ("L1", "L2", "L3", "L4"):
            samples, rejected = await self._build_level(repo, level, quota.get(level, 0))
            all_samples.extend(samples)
            all_rejected.extend(rejected)

        manifest = {
            "paper_id": repo.paper_id,
            "pdf_path": pdf_path,
            "config": self.config.manifest(),
            "evidence_stats": repo.stats(),
            "produced": {
                "total": len(all_samples),
                "by_level": {
                    lv: sum(1 for s in all_samples if s.level == lv)
                    for lv in ("L1", "L2", "L3", "L4")
                },
                "rejected": len(all_rejected),
            },
        }
        return GoldQAResult(all_samples, all_rejected, repo.stats(), manifest)
