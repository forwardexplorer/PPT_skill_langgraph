"""可复用的 RAG 评测核心（供 CLI run_ragas_eval.py 与图内 evaluate_rag 节点共用）。

单一事实来源：no-leak（绝不下发/转发金标原文）与 NaN 预过滤的逻辑只在这里实现一份。

    gold_dataset.jsonl ──user_input──► [被测 RAG] ──response + retrieved_contexts──┐
            │                                                                      ▼
            └───────────── reference（金标答案）───────────────────► [RAGAS 评分器] ──► 报告
            （reference_contexts 金标原文：既不下发给 RAG，也不进评分器）

铁律：
  1. 只把 gold 的 user_input 交给 RAG；RAG 必须自己检索出 retrieved_contexts。
  2. 绝不把 gold 的 reference_contexts（金标证据原文）转发给 RAG 或评分器 —— 那会泄露真值。
  3. 结构性会产生 NaN 的样本（空回答 / 空检索）在进入评分器前就剔除。
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional, Tuple

from .retrieval import hybrid_search
from .ragas_eval import RagasEvaluator


# ---------------------------------------------------------------------------
# 载入 Gold QA 数据集（只取评测需要的字段，显式丢弃 reference_contexts）
# ---------------------------------------------------------------------------
# 金标原文字段：绝不能进入 RAG 或评分器（会泄露真值）。载入时直接剔除。
_FORBIDDEN_LEAK_FIELDS = ("reference_contexts",)

# 允许从 gold 透传给评分器的字段（EvalSample 认得的、且不泄露的）。
_GOLD_PASSTHROUGH = (
    "sample_id", "paper_id", "level", "question_type", "reference_context_ids",
)

# 用于「区分全指标有效 / 含 failed」的四指标名。
_METRIC_FIELDS = ("faithfulness", "answer_relevancy", "context_precision", "context_recall")


def load_gold_dataset(path: str) -> List[Dict[str, Any]]:
    """读取 gold_dataset.jsonl，逐行返回精简后的 gold 记录。

    每条只保留：user_input（给 RAG）、reference（金标答案，给评分器）、
    以及用于分层聚合/诊断的元数据；**主动删除 reference_contexts** 以杜绝泄露。
    """
    gold: List[Dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError as exc:
                print(f"[warn] 第 {lineno} 行 JSON 解析失败，跳过：{exc}")
                continue

            question = (rec.get("user_input") or "").strip()
            if not question:
                print(f"[warn] 第 {lineno} 行缺少 user_input，跳过")
                continue

            item: Dict[str, Any] = {
                "user_input": question,
                "reference": (rec.get("reference") or "").strip() or None,
            }
            for k in _GOLD_PASSTHROUGH:
                if k in rec:
                    item[k] = rec[k]
            # 防御：确保任何泄露字段都不在返回结构里。
            for bad in _FORBIDDEN_LEAK_FIELDS:
                item.pop(bad, None)
            gold.append(item)

    if not gold:
        raise RuntimeError(f"未从 {path} 载入任何 gold 样本")
    return gold


# ---------------------------------------------------------------------------
# 对单个问题真实跑一次被测 RAG（只给 question）
# ---------------------------------------------------------------------------
def run_target_rag(vectorstore, question: str, k: int = 5) -> Tuple[str, List[dict]]:
    """真实跑一次被测 RAG：只给 question，返回 (回答, 检索父块)。

    RAG 必须靠自己的 hybrid_search 挣得 retrieved_contexts；这里绝不注入任何金标证据。
    """
    blocks = hybrid_search(vectorstore, question, k=k)
    if not blocks:
        return "", []
    context = "\n\n".join(b["content"] for b in blocks)

    from .generate_outline import get_client
    from .utils import QWEN_MODEL

    resp = get_client().chat.completions.create(
        model=QWEN_MODEL,
        messages=[
            {"role": "system", "content": "只依据给定资料回答问题，简洁准确。"},
            {"role": "user", "content": f"资料：\n{context}\n\n问题：{question}"},
        ],
        temperature=0.3,
    )
    answer = (resp.choices[0].message.content or "").strip()
    return answer, blocks


# ---------------------------------------------------------------------------
# 组装 EvalSample，并在进评分器前剔除结构性会产 NaN 的样本
# ---------------------------------------------------------------------------
def assemble_samples(
    vectorstore, gold: List[Dict[str, Any]], k: int = 5
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """对每条 gold 跑 RAG 并组装 EvalSample。返回 (可评测样本, 被跳过样本)。

    跳过规则（避免把注定 NaN/failed 的样本喂进评分器）：
      - 检索为空（retrieved_contexts 空）→ Context 指标必 NaN，EvalSample 也会校验失败；
      - RAG 回答为空 → Faithfulness / Answer Relevancy 无从计算。
    """
    samples: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []

    for i, item in enumerate(gold):
        question = item["user_input"]
        answer, blocks = run_target_rag(vectorstore, question, k=k)

        if not blocks:
            skipped.append({**item, "_skip_reason": "检索返回空（retrieved_contexts 为空）"})
            print(f"[skip] {item.get('sample_id', i)}：检索为空")
            continue
        if not answer.strip():
            skipped.append({**item, "_skip_reason": "RAG 回答为空"})
            print(f"[skip] {item.get('sample_id', i)}：RAG 回答为空")
            continue

        sample: Dict[str, Any] = {
            # 来自 gold
            "user_input": question,
            "reference": item.get("reference"),
            # 来自被测 RAG（自行挣得）
            "response": answer,
            "retrieved_contexts": [b["content"] for b in blocks],
            "retrieved_context_ids": [b.get("id") for b in blocks],
            # 透传的可追溯元数据（reference_context_ids 仅诊断，不参与打分）
            "sample_id": item.get("sample_id", f"sample_{i:04d}"),
            "paper_id": item.get("paper_id"),
            "level": item.get("level"),
            "question_type": item.get("question_type"),
            "reference_context_ids": item.get("reference_context_ids"),
        }
        samples.append(sample)

    return samples, skipped


# ---------------------------------------------------------------------------
# 评测后：把 NaN/failed 结果从聚合视图里挑出来，避免污染横向比较
# ---------------------------------------------------------------------------
def split_valid_and_nan(report) -> Tuple[List[str], List[str]]:
    """返回 (四指标全部有效的 sample_id, 至少一个指标 NaN/failed 的 sample_id)。

    评分器已把 NaN 记为 failed 且不计入 mean；这里再显式列出问题样本，便于复查。
    """
    fully_valid: List[str] = []
    has_nan: List[str] = []
    for r in report.results:
        # None = skipped（如无 reference），不算 NaN 故障；只挑真正 failed 的。
        failed = any(
            (r.metrics.get(m).status == "failed") if r.metrics.get(m) else False
            for m in _METRIC_FIELDS
        )
        if failed:
            has_nan.append(r.sample_id or "?")
        else:
            fully_valid.append(r.sample_id or "?")
    return fully_valid, has_nan


# ---------------------------------------------------------------------------
# 共享编排入口：在既有 vectorstore 上跑完整评测（供图内节点复用同一份索引）
# ---------------------------------------------------------------------------
async def evaluate_rag_on_vectorstore(
    vectorstore,
    gold_path: str,
    k: int = 5,
    out_path: Optional[str] = None,
):
    """在【已构建好的】vectorstore 上跑完整 RAGAS 评测（异步）。

    复用同一份索引 —— 即被测 PPT 实际使用的那份，避免重复解析/建库，也保证
    评的就是产 PPT 的那个 RAG。

    返回 (EvalReport, skipped)。out_path 非空时把报告写入该 JSON 文件。
    """
    gold = load_gold_dataset(gold_path)
    samples, skipped = assemble_samples(vectorstore, gold, k=k)
    if not samples:
        raise RuntimeError("没有任何样本可评测（空检索/空回答全被预过滤），请检查 Milvus 与索引")

    evaluator = RagasEvaluator()
    report = await evaluator.aevaluate_batch(samples)

    # 把跳过清单也写进 manifest，保证「为何是 N 条」可追溯。
    if isinstance(report.run_manifest, dict):
        report.run_manifest["skipped_before_scoring"] = [
            {"sample_id": s.get("sample_id"), "reason": s.get("_skip_reason")}
            for s in skipped
        ]

    if out_path:
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(report.to_json())

    return report, skipped


def evaluate_rag_on_vectorstore_sync(
    vectorstore,
    gold_path: str,
    k: int = 5,
    out_path: Optional[str] = None,
):
    """evaluate_rag_on_vectorstore 的同步封装（供同步的 LangGraph 节点调用）。

    仅在没有运行中事件循环时可用（graph.invoke 是同步的，满足该前提）。
    """
    import asyncio

    return asyncio.run(
        evaluate_rag_on_vectorstore(vectorstore, gold_path, k=k, out_path=out_path)
    )


# ---------------------------------------------------------------------------
# Gold 数据集路径解析
# ---------------------------------------------------------------------------
def resolve_gold_path(pdf_path: str, paper_id: Optional[str] = None) -> Optional[str]:
    """把 PDF / paper_id 映射到 outputs/gold_<paper>/gold_dataset.jsonl。

    paper = paper_id 或 PDF 文件名（去扩展名）。找不到文件返回 None（调用方据此优雅跳过）。
    """
    paper = paper_id or os.path.splitext(os.path.basename(pdf_path or ""))[0]
    if not paper:
        return None
    candidate = os.path.join("outputs", f"gold_{paper}", "gold_dataset.jsonl")
    return candidate if os.path.exists(candidate) else None


def overall_means(report) -> Dict[str, Optional[float]]:
    """从 EvalReport 抽取每指标 mean，作为紧凑的分数摘要。"""
    return {name: st.mean for name, st in report.overall.items()}
