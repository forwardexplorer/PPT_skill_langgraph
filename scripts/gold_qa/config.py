"""gold_qa 配置：Gold QA 数据集生成的全部可调参数。

设计原则（开发规范 §5.2 / §33 / §40）：

- **模型 ID 绝不硬编码进业务逻辑**：每一层的生成模型、Reference 生成模型、
  独立审核模型都从环境变量读取，可整体替换。
- **Generator 与 Verifier 不同源**：默认生成侧走 Qwen 系列，审核侧走
  DeepSeek（不同厂商模型系列），降低「自己出题自己判题」的相关性偏差。
- **Prompt 版本必须记录**：任何 prompt 改动都会改变 Benchmark 分布，
  版本号随 run_manifest 一起落盘。
- **难度配比可配置**：默认 L1 40% / L2 30% / L3 20% / L4 10%（用户需求 §3.2）。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, asdict, field
from typing import Any, Dict, List

from dotenv import load_dotenv

load_dotenv()

# DashScope 兼容端点：与 scripts/utils.py、scripts/ragas_eval 保持一致。
_DEFAULT_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"


def _get(key: str, default: str) -> str:
    val = os.getenv(key)
    return val if val else default


def _get_int(key: str, default: int) -> int:
    raw = os.getenv(key)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _get_float(key: str, default: float) -> float:
    raw = os.getenv(key)
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


# ---------------------------------------------------------------------------
# Prompt 版本（规范 §33：prompt 变化不得静默发生）
# ---------------------------------------------------------------------------
PROMPT_VERSIONS: Dict[str, str] = {
    "l1": "v1.0",
    "l2": "v1.0",
    "l3": "v1.0",
    "l4": "v1.0",
    "reference": "v1.0",
    "verifier": "v1.0",
    "ablation": "v1.0",
}


@dataclass
class GoldQAConfig:
    """Gold QA 生成配置。用 :meth:`from_env` 构造。"""

    # ---- 凭据 / 端点 ----
    api_key: str = ""
    base_url: str = _DEFAULT_BASE_URL

    # ---- 各层问题生成模型 ----
    # L1/L2 结构化、成本敏感；L3/L4 需要更强的语义综合与推理能力。
    l1_model: str = "qwen-turbo"
    l2_model: str = "qwen-plus-1220"
    l3_model: str = "qvq-max"
    l4_model: str = "qwen3.7-max"

    # ---- Reference 答案生成模型（与问题生成分离的第二次调用，规范 §8）----
    reference_model: str = "qwen3-max"

    # ---- 独立审核模型（必须与 Generator 不同系列，规范 §9）----
    verifier_model: str = "deepseek-v3"

    # ---- 证据消融测试模型（规范 §10）----
    ablation_model: str = "qwen-max"

    # ---- 难度配比（用户需求 §3.2：40/30/20/10）----
    level_ratios: Dict[str, float] = field(
        default_factory=lambda: {"L1": 0.40, "L2": 0.30, "L3": 0.20, "L4": 0.10}
    )
    target_samples: int = 20

    # ---- 生成侧并发 / 稳定性（规范 §31，与 RAGAS Judge 阶段分别限流）----
    max_concurrency: int = 4
    max_retries: int = 3
    request_timeout_seconds: int = 180
    retry_base_delay_seconds: float = 2.0

    # ---- 采样温度：生成需要多样性，审核需要确定性 ----
    generation_temperature: float = 0.7
    verification_temperature: float = 0.0
    max_tokens: int = 4096

    # ---- 证据抽取参数 ----
    min_evidence_chars: int = 120       # 过短的段落不足以支撑一个问题
    max_evidence_chars: int = 2000      # 过长的段落先按句子截断，避免 prompt 膨胀
    l2_evidence_count: int = 3          # L2 每题喂入的候选证据数
    l3_evidence_count: int = 3
    l4_evidence_count: int = 6          # L4 需要跨全文的宏观证据

    # ---- 是否执行消融测试（关闭可显著省钱，但会放过伪多跳样本）----
    run_ablation: bool = True

    # ---- 随机种子：证据采样可复现 ----
    seed: int = 20260814

    def __post_init__(self) -> None:
        if not self.api_key:
            raise ValueError(
                "未找到 DASHSCOPE_API_KEY。请在项目 .env 中配置 DASHSCOPE_API_KEY"
                "（Gold QA 生成复用与大纲生成相同的 DashScope 凭据）。"
            )
        total = sum(self.level_ratios.values())
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"level_ratios 之和必须为 1.0，当前为 {total}")

    @classmethod
    def from_env(cls) -> "GoldQAConfig":
        api_key = os.getenv("GOLDQA_API_KEY") or os.getenv("DASHSCOPE_API_KEY") or ""
        base_url = (
            os.getenv("GOLDQA_BASE_URL")
            or os.getenv("DASHSCOPE_BASE_URL")
            or _DEFAULT_BASE_URL
        )
        ratios = {
            "L1": _get_float("GOLDQA_RATIO_L1", 0.40),
            "L2": _get_float("GOLDQA_RATIO_L2", 0.30),
            "L3": _get_float("GOLDQA_RATIO_L3", 0.20),
            "L4": _get_float("GOLDQA_RATIO_L4", 0.10),
        }
        return cls(
            api_key=api_key,
            base_url=base_url,
            l1_model=_get("GOLDQA_L1_MODEL", "qwen-turbo"),
            l2_model=_get("GOLDQA_L2_MODEL", "qwen-max"),
            l3_model=_get("GOLDQA_L3_MODEL", "qwen3-max"),
            l4_model=_get("GOLDQA_L4_MODEL", "qwen3-max"),
            reference_model=_get("GOLDQA_REFERENCE_MODEL", "qwen3-max"),
            verifier_model=_get("GOLDQA_VERIFIER_MODEL", "deepseek-v3"),
            ablation_model=_get("GOLDQA_ABLATION_MODEL", "qwen-max"),
            level_ratios=ratios,
            target_samples=_get_int("GOLDQA_TARGET_SAMPLES", 20),
            max_concurrency=_get_int("GOLDQA_MAX_CONCURRENCY", 4),
            max_retries=_get_int("GOLDQA_MAX_RETRIES", 3),
            request_timeout_seconds=_get_int("GOLDQA_REQUEST_TIMEOUT", 180),
            retry_base_delay_seconds=_get_float("GOLDQA_RETRY_BASE_DELAY", 2.0),
            generation_temperature=_get_float("GOLDQA_GEN_TEMPERATURE", 0.7),
            verification_temperature=_get_float("GOLDQA_VERIFY_TEMPERATURE", 0.0),
            max_tokens=_get_int("GOLDQA_MAX_TOKENS", 4096),
            min_evidence_chars=_get_int("GOLDQA_MIN_EVIDENCE_CHARS", 120),
            max_evidence_chars=_get_int("GOLDQA_MAX_EVIDENCE_CHARS", 2000),
            run_ablation=_get("GOLDQA_RUN_ABLATION", "1") not in ("0", "false", "False"),
            seed=_get_int("GOLDQA_SEED", 20260814),
        )

    def model_for_level(self, level: str) -> str:
        return {
            "L1": self.l1_model,
            "L2": self.l2_model,
            "L3": self.l3_model,
            "L4": self.l4_model,
        }[level]

    def evidence_count_for_level(self, level: str) -> int:
        return {
            "L1": 1,
            "L2": self.l2_evidence_count,
            "L3": self.l3_evidence_count,
            "L4": self.l4_evidence_count,
        }[level]

    def level_quota(self) -> Dict[str, int]:
        """把比例换算成整数配额，并把舍入余量补给占比最大的层级。

        直接 round() 会让 20 题 * 10% 这类边界情况丢样本，这里保证总数精确。
        """
        quota = {lv: int(self.target_samples * r) for lv, r in self.level_ratios.items()}
        # 至少保证每个有正比例的层级出 1 题，否则 L4 在小数据集上会整层消失。
        for lv, r in self.level_ratios.items():
            if r > 0 and quota[lv] == 0:
                quota[lv] = 1
        drift = self.target_samples - sum(quota.values())
        if drift != 0:
            order = sorted(self.level_ratios, key=lambda lv: -self.level_ratios[lv])
            i = 0
            while drift != 0 and order:
                lv = order[i % len(order)]
                if drift > 0:
                    quota[lv] += 1
                    drift -= 1
                elif quota[lv] > 1:
                    quota[lv] -= 1
                    drift += 1
                i += 1
        return quota

    def manifest(self) -> Dict[str, Any]:
        """可复现快照（脱敏，不含 api_key）。"""
        data = asdict(self)
        data.pop("api_key", None)
        data["prompt_versions"] = dict(PROMPT_VERSIONS)
        data["level_quota"] = self.level_quota()
        return data
