"""外层反思智能体：调用 PPT_skill_langgraph，读取其 RAG 自评结果，产出改进建议。

职责分层：
- 内层（图内 evaluate_rag 节点）：PPT 产出后自动跑 RAGAS 自评，把分数写回 state。
- 外层（本模块）：调用图 → 拿到「PPT + 分数」→ 反思 → 把「PPT、分数、改进建议」呈现给用户。

按既定决策：**只给建议，不自动重跑**流水线（重跑昂贵，需 Milvus + 大量 LLM 调用）。
max_rounds 默认 1（仅建议）；保留循环骨架，>1 为将来显式启用自动调参重跑的扩展点。
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from dotenv import load_dotenv

from scripts.graph import run_ppt_generation
from scripts.reflect import (
    reflect_on_report,
    format_scores_block,
    format_reflection_block,
)

load_dotenv()


class ReflectionAgent:
    """封装「跑图 → 自评 → 反思」的外层编排。"""

    def __init__(self, max_rounds: int = 1):
        # max_rounds=1：仅建议（默认）。>1 预留给未来的自动调参重跑（当前不启用重跑）。
        self.max_rounds = max_rounds

    def run(
        self,
        pdf_path: str,
        output_name: str = "output",
        style: str = "专业蓝",
        language: str = "zh",
        retrieval_k: int = 5,
    ) -> Dict[str, Any]:
        """跑一次 PPT 生成图（含 RAG 自评），返回其结构化结果 dict。"""
        return run_ppt_generation(
            pdf_path=pdf_path,
            output_name=output_name,
            language=language,
            style=style,
            retrieval_k=retrieval_k,
        )

    def reflect(self, result: Dict[str, Any]) -> Dict[str, Any]:
        """基于图结果里的 RAGAS 报告产出改进建议。"""
        return reflect_on_report(result.get("ragas_report"))

    def run_and_reflect(
        self,
        pdf_path: str,
        output_name: str = "output",
        style: str = "专业蓝",
        language: str = "zh",
        retrieval_k: int = 5,
    ) -> Dict[str, Any]:
        """完整流程：跑图 → 反思 → 汇总。返回 {result, reflection, report}。

        当前实现按决策只跑一轮并给建议；不因分数低而自动重跑（避免昂贵重复）。
        """
        result = self.run(
            pdf_path, output_name=output_name, style=style,
            language=language, retrieval_k=retrieval_k,
        )
        if result.get("error"):
            return {"result": result, "reflection": None, "report": None}

        reflection = self.reflect(result)
        return {"result": result, "reflection": reflection, "report": result.get("ragas_report")}

    @staticmethod
    def render(outcome: Dict[str, Any]) -> str:
        """把最终结果渲染成给用户看的文本：PPT 路径 + 分数 + 改进建议。"""
        result = outcome.get("result") or {}
        if result.get("error"):
            return f"错误: {result['error']}"

        blocks = [f"✅ PPT 已生成：{result.get('pptx_path', '(未知)')}"]

        scores = result.get("ragas_scores") or {}
        if scores:
            blocks.append(format_scores_block(scores))
            if result.get("ragas_report_path"):
                blocks.append(f"完整 RAGAS 报告：{result['ragas_report_path']}")
        else:
            blocks.append("（未做 RAG 自评：未找到对应 Gold QA 数据集或评测被跳过）")

        reflection = outcome.get("reflection")
        if reflection:
            blocks.append(format_reflection_block(reflection))

        return "\n\n".join(blocks)


def run_agent(
    pdf_path: str,
    output_name: str = "output",
    style: str = "专业蓝",
    retrieval_k: int = 5,
    max_rounds: int = 1,
) -> Dict[str, Any]:
    """便捷入口：构造 ReflectionAgent，跑完并把渲染文本打印给用户。"""
    agent = ReflectionAgent(max_rounds=max_rounds)
    outcome = agent.run_and_reflect(
        pdf_path, output_name=output_name, style=style, retrieval_k=retrieval_k
    )
    print(ReflectionAgent.render(outcome))
    return outcome


if __name__ == "__main__":
    # 测试入口（对齐 main.py 的用法）。实际可在 Claude / MCP 中调用。
    pdf_path = r"D:\LLM_study\PPT_skill_langgraph\docs\B.pdf"
    run_agent(
        pdf_path=pdf_path,
        output_name="测试_reflection",
        style="""Generate an academic PPT from the paper shown in B.pdf using the PPT-generator skill, where the
  following demands have to be satisfied:
  1. Based on the the understanding of the system model, generate a complete scene schematic using your drawing
  skills/tools, where online icons on open website are encouraged to be leveraged.
  2. The layout should be designed according to the existing examples in the references file. Specifically, the PPT
  layout should be compact, with the text content matching the layout modules. Notably, nothing can overlap each
  other, which needs to carefully checked before outputing this PPT.
  3. The textual content should include title, subtitle and phrases, sentences. The content should be reasonably
  detailed and omitted according to the importance of content and the layout.
  4. The logic of the whole PPt must include the research background, the system model and problem formulation, the
  detailed research method and designed algorithm, the simulation settings and simulation results.""",
    )
