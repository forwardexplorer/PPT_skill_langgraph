import os
from dotenv import load_dotenv

load_dotenv()

DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY")
QWEN_MODEL = "qwen3.7-plus"  # 或 qwen-max
ICONIFY_API = "https://api.iconify.design"
OUTPUT_DIR = "../outputs"
os.makedirs(OUTPUT_DIR, exist_ok=True)

# ---- Milvus 向量库连接配置（见 .env.example / docker-compose.milvus.yml）----
# 默认指向本机 docker 起的 Milvus standalone。Windows 不支持 Milvus Lite（文件模式），
# 因此这里必须是一个真实运行的 Milvus 服务地址。
MILVUS_URI = os.getenv("MILVUS_URI", "http://localhost:19530")
MILVUS_TOKEN = os.getenv("MILVUS_TOKEN", "")          # Zilliz Cloud / 开启鉴权时填写
MILVUS_DB_NAME = os.getenv("MILVUS_DB_NAME", "default")
MILVUS_COLLECTION = os.getenv("MILVUS_COLLECTION", "ppt_chunks")

# few-shot 参考样本目录（项目根下的 references/，内含成对的 *.pptx 与同名 *.md 分析报告）。
# 用绝对路径由本文件位置推导，避免受运行时工作目录影响（不同于相对的 OUTPUT_DIR）。
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REFERENCES_DIR = os.path.join(_PROJECT_ROOT, "references")

# LangGraph 共享状态定义
from typing import TypedDict, List, Optional, Any

class PPTState(TypedDict, total=False):
    pdf_path: str
    output_name: str
    language: str
    style: str
    chunks: List[str]               # PDF文本块（父块文本，契约同旧版）
    text_parents: List[dict]        # 父块明细（语义分块产物）：{id, content, metadata}
    text_children: List[dict]       # 子块明细（建索引用）：{id, parent_id, content, metadata}
    chunk_strategy: str             # 实际生效的切分策略（含降级结果）
    vectorstore: Any                # 向量库 + 父块 docstore + BM25 索引

    # parse_pdf (v2.0) 的结构化输出。必须在此声明：LangGraph 只透传 schema 中
    # 存在的键，未声明的键会在节点间被丢弃，导致 build_vectorstore 读不到
    # vector_docs 而始终回退到纯文本 chunks。
    elements: List[dict]            # 统一元素结构（文本/图片/表格/公式/矢量图）
    vector_docs: List[dict]         # {id, type, content, embedding, metadata}
    relations: List[dict]           # 元素关系表（带方向、置信度、证据）
    label_index: dict               # "图2" / "Table 1" / "式(3)" -> 元素 ID
    page_metadata: dict             # page_num -> {width, height, rotation, layout}
    warnings: List[dict]            # 分级告警（解析/切分/索引降级）
    parser_version: str
    parser_config: dict             # 解析与切分配置覆盖项（可选传入）
    outline: dict                   # 大纲JSON
    downloaded_icons: dict          # {keyword: file_path}
    few_shot_examples: List[dict]   # 参考PPT的结构化分析样本（供下游节点风格对齐）
    few_shot_prompt: str            # 由样本压缩而成、可直接注入LLM的few-shot提示文本
    final_pptx_path: str

    # ---- RAG 自评（evaluate_rag 节点产出）----
    # 检索条数（可调旋钮）：generate_outline 与 evaluate_rag 都读取它，
    # 让外层反思智能体能通过它影响检索行为（默认 5，保持既有行为）。
    retrieval_k: int
    ragas_report: dict              # 完整 RAGAS 报告（EvalReport.model_dump()）；无 gold 集时为 None
    ragas_scores: dict              # 紧凑分数摘要：{指标: mean}
    ragas_report_path: str          # 落盘的报告 JSON 路径
    error: str