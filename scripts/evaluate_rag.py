"""evaluate_rag 节点：PPT 产出后，用 Gold QA 数据集自动触发 RAGAS 四指标评测。

设计要点：
- **复用同一份索引**：直接用 state["vectorstore"]（即产出本次 PPT 的那份 RAG 索引），
  绝不重建 —— 评的就是刚才产 PPT 的那个检索器，且省去重复解析/建库。
- **绝不打断交付**：评测缺前置（无 gold 集 / 无向量库）或运行异常时，仅记录 warning、
  把 ragas_report 置 None，**不设置 state["error"]**。PPT 已经产出，评测失败不该抹掉它。
- **no-leak / NaN 预过滤**：全部委托给 scripts/rag_evaluation.py 的共享核心，与 CLI 同源。
"""

from __future__ import annotations

import os
from typing import Any, Dict

from .utils import PPTState
from .rag_evaluation import (
    resolve_gold_path,
    evaluate_rag_on_vectorstore_sync,
    overall_means,
)


def _warn(state: PPTState, message: str) -> None:
    """把一条评测告警写入 state["warnings"]，不影响 PPT 交付。"""
    warnings = state.setdefault("warnings", [])
    warnings.append({"stage": "evaluate_rag", "level": "info", "message": message})


def evaluate_rag(state: PPTState) -> PPTState:
    """PPT 生成完成后自动跑 RAGAS 评测，把分数写回 state。"""
    # 上游已失败：PPT 没产出，无从评测，直接透传。
    if state.get("error"):
        return state

    # 默认产物：无评测（缺前置时保持该形态）。
    state["ragas_report"] = None
    state["ragas_scores"] = {}
    state["ragas_report_path"] = ""

    vs = state.get("vectorstore")
    if not vs:
        _warn(state, "无 vectorstore，跳过 RAG 自评。")
        return state

    gold_path = resolve_gold_path(state.get("pdf_path", ""))
    if not gold_path:
        _warn(
            state,
            "未找到对应的 Gold QA 数据集（outputs/gold_<paper>/gold_dataset.jsonl），跳过 RAG 自评。",
        )
        return state

    out_name = state.get("output_name") or "run"
    out_path = os.path.join("outputs", f"ragas_report_{out_name}.json")
    k = int(state.get("retrieval_k", 5) or 5)

    try:
        report, skipped = evaluate_rag_on_vectorstore_sync(
            vs, gold_path, k=k, out_path=out_path
        )
    except Exception as exc:  # 评测失败绝不打断 PPT 交付
        _warn(state, f"RAG 自评失败（不影响 PPT 交付）：{exc!r}")
        return state

    scores = overall_means(report)
    state["ragas_report"] = report.model_dump()
    state["ragas_scores"] = scores
    state["ragas_report_path"] = out_path
    _warn(
        state,
        f"RAG 自评完成：{len(report.results)} 条评测、跳过 {len(skipped)} 条，报告见 {out_path}。",
    )
    return state
