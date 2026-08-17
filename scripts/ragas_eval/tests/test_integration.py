"""集成测试：对真实 DashScope 端点跑一次单样本评测。

默认跳过——仅当环境变量 ``RAGAS_RUN_INTEGRATION=1`` 且存在 DASHSCOPE_API_KEY
时执行，避免 CI/离线环境因缺 key 或产生费用而失败。

运行方式（PowerShell / bash）：
    RAGAS_RUN_INTEGRATION=1 ./.venv/Scripts/python.exe -m pytest \
        scripts/ragas_eval/tests/test_integration.py -v
"""

from __future__ import annotations

import os

import pytest

_RUN = os.getenv("RAGAS_RUN_INTEGRATION") == "1"
_HAS_KEY = bool(os.getenv("DASHSCOPE_API_KEY") or os.getenv("RAGAS_API_KEY"))

pytestmark = pytest.mark.skipif(
    not (_RUN and _HAS_KEY),
    reason="需 RAGAS_RUN_INTEGRATION=1 且配置 DASHSCOPE_API_KEY 才运行真实评测",
)


@pytest.mark.asyncio
async def test_real_single_sample():
    from scripts.ragas_eval import RagasEvaluator, EvalSample

    evaluator = RagasEvaluator()
    sample = EvalSample(
        user_input="退款政策是什么？",
        response="购买后30天内可申请无理由全额退款，只需提供订单号。",
        reference="用户可在购买后30天内申请全额退款，无需说明原因，提供订单号即可。",
        retrieved_contexts=[
            "退款政策：所有用户可在购买后 30 天内申请全额退款，无需说明原因，提供订单号即可。",
            "配送政策：全国包邮，3-5天送达。",  # 噪音，考验精确率
        ],
        sample_id="integration_L1_0001",
        level="L1",
    )
    result = await evaluator.aevaluate(sample)

    # 每项要么是 [0,1] 的有效分数，要么是 None（失败/跳过），绝不出现异常值。
    for name in ("faithfulness", "answer_relevancy", "context_precision", "context_recall"):
        val = getattr(result, name)
        assert val is None or (0.0 <= val <= 1.0), f"{name}={val} 越界"

    # 有 reference，四项都应产出（除非 LLM 调用失败）。
    print("\n集成评测结果：", result.summary_text())
    assert result.metrics["faithfulness"].status in {"ok", "failed"}
