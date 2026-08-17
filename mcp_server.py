# mcp_server.py
from fastmcp import FastMCP
from scripts.graph import run_ppt_generation
from scripts.reflect import format_scores_block

mcp = FastMCP("PPT Generator")

@mcp.tool()
def generate_ppt_from_pdf(pdf_path: str, output_name: str = "output", style: str = "专业蓝") -> str:
    """根据 PDF 文件生成专业 PPT，返回生成的文件路径及 RAG 自评分数。"""
    result = run_ppt_generation(
        pdf_path=pdf_path,
        output_name=output_name,
        language="zh",
        style=style
    )
    if result.get("error"):
        return f"错误: {result['error']}"

    # 同时把「测试分数」与「产出的 PPT」交给用户（需求：自评 + 产物一并输出）。
    lines = [f"PPT 已生成：{result['pptx_path']}"]
    if result.get("ragas_scores"):
        lines.append(format_scores_block(result["ragas_scores"]))
        if result.get("ragas_report_path"):
            lines.append(f"完整 RAGAS 报告：{result['ragas_report_path']}")
    else:
        lines.append("（未做 RAG 自评：未找到对应的 Gold QA 数据集或评测被跳过）")
    return "\n".join(lines)

if __name__ == "__main__":
    mcp.run(transport="stdio")