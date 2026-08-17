"""反思逻辑：把 RAGAS 评测报告转成对 PPT_skill_langgraph 流程的改进建议。

本模块只做「读报告 → 出建议」，不耦合 LangGraph、不重跑流水线（按需求：只给建议）。
外层反思智能体（reflection_agent.py）负责编排「跑图 → 反思 → 呈现给用户」。

设计：
- LLM 反思（qwen）为主路径：把分数摘要 + 真实可调旋钮清单交给模型，产出诊断与建议。
- 断网/额度/异常时有确定性兜底：按最弱指标给规则化建议，保证离线也有可用输出。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

# 四指标的中文名与「低分意味着什么、能怎么调」的对照，既喂给 LLM 也用于兜底。
_METRIC_CN = {
    "faithfulness": "忠实度（回答是否被检索上下文支撑）",
    "answer_relevancy": "答案相关性（回答是否贴合问题）",
    "context_precision": "上下文精确率（相关片段是否排在前面）",
    "context_recall": "上下文召回率（标准答案所需信息是否被检索覆盖）",
}

# PPT_skill_langgraph 里真实存在、可被调整的旋钮（供 LLM 参考，避免它建议不存在的东西）。
TUNABLE_KNOBS_DOC = """\
可调旋钮（PPT_skill_langgraph 现有）：
1. retrieval_k：hybrid_search 返回的父块数量（generate_outline 与 evaluate_rag 都读它）。
   召回率低 → 增大 k；精确率低 → 减小 k 或提升排序质量。
2. 融合权重 DEFAULT_VECTOR_WEIGHT / DEFAULT_BM25_WEIGHT（scripts/retrieval.py，默认 0.6/0.4）。
   专有名词/公式编号召回差 → 提高 BM25 权重；语义匹配差 → 提高向量权重。
3. 父子块切分策略（scripts/chunking.py 的块大小/重叠）：子块过大→精确率降，过小→召回上下文残缺。
4. 生成侧 OUTLINE_SYSTEM_PROMPT / run_target_rag 的 system 提示：忠实度低多为「答超出资料」。
5. few-shot 提示（load_fewshot）：影响大纲风格，与检索质量关系较弱。
6. embedding 模型（bge-m3）与 Milvus 索引参数：召回整体偏低时的深层旋钮。"""


def _fmt(x: Optional[float]) -> str:
    return f"{x:.3f}" if isinstance(x, (int, float)) else "N/A"


def format_scores_block(scores: Dict[str, Any]) -> str:
    """把 {指标: mean} 摘要格式化成人类可读的多行文本。"""
    lines = ["RAG 自评（RAGAS 四指标，均值）："]
    for key, cn in _METRIC_CN.items():
        if key in scores:
            lines.append(f"  - {cn}：{_fmt(scores.get(key))}")
    return "\n".join(lines)


def build_reflection_input(report_dict: Dict[str, Any]) -> Dict[str, Any]:
    """从完整报告 dict 提炼紧凑摘要：整体均值 / 分层 / 失败计数 / 最弱指标。"""
    overall_raw = report_dict.get("overall", {}) or {}
    overall = {k: (v or {}).get("mean") for k, v in overall_raw.items()}

    by_level: Dict[str, Dict[str, Any]] = {}
    for lvl, metrics in (report_dict.get("by_level", {}) or {}).items():
        by_level[lvl] = {k: (v or {}).get("mean") for k, v in (metrics or {}).items()}

    failed_total = sum((v or {}).get("failed_count", 0) for v in overall_raw.values())

    # 最弱指标：只在有数值的指标里取最小 mean。
    valued = {k: v for k, v in overall.items() if isinstance(v, (int, float))}
    weakest = min(valued, key=valued.get) if valued else None

    return {
        "overall": overall,
        "by_level": by_level,
        "failed_total": failed_total,
        "weakest_metric": weakest,
        "weakest_value": valued.get(weakest) if weakest else None,
        "sample_count": len(report_dict.get("results", []) or []),
    }


def _fallback_suggestions(summary: Dict[str, Any]) -> Dict[str, Any]:
    """确定性兜底：按最弱指标给规则化建议（离线可用）。"""
    weakest = summary.get("weakest_metric")
    suggestions: List[str] = []
    recommended: Dict[str, Any] = {}

    if weakest == "context_recall":
        suggestions.append("上下文召回率偏低：增大 retrieval_k（如 5→8），或提高 BM25 权重以补专有名词召回。")
        recommended["retrieval_k"] = 8
    elif weakest == "context_precision":
        suggestions.append("上下文精确率偏低：适当减小 retrieval_k 或缩小子块粒度，让相关片段排更前。")
        recommended["retrieval_k"] = 4
    elif weakest == "faithfulness":
        suggestions.append("忠实度偏低：收紧生成侧 system 提示（严格「只依据资料作答，不足则说无法确定」），或增大 k 补足支撑证据。")
    elif weakest == "answer_relevancy":
        suggestions.append("答案相关性偏低：优化查询表述与 OUTLINE_SYSTEM_PROMPT，减少答非所问；检查 embedding 是否合适。")
    else:
        suggestions.append("各指标较均衡：可保持现状，或就分层（L1-L4）最弱的一层针对性调检索。")

    if summary.get("failed_total"):
        suggestions.append(
            f"存在 {summary['failed_total']} 个 failed 指标：确认 RAGAS_JUDGE_MODEL=qwen3-max，"
            "避免嵌套 schema 解析失败。"
        )

    return {
        "diagnosis": f"最弱指标为 {weakest or '未知'}（均值 {_fmt(summary.get('weakest_value'))}）。",
        "suggestions": suggestions,
        "recommended_knobs": recommended,
        "source": "fallback",
    }


def reflect_on_report(
    report_dict: Optional[Dict[str, Any]],
    knobs_doc: str = TUNABLE_KNOBS_DOC,
) -> Dict[str, Any]:
    """读 RAGAS 报告，产出 {diagnosis, suggestions[], recommended_knobs{}, source}。

    report_dict 为 None（没做评测）时返回一条说明。LLM 失败时回退到规则化建议。
    """
    if not report_dict:
        return {
            "diagnosis": "本次运行未产出 RAGAS 报告（无对应 Gold QA 数据集或评测被跳过）。",
            "suggestions": ["为该论文构建 Gold QA 数据集（build_gold_dataset.py）后即可获得自评与改进建议。"],
            "recommended_knobs": {},
            "source": "none",
        }

    summary = build_reflection_input(report_dict)

    prompt = (
        "你是 RAG 流程优化专家。下面是某 PPT 生成系统（先检索后生成大纲）对其检索器做的 "
        "RAGAS 四指标自评摘要。请据此诊断薄弱环节，并给出**具体、可执行**的改进建议，"
        "只针对下列真实存在的旋钮，不要建议系统里没有的东西。\n\n"
        f"整体均值：{summary['overall']}\n"
        f"分层均值(L1-L4)：{summary['by_level']}\n"
        f"最弱指标：{summary['weakest_metric']}（{_fmt(summary['weakest_value'])}），"
        f"failed 指标数：{summary['failed_total']}，样本数：{summary['sample_count']}\n\n"
        f"{knobs_doc}\n\n"
        "请用 JSON 输出：{\"diagnosis\": \"...\", \"suggestions\": [\"...\"], "
        "\"recommended_knobs\": {\"retrieval_k\": 8}}。suggestions 要点尽量 3-5 条。"
    )

    try:
        import json as _json
        from .generate_outline import get_client
        from .utils import QWEN_MODEL

        resp = get_client().chat.completions.create(
            model=QWEN_MODEL,
            messages=[
                {"role": "system", "content": "你输出严格的 JSON，不要额外文字。"},
                {"role": "user", "content": prompt},
            ],
            temperature=0.3,
            response_format={"type": "json_object"},
        )
        data = _json.loads(resp.choices[0].message.content or "{}")
        # 归一化字段，缺失则用兜底补全。
        fb = _fallback_suggestions(summary)
        return {
            "diagnosis": data.get("diagnosis") or fb["diagnosis"],
            "suggestions": data.get("suggestions") or fb["suggestions"],
            "recommended_knobs": data.get("recommended_knobs") or fb["recommended_knobs"],
            "source": "llm",
        }
    except Exception as exc:
        fb = _fallback_suggestions(summary)
        fb["diagnosis"] = f"{fb['diagnosis']}（LLM 反思不可用，改用规则化建议：{exc!r}）"
        return fb


def format_reflection_block(reflection: Dict[str, Any]) -> str:
    """把反思结果格式化成人类可读的多行文本。"""
    lines = ["改进建议（反思智能体）：", f"  诊断：{reflection.get('diagnosis', '')}"]
    for i, s in enumerate(reflection.get("suggestions", []) or [], start=1):
        lines.append(f"  {i}. {s}")
    knobs = reflection.get("recommended_knobs") or {}
    if knobs:
        lines.append(f"  建议旋钮：{knobs}")
    return "\n".join(lines)
