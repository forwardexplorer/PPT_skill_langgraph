from scripts.graph import run_ppt_generation
from dotenv import load_dotenv
load_dotenv()  # LangSmith 配置会自动加载

if __name__ == "__main__":
    '''测试案例，实际可以在claude中调用'''
    pdf_path = r"D:\LLM_study\PPT_skill_langgraph\docs\B.pdf"
    result = run_ppt_generation(
        pdf_path=pdf_path, 
        output_name="测试2", 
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
  detailed research method and designed algorithm, the simulation settings and simulation results.""")
    print(result)  # 输出 /.../outputs/AI医疗报告.pptx

