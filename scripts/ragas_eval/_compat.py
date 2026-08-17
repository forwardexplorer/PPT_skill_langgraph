"""环境适配层：修复 ragas 0.4.3 与本项目 langchain-community 0.4.2 的导入冲突。

背景
----
ragas 0.4.3 的 ``ragas/llms/base.py`` 在**模块加载期**硬编码了：

    from langchain_community.chat_models.vertexai import ChatVertexAI

而本项目锁定的 langchain-community 0.4.2 已经把 Vertex 集成拆分到独立的
``langchain-google-vertexai`` 包，不再提供 ``chat_models.vertexai`` 子模块，
于是 ``import ragas`` 会直接抛出 ``ModuleNotFoundError``。

参考项目（D:\\LLM_study\\RAG\\PDF_assistant）能跑通，仅仅是因为有人往
site-packages 里手工放了一个 shim 文件——这种做法不可复现（reinstall 即失效），
还会顺带拖入体积庞大、我们完全用不到的 google-cloud 依赖。

方案
----
我们全程使用 DashScope 的 OpenAI 兼容端点（``provider="openai"``），从不触碰
Vertex provider，``ChatVertexAI`` 只在 import 期被引用、永不实例化。因此在
``import ragas`` **之前**向 ``sys.modules`` 注入一个占位模块即可满足导入，且不引入
任何真实依赖。

调用约定
--------
``ragas_eval`` 包的 ``__init__`` 会在导入 ragas 前先执行 :func:`ensure_ragas_importable`。
任何直接 ``import ragas`` 的下游代码，请先 ``from scripts.ragas_eval import _compat``
并调用本函数，或直接 ``import scripts.ragas_eval``。
"""

from __future__ import annotations

import importlib
import sys
import types

_VERTEXAI_PATH = "langchain_community.chat_models.vertexai"

# 保证幂等：多次调用只打一次补丁。
_patched = False


def ensure_ragas_importable() -> None:
    """在导入 ragas 前调用，修复 vertexai 子模块缺失导致的 ImportError。

    幂等、无副作用（除注入一个占位 sys.modules 条目外）。若目标子模块本就
    可导入（例如环境里装了 langchain-google-vertexai 的 shim），则不做任何事。
    """
    global _patched
    if _patched:
        return

    # 已经能导入就不用管（尊重环境里真实存在的实现）。
    if _VERTEXAI_PATH in sys.modules:
        _patched = True
        return
    try:
        importlib.import_module(_VERTEXAI_PATH)
        _patched = True
        return
    except Exception:  # noqa: BLE001 - 任何导入失败都走占位补丁
        pass

    stub = types.ModuleType(_VERTEXAI_PATH)

    class ChatVertexAI:  # noqa: D401 - 占位类，仅供 ragas 在 import 期引用
        """占位 ChatVertexAI。本项目不使用 Vertex provider，永不实例化。"""

        def __init__(self, *args, **kwargs):  # pragma: no cover - 防御性
            raise RuntimeError(
                "ChatVertexAI 是 ragas_eval 的占位实现，本项目通过 DashScope "
                "OpenAI 兼容端点评测，不支持 Vertex provider。"
            )

    stub.ChatVertexAI = ChatVertexAI
    sys.modules[_VERTEXAI_PATH] = stub
    _patched = True
