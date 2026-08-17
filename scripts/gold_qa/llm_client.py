"""统一的异步 LLM 调用层：并发限流 + 指数退避重试 + 稳健 JSON 解析。

所有 prompt 都要求模型只输出 JSON，但真实模型经常包上 ```json 围栏、
加前后解释、或输出结尾被 max_tokens 截断。业务代码不应到处处理这些，
因此在这里集中解决（规范 §31）。
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any, Dict, List, Optional

from .config import GoldQAConfig
from .exceptions import LLMCallError, JSONParseError
from .logging_utils import get_logger, truncate

logger = get_logger()

# ```json ... ``` 围栏
_FENCE = re.compile(r"```(?:json|JSON)?\s*(.*?)\s*```", re.DOTALL)


def extract_json(raw: str) -> Any:
    """从模型输出中提取第一个合法 JSON 对象/数组。

    依次尝试：直接 parse → 去掉 markdown 围栏 → 截取首个平衡的 {...}/[...]。
    """
    if raw is None:
        raise JSONParseError("模型返回为空")
    text = raw.strip()
    if not text:
        raise JSONParseError("模型返回为空字符串")

    # 1) 直接解析
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # 2) markdown 围栏
    m = _FENCE.search(text)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            text = m.group(1).strip()

    # 3) 截取首个平衡的括号块（能救回「解释文字 + JSON」这类输出）
    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        if start == -1:
            continue
        depth = 0
        in_str = False
        escape = False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == opener:
                depth += 1
            elif ch == closer:
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start : i + 1])
                    except json.JSONDecodeError:
                        break

    raise JSONParseError(f"无法从模型输出中解析出 JSON：{truncate(text, 300)}")


class LLMClient:
    """异步 LLM 客户端。每次调用显式指定 model，便于分层用不同模型。"""

    def __init__(self, config: GoldQAConfig):
        self.config = config
        self._sem = asyncio.Semaphore(config.max_concurrency)
        try:
            from openai import AsyncOpenAI
        except ImportError as exc:  # pragma: no cover
            raise LLMCallError("缺少 openai 依赖，无法调用模型。") from exc
        self._client = AsyncOpenAI(
            api_key=config.api_key,
            base_url=config.base_url,
            timeout=config.request_timeout_seconds,
        )

    async def complete_json(
        self,
        *,
        model: str,
        system: str,
        user: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        label: str = "",
    ) -> Any:
        """调用模型并把输出解析为 JSON。失败按配置重试，最终抛 LLMCallError。

        JSON 解析失败也计入重试——模型偶发的格式漂移换一次采样通常就好了。
        """
        temp = self.config.generation_temperature if temperature is None else temperature
        tokens = max_tokens or self.config.max_tokens
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]

        last_exc: Optional[Exception] = None
        for attempt in range(1, self.config.max_retries + 1):
            try:
                async with self._sem:
                    resp = await self._client.chat.completions.create(
                        model=model,
                        messages=messages,
                        temperature=temp,
                        max_tokens=tokens,
                    )
                content = resp.choices[0].message.content
                finish = resp.choices[0].finish_reason
                if finish == "length":
                    # 截断的 JSON 几乎必然解析失败，直接当作可重试错误并提示。
                    raise JSONParseError(
                        f"输出被 max_tokens({tokens}) 截断，JSON 不完整"
                    )
                data = extract_json(content)
                logger.debug(
                    "LLM %s [%s] 第 %d 次尝试成功", model, label or "-", attempt
                )
                return data
            except Exception as exc:  # noqa: BLE001 - 统一重试
                last_exc = exc
                logger.warning(
                    "LLM %s [%s] 第 %d/%d 次尝试失败：%s",
                    model,
                    label or "-",
                    attempt,
                    self.config.max_retries,
                    truncate(repr(exc), 200),
                )
                if attempt < self.config.max_retries:
                    delay = self.config.retry_base_delay_seconds * (2 ** (attempt - 1))
                    await asyncio.sleep(delay)

        raise LLMCallError(
            f"模型 {model} [{label}] 重试 {self.config.max_retries} 次后仍失败：{last_exc!r}"
        ) from last_exc

    async def complete_text(
        self,
        *,
        model: str,
        system: str,
        user: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        label: str = "",
    ) -> str:
        """纯文本调用（消融测试用：只需要看模型能不能答出来，不要求 JSON）。"""
        temp = self.config.generation_temperature if temperature is None else temperature
        tokens = max_tokens or self.config.max_tokens
        last_exc: Optional[Exception] = None
        for attempt in range(1, self.config.max_retries + 1):
            try:
                async with self._sem:
                    resp = await self._client.chat.completions.create(
                        model=model,
                        messages=[
                            {"role": "system", "content": system},
                            {"role": "user", "content": user},
                        ],
                        temperature=temp,
                        max_tokens=tokens,
                    )
                return resp.choices[0].message.content or ""
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                logger.warning(
                    "LLM %s [%s] 文本调用第 %d/%d 次失败：%s",
                    model, label or "-", attempt, self.config.max_retries,
                    truncate(repr(exc), 200),
                )
                if attempt < self.config.max_retries:
                    await asyncio.sleep(
                        self.config.retry_base_delay_seconds * (2 ** (attempt - 1))
                    )
        raise LLMCallError(
            f"模型 {model} [{label}] 文本调用重试后仍失败：{last_exc!r}"
        ) from last_exc
