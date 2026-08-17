"""CLI：从 PDF 构建四层 Gold QA 数据集（规范 §36 的 build_dataset.py）。

用法：
    python build_gold_dataset.py --pdf docs/B.pdf --paper-id B \
        --out outputs/gold_B --n 20

产物写入 --out 目录：
    gold_dataset.jsonl   通过审核的四层样本（含 claims / reference_contexts）
    rejected.jsonl       被拒候选（诊断产出率）
    run_manifest.json    模型/prompt版本/证据统计/配额（可复现）
    summary.csv          逐样本速览

这一步只生成 Gold 数据集，**不运行被测 RAG、不算 RAGAS 指标**。
拿到 gold_dataset.jsonl 后，交给 run_ragas_eval.py 做真实检索 + 评测。
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from scripts.gold_qa import GoldQAConfig
from scripts.gold_qa.pipeline import GoldQAPipeline
from scripts.gold_qa.io_utils import write_all


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="构建四层 Gold QA 数据集")
    p.add_argument("--pdf", required=True, help="输入 PDF（须与被测 RAG 相同）")
    p.add_argument("--paper-id", default=None, help="论文 ID（默认取文件名）")
    p.add_argument("--out", default="outputs/gold_dataset", help="输出目录")
    p.add_argument("--n", type=int, default=None, help="目标样本数（覆盖配置）")
    p.add_argument("--no-ablation", action="store_true", help="跳过证据消融（省钱但放过伪多跳）")
    return p.parse_args(argv)


async def _run(args) -> int:
    config = GoldQAConfig.from_env()
    if args.n is not None:
        config.target_samples = args.n
    if args.no_ablation:
        config.run_ablation = False

    pipeline = GoldQAPipeline(config)
    result = await pipeline.build(args.pdf, paper_id=args.paper_id)

    paths = write_all(result, args.out)

    print("\n=== Gold QA 构建完成 ===")
    print(f"接受样本：{len(result.samples)}  | 拒绝候选：{len(result.rejected)}")
    print("按层级：", result.level_counts())
    print("证据统计：", result.evidence_stats.get("evidence_count"), "条")
    print("产物：")
    for k, v in paths.items():
        print(f"  {k:14s} {v}")
    if not result.samples:
        print("\n[warn] 未产出任何样本，请检查模型可用性与证据质量（见 rejected.jsonl）。")
        return 1
    return 0


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        return asyncio.run(_run(args))
    except KeyboardInterrupt:
        print("已中断。", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
