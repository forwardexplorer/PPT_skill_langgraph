"""Gold QA 产物落盘（规范 §24）：gold_dataset.jsonl / rejected / manifest / CSV。"""

from __future__ import annotations

import csv
import json
import os
from typing import List

from .models import GoldSample, RejectedCandidate
from .pipeline import GoldQAResult


def _ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def write_gold_dataset(samples: List[GoldSample], path: str) -> None:
    """每行一个完整 GoldSample（含 claims / reference_contexts）。"""
    with open(path, "w", encoding="utf-8") as f:
        for s in samples:
            f.write(json.dumps(s.model_dump(), ensure_ascii=False) + "\n")


def write_rejected(rejected: List[RejectedCandidate], path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for r in rejected:
            f.write(json.dumps(r.model_dump(), ensure_ascii=False) + "\n")


def write_manifest(manifest: dict, path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)


def write_summary_csv(samples: List[GoldSample], path: str) -> None:
    """逐样本一行，便于人工抽检问题质量与层级分布。"""
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow([
            "sample_id", "level", "question_type", "n_claims",
            "n_evidence", "verified", "minimal_evidence_verified",
            "user_input", "reference",
        ])
        for s in samples:
            w.writerow([
                s.sample_id, s.level, s.question_type, len(s.required_claims),
                len(s.reference_context_ids), s.verified, s.minimal_evidence_verified,
                s.user_input, s.reference,
            ])


def write_all(result: GoldQAResult, out_dir: str) -> dict:
    """把一次运行的全部产物写入 out_dir，返回路径字典。"""
    _ensure_dir(out_dir)
    paths = {
        "gold_dataset": os.path.join(out_dir, "gold_dataset.jsonl"),
        "rejected": os.path.join(out_dir, "rejected.jsonl"),
        "manifest": os.path.join(out_dir, "run_manifest.json"),
        "summary_csv": os.path.join(out_dir, "summary.csv"),
    }
    write_gold_dataset(result.samples, paths["gold_dataset"])
    write_rejected(result.rejected, paths["rejected"])
    write_manifest(result.run_manifest, paths["manifest"])
    write_summary_csv(result.samples, paths["summary_csv"])
    return paths
