"""RagasEvaluator 单元测试（离线，桩替换 metric.ascore 与后端初始化）。

覆盖：
- 四指标正常返回 0~1
- NaN / None 记为 failed（value=None），绝不折算为 0
- 缺 reference 时 Context Precision/Recall 记为 skipped
- 单指标抛异常不影响其它指标，且触发重试
- 同步 / 异步接口结果一致
- 批量评测产出聚合报告
"""

from __future__ import annotations

import math

import pytest

from scripts.ragas_eval.config import RagasEvalConfig
from scripts.ragas_eval.evaluator import RagasEvaluator
from scripts.ragas_eval.models import EvalSample


class _FakeResult:
    def __init__(self, value):
        self.value = value


class _FakeMetric:
    """可控桩：按 name 返回固定值，或抛异常/NaN；记录调用次数供重试断言。"""

    def __init__(self, name, value=0.8, raise_times=0):
        self.name = name
        self.value = value
        self.raise_times = raise_times
        self.calls = 0
        self.last_kwargs = None

    async def ascore(self, **kwargs):
        self.calls += 1
        self.last_kwargs = kwargs
        if self.calls <= self.raise_times:
            raise RuntimeError(f"boom-{self.name}")
        return _FakeResult(self.value)


def _make_evaluator(monkeypatch, metrics):
    """构造一个跳过真实后端初始化、注入桩 metric 的评测器。"""
    cfg = RagasEvalConfig(api_key="test-key", max_retries=3, retry_base_delay_seconds=0)
    monkeypatch.setattr(RagasEvaluator, "_init_backend", lambda self: None)
    ev = RagasEvaluator(config=cfg)
    ev._metrics = metrics
    return ev


def _all_metrics(**overrides):
    names = ["faithfulness", "answer_relevancy", "context_precision", "context_recall"]
    m = {n: _FakeMetric(n, value=0.8) for n in names}
    m.update(overrides)
    return m


@pytest.mark.asyncio
async def test_four_metrics_normal(monkeypatch, base_sample_dict):
    ev = _make_evaluator(monkeypatch, _all_metrics())
    res = await ev.aevaluate(base_sample_dict)
    assert res.faithfulness == 0.8
    assert res.answer_relevancy == 0.8
    assert res.context_precision == 0.8
    assert res.context_recall == 0.8
    assert res.errors == []
    assert all(sc.status == "ok" for sc in res.metrics.values())


@pytest.mark.asyncio
async def test_nan_becomes_none_not_zero(monkeypatch, base_sample_dict):
    metrics = _all_metrics(
        faithfulness=_FakeMetric("faithfulness", value=float("nan"))
    )
    ev = _make_evaluator(monkeypatch, metrics)
    res = await ev.aevaluate(base_sample_dict)
    # NaN 必须为 None（failed），绝不是 0.0
    assert res.faithfulness is None
    assert res.metrics["faithfulness"].status == "failed"
    assert res.faithfulness != 0.0


@pytest.mark.asyncio
async def test_missing_reference_skips_context_metrics(monkeypatch):
    ev = _make_evaluator(monkeypatch, _all_metrics())
    sample = {
        "user_input": "q",
        "response": "a",
        "retrieved_contexts": ["ctx"],
        # 无 reference
    }
    res = await ev.aevaluate(sample)
    assert res.faithfulness == 0.8
    assert res.answer_relevancy == 0.8
    assert res.context_precision is None
    assert res.context_recall is None
    assert res.metrics["context_precision"].status == "skipped"
    assert res.metrics["context_recall"].status == "skipped"
    # skipped 不算失败
    assert res.errors == []


@pytest.mark.asyncio
async def test_metric_retry_then_success(monkeypatch, base_sample_dict):
    # 前两次抛错，第三次成功；应重试并最终成功。
    flaky = _FakeMetric("faithfulness", value=0.75, raise_times=2)
    ev = _make_evaluator(monkeypatch, _all_metrics(faithfulness=flaky))
    res = await ev.aevaluate(base_sample_dict)
    assert flaky.calls == 3
    assert res.faithfulness == 0.75
    assert res.metrics["faithfulness"].status == "ok"


@pytest.mark.asyncio
async def test_one_metric_failure_isolated(monkeypatch, base_sample_dict):
    # faithfulness 每次都抛错（超过 max_retries），其它指标不受影响。
    broken = _FakeMetric("faithfulness", raise_times=99)
    ev = _make_evaluator(monkeypatch, _all_metrics(faithfulness=broken))
    res = await ev.aevaluate(base_sample_dict)
    assert res.faithfulness is None
    assert res.metrics["faithfulness"].status == "failed"
    assert res.answer_relevancy == 0.8       # 其它指标照常
    assert res.context_precision == 0.8
    assert len(res.errors) == 1


@pytest.mark.asyncio
async def test_context_recall_receives_user_input(monkeypatch, base_sample_dict):
    # 回归：0.4.3 的 ContextRecall.ascore 需要 user_input（参考实现遗漏）。
    cr = _FakeMetric("context_recall", value=0.6)
    ev = _make_evaluator(monkeypatch, _all_metrics(context_recall=cr))
    await ev.aevaluate(base_sample_dict)
    assert "user_input" in cr.last_kwargs
    assert "reference" in cr.last_kwargs
    assert "retrieved_contexts" in cr.last_kwargs


@pytest.mark.asyncio
async def test_batch_produces_aggregation(monkeypatch, base_sample_dict):
    ev = _make_evaluator(monkeypatch, _all_metrics())
    s2 = dict(base_sample_dict)
    s2["sample_id"] = "paper001_L2_0002"
    s2["level"] = "L2"
    report = await ev.aevaluate_batch([base_sample_dict, s2])
    assert len(report.results) == 2
    assert "faithfulness" in report.overall
    assert set(report.by_level.keys()) == {"L1", "L2"}
    assert "ragas_version" in report.run_manifest
    # JSON 可序列化
    assert report.to_json()


def test_sync_matches_async(monkeypatch, base_sample_dict):
    ev = _make_evaluator(monkeypatch, _all_metrics())
    res = ev.evaluate(base_sample_dict)   # 同步封装
    assert res.faithfulness == 0.8
    assert res.answer_relevancy == 0.8


def test_manifest_excludes_api_key(monkeypatch):
    ev = _make_evaluator(monkeypatch, _all_metrics())
    manifest = ev.run_manifest()
    assert "api_key" not in manifest["evaluator"]
    assert manifest["evaluator"]["judge_model"] == "qwen-max"
