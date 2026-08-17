"""ragas_eval 的异常层级。

所有对外抛出的异常都继承自 :class:`RagasEvalError`，方便调用方用单一 except
捕获本工具的全部错误；同时细分子类以便区分「输入问题」「初始化问题」「评测运行
问题」，对应需求 #4 的清晰错误信息。
"""

from __future__ import annotations


class RagasEvalError(Exception):
    """ragas_eval 所有异常的基类。"""


class InputValidationError(RagasEvalError):
    """输入参数缺失、类型错误或格式非法（如 retrieved_contexts 为空）。"""


class EvaluatorInitError(RagasEvalError):
    """评估器初始化失败：缺少 API Key、依赖导入失败、模型工厂构造失败等。"""


class MetricComputationError(RagasEvalError):
    """单个指标计算过程中的失败（LLM 调用异常、超时、返回不可解析等）。

    注意：单指标失败**不应**中断整个样本评测——调用方应捕获后把该指标记为
    ``None`` 并记录到 errors，而不是丢弃整个样本（见开发规范 §30）。
    """

    def __init__(self, metric: str, message: str):
        self.metric = metric
        super().__init__(f"[{metric}] {message}")
