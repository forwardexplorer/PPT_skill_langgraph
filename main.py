from scripts.graph import run_ppt_generation

if __name__ == "__main__":
    '''测试案例，实际可以在claude中调用'''
    pdf_path = "D:/LLM_study/PPT_skill_langgraph/docs/A.pdf"
    result = run_ppt_generation(
        pdf_path, 
        output_name="测试1", 
        style="专业学术汇报，蓝色色调，严谨风格，密度适中")
    print(result)  # 输出 /.../outputs/AI医疗报告.pptx

