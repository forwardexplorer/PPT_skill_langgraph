import os
from dotenv import load_dotenv

load_dotenv()

DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY")
QWEN_MODEL = "qwen-plus"  # 或 qwen-max
ICONIFY_API = "https://api.iconify.design"
OUTPUT_DIR = "../outputs"
os.makedirs(OUTPUT_DIR, exist_ok=True)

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
    final_pptx_path: str
    error: str