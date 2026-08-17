"""gold_qa 离线单元测试（不触网）。

覆盖规范 §37.1 的验收点：证据 ID 稳定性、层级配额、claim↔evidence 一致性、
外部知识拒绝、消融判定、JSON 解析鲁棒性、审核接收条件。
"""

from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))

os.environ.setdefault("DASHSCOPE_API_KEY", "test-key-offline")

from scripts.gold_qa.config import GoldQAConfig
from scripts.gold_qa.llm_client import extract_json
from scripts.gold_qa.exceptions import JSONParseError, CandidateRejected
from scripts.gold_qa.models import (
    Claim, Evidence, GoldSample, VerificationResult, AblationResult, QUESTION_TYPES,
)


# ---------------------------------------------------------------------------
# 配置 / 配额
# ---------------------------------------------------------------------------
def test_level_quota_sums_to_target():
    cfg = GoldQAConfig(api_key="x", target_samples=20)
    quota = cfg.level_quota()
    assert sum(quota.values()) == 20
    # 40/30/20/10
    assert quota["L1"] == 8 and quota["L2"] == 6 and quota["L3"] == 4 and quota["L4"] == 2


def test_level_quota_small_dataset_keeps_all_levels():
    # 5 题时 L4=10% 会 round 到 0；配额逻辑须保证每层至少 1。
    cfg = GoldQAConfig(api_key="x", target_samples=5)
    quota = cfg.level_quota()
    assert all(v >= 1 for v in quota.values())
    assert sum(quota.values()) == 5


def test_ratios_must_sum_to_one():
    with pytest.raises(ValueError):
        GoldQAConfig(api_key="x", level_ratios={"L1": 0.5, "L2": 0.2, "L3": 0.2, "L4": 0.2})


def test_model_for_level_and_verifier_different_family():
    cfg = GoldQAConfig(api_key="x")
    # 生成器是 qwen 系列，审核器必须不同系列（规范 §9）
    assert cfg.model_for_level("L1").startswith("qwen")
    assert "qwen" not in cfg.verifier_model


# ---------------------------------------------------------------------------
# JSON 解析鲁棒性
# ---------------------------------------------------------------------------
def test_extract_json_plain():
    assert extract_json('{"a": 1}') == {"a": 1}


def test_extract_json_with_fence():
    assert extract_json('```json\n{"a": 2}\n```') == {"a": 2}


def test_extract_json_with_prose_around():
    raw = '好的，结果如下：\n{"question": "x", "valid": true} 希望有用'
    assert extract_json(raw)["valid"] is True


def test_extract_json_array():
    assert extract_json("prefix [1, 2, 3] suffix") == [1, 2, 3]


def test_extract_json_empty_raises():
    with pytest.raises(JSONParseError):
        extract_json("   ")


# ---------------------------------------------------------------------------
# 数据模型
# ---------------------------------------------------------------------------
def test_evidence_locator_and_specific_object():
    e = Evidence(evidence_id="B_s03_02_p005", paper_id="B", page=7,
                 section="III. METHOD", subsection="B. Refinement",
                 text="x" * 200, equation_refs=["Eq. (3)"])
    assert "III. METHOD" in e.locator() and "第 7 页" in e.locator()
    assert e.has_specific_object() is True
    e2 = Evidence(evidence_id="B_s01_00_p001", paper_id="B", text="y" * 200)
    assert e2.has_specific_object() is False


def test_claim_support_type_validation():
    with pytest.raises(ValueError):
        Claim(claim_id="C1", claim="x", support_type="guessed")


def test_verification_accepted_requires_all_true():
    ok = VerificationResult(passed=True, detected_level="L2", answerable=True,
                            complete=True, fully_grounded=True,
                            external_knowledge_required=False)
    assert ok.accepted("L2") is True
    # level 不匹配 → 拒
    assert ok.accepted("L1") is False
    # 需要外部知识 → 拒
    bad = ok.model_copy(update={"external_knowledge_required": True})
    assert bad.accepted("L2") is False


def test_gold_sample_stub_excludes_gold_context():
    s = GoldSample(sample_id="B_L1_0001", paper_id="B", level="L1",
                   question_type="specific_module", user_input="Q?",
                   reference="A", reference_context_ids=["B_s01_00_p001"],
                   reference_contexts=["secret gold text"])
    stub = s.to_eval_sample_stub()
    # 关键：绝不能把 gold context 文本泄露给被测 RAG（规范 §17/§40.3）
    assert "reference_contexts" not in stub
    assert "retrieved_contexts" not in stub
    assert stub["user_input"] == "Q?"
    assert stub["reference_context_ids"] == ["B_s01_00_p001"]


def test_ablation_minimal_flag():
    # 无冗余证据 → minimal 成立
    r = AblationResult(ran=True, minimal_evidence_verified=True, redundant_evidence_ids=[])
    assert r.minimal_evidence_verified is True


def test_question_types_cover_all_levels():
    for lv in ("L1", "L2", "L3", "L4"):
        assert QUESTION_TYPES[lv]


# ---------------------------------------------------------------------------
# 本地出题铁律兜底
# ---------------------------------------------------------------------------
def test_local_rule_check_rejects_boolean_and_compound():
    from scripts.gold_qa.generators import QuestionGenerator
    # 是非题
    with pytest.raises(CandidateRejected):
        QuestionGenerator._local_rule_check("L1", "该方法是否有效？")
    # 复合题（两个问号）
    with pytest.raises(CandidateRejected):
        QuestionGenerator._local_rule_check("L2", "优势是什么？代价是什么？")
    # 正常题不抛
    QuestionGenerator._local_rule_check("L1", "公式(3)中各符号分别代表什么？")
