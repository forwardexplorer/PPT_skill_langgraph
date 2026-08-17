"""ragas_eval 的标准化日志（需求 #5）。

记录每次评测请求的：输入参数摘要、逐指标计算过程、输出结果、耗时。默认输出到
stderr；可通过环境变量 ``RAGAS_LOG_LEVEL``（默认 INFO）与 ``RAGAS_LOG_FILE``
（可选，追加写入文件）调整。日志器命名空间为 ``ragas_eval``，不干扰宿主项目的
根日志配置。
"""

from __future__ import annotations

import logging
import os
import sys

_LOGGER_NAME = "ragas_eval"
_configured = False


def get_logger() -> logging.Logger:
    """返回配置好的 ``ragas_eval`` 日志器（幂等）。"""
    global _configured
    logger = logging.getLogger(_LOGGER_NAME)
    if _configured:
        return logger

    level_name = os.getenv("RAGAS_LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logger.setLevel(level)
    # 不向上冒泡到 root，避免宿主项目重复打印。
    logger.propagate = False

    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )

    stream = logging.StreamHandler(sys.stderr)
    stream.setFormatter(fmt)
    logger.addHandler(stream)

    log_file = os.getenv("RAGAS_LOG_FILE")
    if log_file:
        try:
            fh = logging.FileHandler(log_file, encoding="utf-8")
            fh.setFormatter(fmt)
            logger.addHandler(fh)
        except OSError as exc:  # 文件不可写不应中断评测
            logger.warning("无法写入日志文件 %s：%s", log_file, exc)

    _configured = True
    return logger


def truncate(text: str, limit: int = 120) -> str:
    """把长文本截断用于日志摘要，避免刷屏。"""
    if text is None:
        return ""
    text = str(text).replace("\n", " ")
    return text if len(text) <= limit else text[:limit] + f"…(+{len(text) - limit})"
