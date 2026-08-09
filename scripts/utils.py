import os
from dotenv import load_dotenv

load_dotenv()

DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY")
QWEN_MODEL = "qwen-plus"  # 或 qwen-max
ICONIFY_API = "https://api.iconify.design"
OUTPUT_DIR = "../outputs"
os.makedirs(OUTPUT_DIR, exist_ok=True)

# few-shot 参考样本目录（项目根下的 references/，内含成对的 *.pptx 与同名 *.md 分析报告）。
# 用绝对路径由本文件位置推导，避免受运行时工作目录影响（不同于相对的 OUTPUT_DIR）。
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REFERENCES_DIR = os.path.join(_PROJECT_ROOT, "references")

# LangGraph 共享状态定义
from typing import TypedDict, List, Optional, Any

class PPTState(TypedDict):
    pdf_path: str
    output_name: str
    language: str
    style: str
    chunks: List[str]               # PDF文本块
    vectorstore: Any                # FAISS 向量库对象
    outline: dict                   # 大纲JSON
    downloaded_icons: dict          # {keyword: file_path}
    few_shot_examples: List[dict]   # 参考PPT的结构化分析样本（供下游节点风格对齐）
    few_shot_prompt: str            # 由样本压缩而成、可直接注入LLM的few-shot提示文本
    final_pptx_path: str
    error: str