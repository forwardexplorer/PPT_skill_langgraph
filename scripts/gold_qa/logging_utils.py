"""gold_qa 的标准化日志。

与 scripts/ragas_eval/logging_utils.py 同构，但使用独立命名空间与环境变量，
使数据集生成阶段和评测阶段的日志级别可以分别调整。
"""

from __future__ import annotations

import logging
import os
import sys

_LOGGER_NAME = "gold_qa"
_configured = False


def get_logger() -> logging.Logger:
    """返回配置好的 ``gold_qa`` 日志器（幂等）。"""
    global _configured
    logger = logging.getLogger(_LOGGER_NAME)
    if _configured:
        return logger

    level_name = os.getenv("GOLDQA_LOG_LEVEL", "INFO").upper()
    logger.setLevel(getattr(logging, level_name, logging.INFO))
    logger.propagate = False

    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )

    stream = logging.StreamHandler(sys.stderr)
    stream.setFormatter(fmt)
    logger.addHandler(stream)

    log_file = os.getenv("GOLDQA_LOG_FILE")
    if log_file:
        try:
            fh = logging.FileHandler(log_file, encoding="utf-8")
            fh.setFormatter(fmt)
            logger.addHandler(fh)
        except OSError as exc:
            logger.warning("无法写入日志文件 %s：%s", log_file, exc)

    _configured = True
    return logger


def truncate(text: str, limit: int = 120) -> str:
    """把长文本截断用于日志摘要，避免刷屏。"""
    if text is None:
        return ""
    text = str(text).replace("\n", " ")
    return text if len(text) <= limit else text[:limit] + f"…(+{len(text) - limit})"
