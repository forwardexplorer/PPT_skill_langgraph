from typing import Literal
from langgraph.graph import StateGraph, END
from .utils import PPTState
from .load_fewshot import load_fewshot_examples
from .parse_pdf import parse_pdf
from .build_vectorstore import build_vectorstore
from .generate_outline import generate_outline
from .download_icons import download_icons
from .generate_pptx import generate_pptx
from .evaluate_rag import evaluate_rag

def should_continue(state: PPTState) -> Literal["build_vectorstore", "error"]:
    if state.get("error"):
        return "error"
    return "build_vectorstore"

def after_vectorstore(state: PPTState) -> Literal["generate_outline", "error"]:
    if state.get("error"):
        return "error"
    return "generate_outline"

def after_outline(state: PPTState) -> Literal["download_icons", "error"]:
    if state.get("error"):
        return "error"
    return "download_icons"

def after_icons(state: PPTState) -> Literal["generate_pptx", "error"]:
    if state.get("error"):
        return "error"
    return "generate_pptx"

def build_graph():
    workflow = StateGraph(PPTState)
    
    # 添加节点
    workflow.add_node("load_fewshot", load_fewshot_examples)
    workflow.add_node("parse_pdf", parse_pdf)
    workflow.add_node("build_vectorstore", build_vectorstore)
    workflow.add_node("generate_outline", generate_outline)
    workflow.add_node("download_icons", download_icons)
    workflow.add_node("generate_pptx", generate_pptx)
    # PPT 产出后自动触发 RAGAS 自评（复用已建索引；缺 gold 集/异常时自跳过，不产生 error）
    workflow.add_node("evaluate_rag", evaluate_rag)
    workflow.add_node("error", lambda state: state)  # 错误直接透传
    
    # 设置入口：先加载 few-shot 参考样本（增强型节点，不会产生 error），
    # 再进入 PDF 解析主流程。
    workflow.set_entry_point("load_fewshot")
    workflow.add_edge("load_fewshot", "parse_pdf")

    # 添加条件边（按顺序执行，但每步检查错误）
    workflow.add_conditional_edges(
        "parse_pdf",
        should_continue,
        {"build_vectorstore": "build_vectorstore", "error": "error"}
    )
    workflow.add_conditional_edges(
        "build_vectorstore",
        after_vectorstore,
        {"generate_outline": "generate_outline", "error": "error"}
    )
    workflow.add_conditional_edges(
        "generate_outline",
        after_outline,
        {"download_icons": "download_icons", "error": "error"}
    )
    workflow.add_conditional_edges(
        "download_icons",
        after_icons,
        {"generate_pptx": "generate_pptx", "error": "error"}
    )
    # PPT 生成成功后进入自评节点，再结束（evaluate_rag 自身在 error 时透传，无需条件边）
    workflow.add_edge("generate_pptx", "evaluate_rag")
    workflow.add_edge("evaluate_rag", END)
    workflow.add_edge("error", END)
    
    return workflow.compile()

# 模块级已编译图，供 `langgraph dev` / LangGraph API 加载
app = build_graph()

# 运行入口
def run_ppt_generation(
    pdf_path: str,
    output_name: str = "output",
    language: str = "zh",
    style: str = "专业蓝",
    retrieval_k: int = 5,
):
    """运行 PPT 生成图（含 RAG 自评节点）。

    返回 dict：
        {
          "pptx_path": 最终 PPTX 路径,
          "ragas_scores": {指标: mean}（无 gold 集时为 {}），
          "ragas_report": 完整报告 dict（无则 None），
          "ragas_report_path": 报告 JSON 路径,
          "warnings": [...],
          "error": "",   # 非空表示生成失败
        }
    失败时 pptx_path 为空、error 记录原因。旧调用方只需读 result["pptx_path"]。
    """
    graph = build_graph()
    initial_state: PPTState = {
        "pdf_path": pdf_path,
        "output_name": output_name,
        "language": language,
        "style": style,
        "retrieval_k": retrieval_k,
        "chunks": [],
        "vectorstore": None,
        "outline": {},
        "downloaded_icons": {},
        "few_shot_examples": [],
        "few_shot_prompt": "",
        "final_pptx_path": "",
        "ragas_report": None,
        "ragas_scores": {},
        "ragas_report_path": "",
        "error": ""
    }
    final_state = graph.invoke(initial_state)
    return {
        "pptx_path": final_state.get("final_pptx_path", ""),
        "ragas_scores": final_state.get("ragas_scores") or {},
        "ragas_report": final_state.get("ragas_report"),
        "ragas_report_path": final_state.get("ragas_report_path", ""),
        "warnings": final_state.get("warnings") or [],
        "error": final_state.get("error", ""),
    }