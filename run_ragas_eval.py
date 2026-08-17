"""用 Gold QA 数据集对被测 RAG 做真实的 RAGAS 四指标评测（命令行入口）。

完整链路（详见 markdown/RAGAS评测完整流程.md）：

    gold_dataset.jsonl ──user_input──► [被测 RAG] ──response + retrieved_contexts──┐
            │                                                                      ▼
            └───────────── reference（金标答案）───────────────────► [RAGAS 评分器] ──► 报告
            （reference_contexts 金标原文：既不下发给 RAG，也不进评分器）

铁律（实现见 scripts/rag_evaluation.py，CLI 与图内节点共用同一份）：
  1. 只把 gold 的 user_input 交给 RAG；RAG 必须自己检索出 retrieved_contexts。
  2. 绝不把 gold 的 reference_contexts（金标证据原文）转发给 RAG 或评分器 —— 那会泄露真值。
  3. 结构性会产生 NaN 的样本（空回答 / 空检索）在进入评分器前就剔除。

用法：
    PYTHONPATH=. .venv/Scripts/python.exe run_ragas_eval.py \
        --gold outputs/gold_B/gold_dataset.jsonl --pdf docs/B.pdf \
        --out outputs/ragas_report_B.json --k 5

评分器的 judge/embedding 从 .env 读取；建议：
    RAGAS_JUDGE_MODEL=qwen3-max
    RAGAS_EMBEDDING_MODEL=text-embedding-v4
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from typing import Any, Dict

from scripts.parse_pdf import parse_pdf
from scripts.build_vectorstore import build_vectorstore

# 评测核心（no-leak 载入、跑 RAG、组装、NaN 预过滤、编排）单一事实来源。
from scripts.rag_evaluation import (
    load_gold_dataset,
    split_valid_and_nan,
    evaluate_rag_on_vectorstore,
)


# ---------------------------------------------------------------------------
# 建/取向量库（按图的真实顺序 parse_pdf -> build_vectorstore）
# ---------------------------------------------------------------------------
def build_index(pdf_path: str) -> dict:
    """跑 parse_pdf -> build_vectorstore，返回 vectorstore 字典。

    build_vectorstore 本身不解析 PDF，它只消费 parse_pdf 写入 state 的
    vector_docs / text_parents+text_children / chunks（三者按优先级取一）。
    两个节点都把失败写进 state["error"] 而非抛异常（图里靠 should_continue 短路），
    这里逐步检查并转成异常，否则真实错误会被后续的 KeyError 掩盖。
    """
    state: Dict[str, Any] = {"pdf_path": pdf_path}

    state = parse_pdf(state)
    if state.get("error"):
        raise RuntimeError(f"parse_pdf 失败: {state['error']}")

    state = build_vectorstore(state)
    if state.get("error"):
        raise RuntimeError(f"build_vectorstore 失败: {state['error']}")

    return state["vectorstore"]


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def parse_args(argv=None):
    p = argparse.ArgumentParser(description="用 Gold QA 数据集评测被测 RAG（RAGAS 四指标）")
    p.add_argument("--gold", default="outputs/gold_B/gold_dataset.jsonl",
                   help="Gold QA 数据集 jsonl")
    p.add_argument("--pdf", default="docs/B.pdf",
                   help="被测 RAG 索引用的 PDF（须与建 gold 集时相同）")
    p.add_argument("--out", default="outputs/ragas_report_B.json", help="报告输出路径")
    p.add_argument("--k", type=int, default=5, help="hybrid_search 检索条数")
    return p.parse_args(argv)


async def main(argv=None) -> int:
    args = parse_args(argv)

    # 1) 建/取向量库（与被测 RAG 相同的 PDF 与索引策略）
    print(f"[1/4] 构建索引：{args.pdf}")
    vs = build_index(args.pdf)

    # 2) 载入 gold（显式剔除 reference_contexts）
    print(f"[2/4] 载入 Gold QA：{args.gold}")
    gold = load_gold_dataset(args.gold)
    print(f"      载入 {len(gold)} 条 gold 样本")

    # 3+4) 逐题跑 RAG、剔除结构性 NaN 样本、评测并写报告（共享编排入口）
    print(f"[3/4] 逐题运行被测 RAG（k={args.k}）……")
    print(f"[4/4] RAGAS 评测中……")
    report, skipped = await evaluate_rag_on_vectorstore(
        vs, args.gold, k=args.k, out_path=args.out
    )

    # 显式区分「全指标有效」与「含 failed」的样本
    fully_valid, has_nan = split_valid_and_nan(report)

    print("\n=== 评测完成 ===")
    print(f"报告：{args.out}")
    print(f"跳过（空检索/空回答，未进评分器）：{len(skipped)} 条")
    print(f"全指标有效样本：{len(fully_valid)}  | 含 failed 指标样本：{len(has_nan)}")
    if has_nan:
        print(f"  含 failed 的样本（建议排查 judge 是否为 qwen3-max）：{has_nan}")
    print("整体：")
    for name, st in report.overall.items():
        print(f"  {name:20s} mean={st.mean} valid={st.valid_count} failed={st.failed_count}")
    print("按层级：")
    for lvl, metrics in report.by_level.items():
        row = " ".join(f"{k[:4]}={v.mean}" for k, v in metrics.items())
        print(f"  {lvl}: {row}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except KeyboardInterrupt:
        print("已中断。", file=sys.stderr)
        raise SystemExit(130)
