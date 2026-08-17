"""RagasEvaluator：四指标评测器（Faithfulness / Answer Relevancy /
Context Precision / Context Recall）。

设计要点
--------
- **环境适配**：导入 ragas 前先打 vertexai 补丁（见 :mod:`._compat`）。
- **配置化**：Judge LLM、Embedding、并发、超时、重试全部来自 :class:`RagasEvalConfig`，
  不硬编码（规范 §5.2）。
- **同步 + 异步**：``aevaluate`` / ``aevaluate_batch`` 为异步主路径；``evaluate`` /
  ``evaluate_batch`` 为同步封装（需求 #2）。
- **鲁棒性**：每个指标独立 try/except，单指标失败不影响其它指标与其它样本；
  NaN 与失败统一记为 None，绝不折算为 0（规范 §30）。
- **并发/稳定性**：asyncio.Semaphore 限流 + 指数退避重试（规范 §31）。
- **可观测**：标准化日志记录输入摘要、逐指标过程、结果与耗时（需求 #5）。
"""

from __future__ import annotations

import asyncio
import time
from typing import Dict, List, Optional, Union

# 关键：必须在 import ragas 之前修复 vertexai 导入冲突。
from ._compat import ensure_ragas_importable

ensure_ragas_importable()

from ragas.llms import llm_factory  # noqa: E402
from ragas.embeddings.base import embedding_factory  # noqa: E402
from ragas.metrics.collections import (  # noqa: E402
    Faithfulness,
    AnswerRelevancy,
    ContextPrecision,
    ContextRecall,
)

from .config import RagasEvalConfig  # noqa: E402
from .exceptions import (  # noqa: E402
    EvaluatorInitError,
    InputValidationError,
)
from .logging_utils import get_logger, truncate  # noqa: E402
from .models import (  # noqa: E402
    EvalReport,
    EvalSample,
    MetricScore,
    SampleResult,
    is_nan,
)
from .aggregation import build_report  # noqa: E402

logger = get_logger()

# 需要 reference 才能计算的指标。
_NEEDS_REFERENCE = {"context_precision", "context_recall"}


def _coerce_sample(sample: Union[EvalSample, dict]) -> EvalSample:
    """把 dict 输入转成校验过的 EvalSample；已是 EvalSample 则原样返回。"""
    if isinstance(sample, EvalSample):
        return sample
    if isinstance(sample, dict):
        try:
            return EvalSample(**sample)
        except Exception as exc:  # pydantic ValidationError 等
            raise InputValidationError(f"输入样本校验失败：{exc}") from exc
    raise InputValidationError(
        f"样本类型非法：期望 EvalSample 或 dict，得到 {type(sample).__name__}"
    )


class RagasEvaluator:
    """封装四大 RAGAS 指标，支持单样本 / 批量、同步 / 异步评测。"""

    def __init__(self, config: Optional[RagasEvalConfig] = None):
        self.config = config or RagasEvalConfig.from_env()
        self._client = None
        self._llm = None
        self._embeddings = None
        self._metrics: Dict[str, object] = {}
        self._init_backend()
        logger.info(
            "RagasEvaluator 就绪 | judge=%s | embedding=%s(dim=%s) | 并发=%s 重试=%s",
            self.config.judge_model,
            self.config.embedding_model,
            self.config.embedding_dimensions,
            self.config.max_concurrency,
            self.config.max_retries,
        )

    # ------------------------------------------------------------------
    # 初始化
    # ------------------------------------------------------------------
    def _init_backend(self) -> None:
        try:
            from openai import AsyncOpenAI
        except ImportError as exc:  # pragma: no cover
            raise EvaluatorInitError(
                "缺少 openai 依赖，无法初始化评测器。"
            ) from exc

        try:
            self._client = AsyncOpenAI(
                api_key=self.config.api_key,
                base_url=self.config.base_url,
                timeout=self.config.request_timeout_seconds,
            )
            self._llm = llm_factory(
                model=self.config.judge_model,
                provider=self.config.judge_provider,
                client=self._client,
                max_tokens=self.config.judge_max_tokens,
            )
            emb_kwargs = {
                "model": self.config.embedding_model,
                "client": self._client,
                "interface": self.config.embedding_interface,
            }
            # text-embedding-v4 支持自定义维度；部分模型不接受该参数，故按需传入。
            if self.config.embedding_dimensions:
                emb_kwargs["dimensions"] = self.config.embedding_dimensions
            try:
                self._embeddings = embedding_factory(
                    self.config.embedding_provider, **emb_kwargs
                )
            except TypeError:
                # 兼容不接受 dimensions 的 embedding 实现。
                emb_kwargs.pop("dimensions", None)
                self._embeddings = embedding_factory(
                    self.config.embedding_provider, **emb_kwargs
                )

            self._metrics = {
                "faithfulness": Faithfulness(llm=self._llm),
                "answer_relevancy": AnswerRelevancy(
                    llm=self._llm,
                    embeddings=self._embeddings,
                    strictness=self.config.answer_relevancy_strictness,
                ),
                "context_precision": ContextPrecision(llm=self._llm),
                "context_recall": ContextRecall(llm=self._llm),
            }
        except EvaluatorInitError:
            raise
        except Exception as exc:
            raise EvaluatorInitError(f"评测器后端初始化失败：{exc!r}") from exc

    # ------------------------------------------------------------------
    # 单指标计算（带重试；返回 MetricScore，绝不抛到样本层）
    # ------------------------------------------------------------------
    async def _score_metric(
        self, metric_name: str, sample: EvalSample
    ) -> MetricScore:
        # reference 缺失 → 跳过需要它的指标（记 skipped，不算失败）。
        if metric_name in _NEEDS_REFERENCE and not sample.has_reference():
            return MetricScore(
                name=metric_name,
                value=None,
                status="skipped",
                explanation="缺少 reference（标准答案），跳过该指标。",
            )

        metric = self._metrics[metric_name]
        kwargs = self._build_kwargs(metric_name, sample)

        last_exc: Optional[Exception] = None
        for attempt in range(1, self.config.max_retries + 1):
            try:
                result = await metric.ascore(**kwargs)
                value = getattr(result, "value", result)

                if value is None or is_nan(value):
                    # NaN / None：评估未成功，记为 failed（value=None），不折算 0。
                    return MetricScore(
                        name=metric_name,
                        value=None,
                        status="failed",
                        explanation="RAGAS 返回 NaN/None，判为评测失败（未折算为 0）。",
                        error="metric returned NaN/None",
                    )

                rounded = round(float(value), self.config.score_round_digits)
                logger.debug(
                    "指标 %s 完成：%.3f（第 %d 次尝试）",
                    metric_name,
                    rounded,
                    attempt,
                )
                return MetricScore(
                    name=metric_name,
                    value=rounded,
                    status="ok",
                    explanation=self._explain(metric_name, rounded),
                )
            except Exception as exc:  # noqa: BLE001 - 指标级隔离
                last_exc = exc
                logger.warning(
                    "指标 %s 第 %d/%d 次尝试失败：%r",
                    metric_name,
                    attempt,
                    self.config.max_retries,
                    exc,
                )
                if attempt < self.config.max_retries:
                    delay = self.config.retry_base_delay_seconds * (2 ** (attempt - 1))
                    await asyncio.sleep(delay)

        return MetricScore(
            name=metric_name,
            value=None,
            status="failed",
            explanation="多次重试后仍失败。",
            error=repr(last_exc),
        )

    @staticmethod
    def _build_kwargs(metric_name: str, sample: EvalSample) -> dict:
        """按 ragas 0.4.3 实测签名构造各指标 ascore 的入参。"""
        if metric_name == "faithfulness":
            return {
                "user_input": sample.user_input,
                "response": sample.response,
                "retrieved_contexts": sample.retrieved_contexts,
            }
        if metric_name == "answer_relevancy":
            return {
                "user_input": sample.user_input,
                "response": sample.response,
            }
        if metric_name == "context_precision":
            return {
                "user_input": sample.user_input,
                "reference": sample.reference,
                "retrieved_contexts": sample.retrieved_contexts,
            }
        if metric_name == "context_recall":
            # 实测 0.4.3 的 ContextRecall.ascore 需要 user_input（参考实现遗漏了它）。
            return {
                "user_input": sample.user_input,
                "retrieved_contexts": sample.retrieved_contexts,
                "reference": sample.reference,
            }
        raise InputValidationError(f"未知指标：{metric_name}")

    @staticmethod
    def _explain(metric_name: str, value: float) -> str:
        band = "高" if value >= 0.8 else ("中" if value >= 0.5 else "低")
        desc = {
            "faithfulness": "回答中受检索上下文支持的比例",
            "answer_relevancy": "回答与问题的贴合程度",
            "context_precision": "相关上下文在检索结果中的排序质量",
            "context_recall": "标准答案所需信息被检索覆盖的比例",
        }[metric_name]
        return f"{desc}：{value:.3f}（{band}）"

    # ------------------------------------------------------------------
    # 异步 API
    # ------------------------------------------------------------------
    async def aevaluate(self, sample: Union[EvalSample, dict]) -> SampleResult:
        """异步评测单个样本，返回结构化 :class:`SampleResult`。"""
        s = _coerce_sample(sample)
        start = time.perf_counter()
        logger.info(
            "评测样本 id=%s level=%s | 问题=%s | 上下文数=%d | 有reference=%s",
            s.sample_id,
            s.level,
            truncate(s.user_input),
            len(s.retrieved_contexts),
            s.has_reference(),
        )

        # 四指标并发计算，彼此隔离。
        names = ["faithfulness", "answer_relevancy", "context_precision", "context_recall"]
        scores = await asyncio.gather(*[self._score_metric(n, s) for n in names])
        metrics = {sc.name: sc for sc in scores}

        result = SampleResult(
            sample_id=s.sample_id,
            paper_id=s.paper_id,
            level=s.level,
            question_type=s.question_type,
            faithfulness=metrics["faithfulness"].value,
            answer_relevancy=metrics["answer_relevancy"].value,
            context_precision=metrics["context_precision"].value,
            context_recall=metrics["context_recall"].value,
            metrics=metrics,
            errors=[
                f"{sc.name}: {sc.error}" for sc in scores if sc.status == "failed"
            ],
            elapsed_seconds=round(time.perf_counter() - start, 3),
        )
        logger.info(
            "样本完成 id=%s | %s | 耗时=%.2fs%s",
            s.sample_id,
            result.summary_text(),
            result.elapsed_seconds,
            f" | 失败指标={len(result.errors)}" if result.errors else "",
        )
        return result

    async def aevaluate_batch(
        self, samples: List[Union[EvalSample, dict]]
    ) -> EvalReport:
        """异步批量评测，返回含聚合的 :class:`EvalReport`。并发受 Semaphore 限流。"""
        if not isinstance(samples, list) or not samples:
            raise InputValidationError("samples 必须是非空列表")

        coerced = [_coerce_sample(s) for s in samples]
        sem = asyncio.Semaphore(self.config.max_concurrency)

        async def _bounded(smp: EvalSample) -> SampleResult:
            async with sem:
                return await self.aevaluate(smp)

        start = time.perf_counter()
        logger.info("开始批量评测：%d 个样本", len(coerced))
        results = await asyncio.gather(*[_bounded(s) for s in coerced])
        report = build_report(
            list(results),
            run_manifest=self.run_manifest(),
            digits=self.config.score_round_digits,
        )
        logger.info(
            "批量评测完成：%d 个样本，总耗时=%.2fs",
            len(results),
            time.perf_counter() - start,
        )
        return report

    # ------------------------------------------------------------------
    # 同步封装
    # ------------------------------------------------------------------
    def evaluate(self, sample: Union[EvalSample, dict]) -> SampleResult:
        """同步评测单样本。内部用 asyncio 运行，禁止在已运行的事件循环中调用。"""
        return _run_sync(self.aevaluate(sample))

    def evaluate_batch(
        self, samples: List[Union[EvalSample, dict]]
    ) -> EvalReport:
        """同步批量评测。"""
        return _run_sync(self.aevaluate_batch(samples))

    # ------------------------------------------------------------------
    # 运行清单（可复现）
    # ------------------------------------------------------------------
    def run_manifest(self) -> dict:
        try:
            import ragas

            ragas_version = getattr(ragas, "__version__", "unknown")
        except Exception:  # pragma: no cover
            ragas_version = "unknown"
        import platform

        return {
            "ragas_version": ragas_version,
            "python_version": platform.python_version(),
            "evaluator": self.config.manifest(),
        }


def _run_sync(coro):
    """在无运行中事件循环的场景执行协程；否则给出清晰报错。"""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    raise RuntimeError(
        "检测到正在运行的事件循环。请改用 await evaluator.aevaluate(...) / "
        "aevaluate_batch(...) 的异步接口。"
    )
