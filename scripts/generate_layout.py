import json
from openai import OpenAI
from .utils import PPTState, DASHSCOPE_API_KEY, QWEN_MODEL
from .references.system_prompts import LAYOUT_SYSTEM_PROMPT

# 初始化千问客户端
client = OpenAI(
    api_key=DASHSCOPE_API_KEY,
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
)

def generate_layout(state: PPTState) -> PPTState:
    """根据大纲为每一页生成详细的排版与内容布局。"""
    if state.get("error"):
        return state

    outline = state.get("outline")
    if not outline:
        state["error"] = "缺少大纲，无法生成布局"
        return state

    # 将大纲内容序列化为文本，供模型参考
    outline_text = json.dumps(outline, ensure_ascii=False, indent=2)

    user_prompt = f"请根据以下大纲，为每一页设计详细排版：\n{outline_text}"
    messages = [
        {"role": "system", "content": LAYOUT_SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt}
    ]

    try:
        response = client.chat.completions.create(
            model=QWEN_MODEL,
            messages=messages,
            temperature=0.7,
            response_format={"type": "json_object"}
        )
        layout_str = response.choices[0].message.content
        layout = json.loads(layout_str)

        # 将布局信息合并到原有大纲中（例如在每页增加 layout 字段）
        # 假设 layout 返回格式为 {"pages": [{"page_index": 0, "elements": [...]}, ...]}
        # 此处根据实际返回结构进行合并，保证 state["outline"] 仍包含完整信息
        if "pages" in layout:
            # 若大纲本身是列表，则按索引合并
            if isinstance(outline, list):
                for page_layout in layout["pages"]:
                    idx = page_layout.get("page_index")
                    if idx is not None and 0 <= idx < len(outline):
                        outline[idx]["layout"] = page_layout.get("elements", [])
            # 若大纲是字典且包含 pages 字段，则直接替换或合并
            elif isinstance(outline, dict) and "pages" in outline:
                for page_layout in layout["pages"]:
                    idx = page_layout.get("page_index")
                    if idx is not None and 0 <= idx < len(outline["pages"]):
                        outline["pages"][idx]["layout"] = page_layout.get("elements", [])
            else:
                # 兜底：将整个布局存入独立字段，同时保留原大纲
                state["layout"] = layout
        else:
            # 如果返回的不是分页结构，直接作为整体布局存入
            state["layout"] = layout

        # 更新大纲（已包含布局信息）
        state["outline"] = outline

    except Exception as e:
        state["error"] = f"布局生成失败: {str(e)}"

    return state