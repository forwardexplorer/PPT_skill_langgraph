"""聚合逻辑：把逐样本结果汇总为 overall / by_level / by_question_type 统计。

统计口径（规范 §22）：mean / median / std / min / max / valid_count / failed_count。
仅对 status=ok 的有效分数参与数值统计；失败或跳过的计入 failed_count，绝不当作 0。
"""

from __future__ import annotations

import statistics
from typing import Dict, List, Optional

from .models import EvalReport, MetricStats, SampleResult

_METRICS = ("faithfulness", "answer_relevancy", "context_precision", "context_recall")


def _collect(results: List[SampleResult], metric: str) -> tuple[List[float], int]:
    """返回 (有效分数列表, 失败计数)。跳过(skipped)的样本不计入失败。"""
    values: List[float] = []
    failed = 0
    for r in results:
        score = r.metrics.get(metric)
        if score is None:
            continue
        if score.status == "ok" and isinstance(score.value, (int, float)):
            values.append(float(score.value))
        elif score.status == "failed":
            failed += 1
    return values, failed


def _stats(values: List[float], failed: int, digits: int) -> MetricStats:
    if not values:
        return MetricStats(valid_count=0, failed_count=failed)

    def rnd(x: float) -> float:
        return round(x, digits)

    return MetricStats(
        mean=rnd(statistics.fmean(values)),
        median=rnd(statistics.median(values)),
        std=rnd(statistics.pstdev(values)) if len(values) > 1 else 0.0,
        min=rnd(min(values)),
        max=rnd(max(values)),
        valid_count=len(values),
        failed_count=failed,
    )


def _aggregate_group(results: List[SampleResult], digits: int) -> Dict[str, MetricStats]:
    out: Dict[str, MetricStats] = {}
    for metric in _METRICS:
        values, failed = _collect(results, metric)
        out[metric] = _stats(values, failed, digits)
    return out


def _group_by(results: List[SampleResult], key: str) -> Dict[str, List[SampleResult]]:
    groups: Dict[str, List[SampleResult]] = {}
    for r in results:
        val: Optional[str] = getattr(r, key, None)
        if not val:
            continue
        groups.setdefault(val, []).append(r)
    return groups


def build_report(
    results: List[SampleResult],
    *,
    run_manifest: Optional[dict] = None,
    digits: int = 3,
) -> EvalReport:
    """由逐样本结果构建完整报告（含整体与分层聚合）。"""
    overall = _aggregate_group(results, digits)

    by_level = {
        level: _aggregate_group(group, digits)
        for level, group in sorted(_group_by(results, "level").items())
    }
    by_qtype = {
        qt: _aggregate_group(group, digits)
        for qt, group in sorted(_group_by(results, "question_type").items())
    }

    return EvalReport(
        results=results,
        overall=overall,
        by_level=by_level,
        by_question_type=by_qtype,
        run_manifest=run_manifest or {},
    )
