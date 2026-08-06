import json
import numpy as np
from openai import OpenAI
from .utils import PPTState, DASHSCOPE_API_KEY, QWEN_MODEL
from .references.system_prompts import OUTLINE_SYSTEM_PROMPT

# 初始化千问客户端（延迟初始化：仅在实际调用时才需要 API Key，
# 避免因缺少 Key 导致模块导入即失败、进而使 MCP 服务无法启动）
_client = None


def get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(
            api_key=DASHSCOPE_API_KEY,
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        )
    return _client

def generate_outline(state: PPTState) -> PPTState:
    """根据用户风格和文档内容，生成PPT大纲及页码分配。"""
    if state.get("error"):
        return state

    vs = state["vectorstore"]
    index = vs["index"]
    chunks = vs["documents"]
    model = vs["model"]

    # 检索相关文本块
    query = "主要内容 关键观点"
    q_emb = model.encode([query], normalize_embeddings=True).astype('float32')
    D, I = index.search(q_emb, k=5)
    context = "\n".join([chunks[i] for i in I[0] if i < len(chunks)])

    # 构造提示
    user_prompt = f"用户风格要求：{state.get('style', '无')}\n请严格按照格式生成。"
    messages = [
        {"role": "system", "content": OUTLINE_SYSTEM_PROMPT.format(context=context)},
        {"role": "user", "content": user_prompt}
    ]

    try:
        response = get_client().chat.completions.create(
            model=QWEN_MODEL,
            messages=messages,
            temperature=0.7,
            response_format={"type": "json_object"}
        )
        outline_str = response.choices[0].message.content
        outline = json.loads(outline_str)
        state["outline"] = outline
    except Exception as e:
        state["error"] = f"大纲生成失败: {str(e)}"

    return state