"""ragas_eval —— 面向 PPT_skill_langgraph 的独立 RAGAS 四指标评测工具。

评测 RAG 流程的四项核心指标：
- Faithfulness（忠实度）
- Answer Relevancy（答案相关性）
- Context Precision（上下文精确率）
- Context Recall（上下文召回率）

快速上手
--------
>>> from scripts.ragas_eval import RagasEvaluator, EvalSample
>>> evaluator = RagasEvaluator()                      # 从 .env 读取配置
>>> result = evaluator.evaluate({                     # 同步单样本
...     "user_input": "论文提出的系统由哪些模块组成？",
...     "response": "由检索、推理和回答生成三个模块组成。",
...     "retrieved_contexts": ["The system consists of retrieval, reasoning, and generation modules."],
...     "reference": "检索模块、推理模块、回答生成模块。",
... })
>>> print(result.summary_text())

异步与批量：
>>> report = await evaluator.aevaluate_batch([sample1, sample2, ...])
>>> print(report.to_json())

也提供便捷函数 :func:`evaluate_sample` / :func:`evaluate_samples`，无需显式管理
评测器实例。
"""

from __future__ import annotations

from typing import List, Optional, Union

# 导入即触发 vertexai 兼容补丁（在任何 ragas 导入之前）。
from ._compat import ensure_ragas_importable

ensure_ragas_importable()

from .config import RagasEvalConfig
from .exceptions import (
    RagasEvalError,
    InputValidationError,
    EvaluatorInitError,
    MetricComputationError,
)
from .models import (
    EvalSample,
    MetricScore,
    SampleResult,
    MetricStats,
    EvalReport,
)
from .evaluator import RagasEvaluator

__all__ = [
    "RagasEvaluator",
    "RagasEvalConfig",
    "EvalSample",
    "MetricScore",
    "SampleResult",
    "MetricStats",
    "EvalReport",
    "RagasEvalError",
    "InputValidationError",
    "EvaluatorInitError",
    "MetricComputationError",
    "evaluate_sample",
    "evaluate_samples",
]

__version__ = "0.1.0"


def evaluate_sample(
    sample: Union[EvalSample, dict],
    config: Optional[RagasEvalConfig] = None,
) -> SampleResult:
    """便捷函数：同步评测单个样本（内部临时构造评测器）。"""
    return RagasEvaluator(config=config).evaluate(sample)


def evaluate_samples(
    samples: List[Union[EvalSample, dict]],
    config: Optional[RagasEvalConfig] = None,
) -> EvalReport:
    """便捷函数：同步批量评测并返回聚合报告。"""
    return RagasEvaluator(config=config).evaluate_batch(samples)
