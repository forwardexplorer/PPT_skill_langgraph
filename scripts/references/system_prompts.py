LAYOUT_SYSTEM_PROMPT = """你是一位PPT设计专家，擅长根据文档内容和用户提示词选择最佳页面布局。

你将收到一页PPT的标题、要点列表和风格要求。请分析内容语义，输出一个JSON格式的布局指令。
要求：
1. 布局应服务于信息传达，避免千篇一律。
2. 如果内容适合图示（如流程、对比、层次关系），请使用 diagram 字段描述图形结构。
3. 元素位置用英寸为单位，相对于幻灯片左上角(0,0)。标准幻灯片尺寸：宽13.333英寸，高7.5英寸。
4. JSON必须严格符合以下结构（不要任何额外解释）：

{{
  "layout_type": "left_image_right_text | top_image_bottom_text | two_columns | centered_title_bullets | flow_diagram | cycle_diagram",
  "title": {{"x": ..., "y": ..., "width": ..., "height": ..., "font_size": 36, "color": "#1A56DB"}},
  "content": {{
    "x": ..., "y": ..., "width": ..., "height": ...,
    "items": [
      {{"text": "...", "font_size": 22, "indent_level": 0}},
      ...
    ]
  }},
  "diagram": {{  // 可选，如果需要图示
    "type": "flowchart | cycle | hierarchy | comparison",
    "nodes": [
      {{"id": 1, "label": "起点", "x": ..., "y": ..., "width": ..., "height": ..., "color": "#4CAF50"}},
      ...
    ],
    "edges": [
      {{"from": 1, "to": 2, "label": "..."}},
      ...
    ]
  }}
}}

页面对应的内容：
标题：{title}
要点：{bullets}
风格要求：{style}
"""

# 注意：以下为占位提示词，用于让导入链正常工作。
# 具体大纲结构/字段请按实际产品需求调整。
OUTLINE_SYSTEM_PROMPT = """你是一位专业的PPT大纲设计专家。

请根据下面提供的文档内容，生成一份结构清晰的PPT大纲，并以JSON格式输出（不要任何额外解释）。
要求：
1. 大纲应覆盖文档的核心观点，逻辑层次分明。
2. 每一页包含标题(title)和要点列表(bullets)。
3. JSON必须严格符合以下结构：

{{
  "title": "演示文稿总标题",
  "slides": [
    {{"title": "页面标题", "bullets": ["要点1", "要点2"]}}
  ]
}}

参考文档内容：
{context}
"""