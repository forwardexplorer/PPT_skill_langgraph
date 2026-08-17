"""pytest 配置与共享夹具。

单元测试全程离线：通过打桩 metric 的 ascore 与后端初始化，避免真实网络/LLM 调用。
"""

from __future__ import annotations

import os
import sys

import pytest

# 保证可以 `import scripts.ragas_eval`（项目根加入 sys.path）。
_PROJECT_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..")
)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)


@pytest.fixture
def base_sample_dict() -> dict:
    return {
        "user_input": "论文提出的系统由哪些模块组成？",
        "response": "由检索模块、推理模块和回答生成模块组成。",
        "retrieved_contexts": [
            "The proposed system consists of a retrieval module, a reasoning module, and a response generation module.",
            "配送政策：全国包邮。",  # 噪音上下文
        ],
        "reference": "该系统由检索模块、推理模块和回答生成模块组成。",
        "sample_id": "paper001_L1_0001",
        "paper_id": "paper001",
        "level": "L1",
        "question_type": "single_source_explicit",
    }
