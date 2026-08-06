# mcp_server.py
from fastmcp import FastMCP
from scripts.graph import run_ppt_generation

mcp = FastMCP("PPT Generator")

@mcp.tool()
def generate_ppt_from_pdf(pdf_path: str, output_name: str = "output", style: str = "专业蓝") -> str:
    """根据 PDF 文件生成专业 PPT，返回生成的文件路径。"""
    result = run_ppt_generation(
        pdf_path=pdf_path,
        output_name=output_name,
        language="zh",
        style=style
    )
    return result

if __name__ == "__main__":
    mcp.run(transport="stdio")