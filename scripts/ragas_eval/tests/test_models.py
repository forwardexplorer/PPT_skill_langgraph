"""输入校验与数据模型单元测试。"""

from __future__ import annotations

import pytest

from scripts.ragas_eval.models import EvalSample, is_nan


def test_valid_sample(base_sample_dict):
    s = EvalSample(**base_sample_dict)
    assert s.user_input
    assert s.has_reference() is True
    assert len(s.retrieved_contexts) == 2


def test_missing_required_field_rejected():
    with pytest.raises(Exception):
        EvalSample(user_input="q", response="a")  # 缺 retrieved_contexts


def test_blank_user_input_rejected():
    with pytest.raises(Exception):
        EvalSample(user_input="   ", response="a", retrieved_contexts=["c"])


def test_empty_contexts_rejected():
    with pytest.raises(Exception):
        EvalSample(user_input="q", response="a", retrieved_contexts=[])


def test_all_blank_contexts_rejected():
    with pytest.raises(Exception):
        EvalSample(user_input="q", response="a", retrieved_contexts=["", "  "])


def test_blank_contexts_filtered():
    s = EvalSample(
        user_input="q", response="a", retrieved_contexts=["real", "", "  "]
    )
    assert s.retrieved_contexts == ["real"]


def test_blank_reference_becomes_none():
    s = EvalSample(
        user_input="q", response="a", retrieved_contexts=["c"], reference="  "
    )
    assert s.reference is None
    assert s.has_reference() is False


def test_no_reference_is_optional():
    s = EvalSample(user_input="q", response="a", retrieved_contexts=["c"])
    assert s.has_reference() is False


def test_is_nan_helper():
    assert is_nan(float("nan")) is True
    assert is_nan(0.0) is False
    assert is_nan(None) is False
    assert is_nan("x") is False
