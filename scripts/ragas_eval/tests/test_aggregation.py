"""聚合逻辑单元测试：overall / by_level，以及 NaN/failed 不计入均值。"""

from __future__ import annotations

from scripts.ragas_eval.aggregation import build_report
from scripts.ragas_eval.models import MetricScore, SampleResult


def _mk(level, faith, ar, cp, cr, faith_status="ok"):
    metrics = {
        "faithfulness": MetricScore(name="faithfulness", value=faith, status=faith_status),
        "answer_relevancy": MetricScore(name="answer_relevancy", value=ar, status="ok"),
        "context_precision": MetricScore(name="context_precision", value=cp, status="ok"),
        "context_recall": MetricScore(name="context_recall", value=cr, status="ok"),
    }
    return SampleResult(
        level=level,
        faithfulness=faith,
        answer_relevancy=ar,
        context_precision=cp,
        context_recall=cr,
        metrics=metrics,
    )


def test_overall_mean():
    results = [
        _mk("L1", 0.9, 0.8, 0.7, 0.6),
        _mk("L1", 0.7, 0.6, 0.5, 0.4),
    ]
    report = build_report(results, digits=3)
    assert report.overall["faithfulness"].mean == 0.8
    assert report.overall["faithfulness"].valid_count == 2
    assert report.overall["faithfulness"].min == 0.7
    assert report.overall["faithfulness"].max == 0.9


def test_by_level_grouping():
    results = [
        _mk("L1", 0.95, 0.94, 0.93, 0.96),
        _mk("L2", 0.90, 0.90, 0.80, 0.68),
        _mk("L2", 0.80, 0.80, 0.70, 0.60),
    ]
    report = build_report(results, digits=3)
    assert set(report.by_level.keys()) == {"L1", "L2"}
    assert report.by_level["L2"]["context_recall"].mean == 0.64
    assert report.by_level["L1"]["faithfulness"].valid_count == 1


def test_failed_metric_excluded_from_mean():
    # 一个样本 faithfulness 失败(None)：不应拉低均值，而是计入 failed_count。
    results = [
        _mk("L1", 0.9, 0.8, 0.7, 0.6),
        _mk("L1", None, 0.6, 0.5, 0.4, faith_status="failed"),
    ]
    report = build_report(results, digits=3)
    faith = report.overall["faithfulness"]
    assert faith.mean == 0.9          # 仅有效值参与
    assert faith.valid_count == 1
    assert faith.failed_count == 1


def test_empty_metric_stats():
    results = [_mk("L1", None, None, None, None, faith_status="failed")]
    report = build_report(results, digits=3)
    assert report.overall["faithfulness"].mean is None
    assert report.overall["faithfulness"].valid_count == 0
