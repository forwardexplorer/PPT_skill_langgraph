import json
import os
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_CONNECTOR_TYPE, MSO_SHAPE
from pptx.oxml.ns import qn
from openai import OpenAI
from .utils import PPTState, OUTPUT_DIR, DASHSCOPE_API_KEY, QWEN_MODEL
from .references.system_prompts import LAYOUT_SYSTEM_PROMPT
from .ppt_build.icons import render_icon

# 千问客户端（延迟初始化：仅在实际调用时才需要 API Key，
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

def hex_to_rgb(hex_color: str) -> RGBColor:
    """将 #1A56DB 格式转为 RGBColor"""
    hex_color = hex_color.lstrip('#')
    return RGBColor(int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16))

def get_layout_instruction(title: str, bullets: list, style: str, few_shot_prompt: str = "") -> dict:
    """调用千问模型，动态推理单页布局指令"""
    prompt = LAYOUT_SYSTEM_PROMPT.format(
        title=title,
        bullets="\n".join([f"- {b}" for b in bullets]),
        style=style
    )
    # 若上游 load_fewshot 节点提供了参考样本，则注入其版式指导，
    # 让每页布局也对齐高质量范例的排版密度与结构。
    if few_shot_prompt:
        prompt = f"{few_shot_prompt}\n\n{prompt}"
    try:
        resp = get_client().chat.completions.create(
            model=QWEN_MODEL,
            messages=[
                {"role": "system", "content": "你是一个JSON输出器，只返回合法的JSON，不包含其他文字。"},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3,
            response_format={"type": "json_object"}
        )
        layout = json.loads(resp.choices[0].message.content)
        return layout
    except Exception as e:
        print(f"布局推理失败，使用默认布局: {e}")
        # 回退到简单居中布局
        return {
            "layout_type": "centered_title_bullets",
            "title": {"x": 1.5, "y": 0.5, "width": 10.3, "height": 1.0, "font_size": 36, "color": "#1A56DB"},
            "content": {
                "x": 1.5, "y": 2.0, "width": 10.3, "height": 5.0,
                "items": [{"text": b, "font_size": 24, "indent_level": 0} for b in bullets]
            }
        }

def add_icon_to_slide(slide, icon_keyword: str, downloaded_icons: dict):
    """在幻灯片右上角添加图标"""
    if not icon_keyword or icon_keyword not in downloaded_icons:
        return

    svg_path = downloaded_icons[icon_keyword]
    # 从 SVG 路径获取关键词（去掉路径和扩展名）
    keyword = os.path.splitext(os.path.basename(svg_path))[0]

    try:
        # 使用 ppt_build/icons.py 的 render_icon 把 SVG 栅格化成 PNG
        # 注意：这里使用 mdi: 前缀，因为 download_icons 使用的是 Material Design Icons
        icon_name = f"mdi:{keyword}"
        png_path = render_icon(icon_name, color="1A56DB", px=256, key=keyword)

        # 将图标放置在右上角
        left = Inches(11.5)  # 距离右边缘约 1.8 英寸
        top = Inches(0.5)
        width = Inches(1.2)
        height = Inches(1.2)

        slide.shapes.add_picture(png_path, left, top, width, height)
    except Exception as e:
        print(f"添加图标 {icon_keyword} 失败: {e}")

def draw_diagram(slide, diagram_data: dict):
    """在幻灯片上根据图描述绘制关系图"""
    nodes = diagram_data.get("nodes", [])
    edges = diagram_data.get("edges", [])
    
    # 存储形状对象以便绘制连线
    shape_map = {}
    
    for node in nodes:
        left = Inches(node.get("x", 1))
        top = Inches(node.get("y", 1))
        width = Inches(node.get("width", 1.5))
        height = Inches(node.get("height", 0.6))
        color = hex_to_rgb(node.get("color", "#4A90E2"))
        label = node.get("label", "")
        
        # 绘制圆角矩形
        shape = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE, left, top, width, height
        )
        shape.fill.solid()
        shape.fill.fore_color.rgb = color
        shape.line.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        shape.line.width = Pt(1)
        
        # 文本框居中
        tf = shape.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = label
        p.font.size = Pt(11)
        p.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        p.alignment = PP_ALIGN.CENTER
        tf.paragraphs[0].space_before = Pt(0)
        tf.paragraphs[0].space_after = Pt(0)
        shape_map[node["id"]] = shape
    
    # 绘制连线（使用Connector）
    for edge in edges:
        from_id = edge["from"]
        to_id = edge["to"]
        from_shape = shape_map.get(from_id)
        to_shape = shape_map.get(to_id)
        if not from_shape or not to_shape:
            continue
        
        connector = slide.shapes.add_connector(
            MSO_CONNECTOR_TYPE.STRAIGHT, 1, 1, 1, 1  # 初始位置稍后修正
        )
        connector.begin_x = from_shape.left + from_shape.width // 2
        connector.begin_y = from_shape.top + from_shape.height
        connector.end_x = to_shape.left + to_shape.width // 2
        connector.end_y = to_shape.top
        
        # 设置箭头样式
        connector.line.color.rgb = RGBColor(0x99, 0x99, 0x99)
        connector.line.width = Pt(1.5)
        # 给连线添加文本（可选）
        label = edge.get("label")
        if label:
            # 在连线中间添加文本框（简化处理）
            mid_x = (connector.begin_x + connector.end_x) / 2
            mid_y = (connector.begin_y + connector.end_y) / 2
            txBox = slide.shapes.add_textbox(mid_x - Inches(0.5), mid_y - Inches(0.2), Inches(1), Inches(0.3))
            tf = txBox.text_frame
            p = tf.paragraphs[0]
            p.text = label
            p.font.size = Pt(9)
            p.font.color.rgb = RGBColor(0x66, 0x66, 0x66)
            p.alignment = PP_ALIGN.CENTER

def generate_pptx(state: PPTState) -> PPTState:
    """优化后的PPT生成节点，每页使用动态布局推理"""
    if state.get("error"):
        return state

    outline = state["outline"]
    output_name = state.get("output_name", "output")
    style = state.get("style", "专业蓝")
    few_shot_prompt = state.get("few_shot_prompt", "")
    downloaded_icons = state.get("downloaded_icons", {})
    filepath = os.path.join(OUTPUT_DIR, f"{output_name}.pptx")

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    for slide_data in outline["slides"]:
        slide_type = slide_data.get("type", "content")
        layout = prs.slide_layouts[6]  # 空白页
        slide = prs.slides.add_slide(layout)

        # 设置背景
        bg = slide.background
        fill = bg.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor(0xF5, 0xF7, 0xFA)  # 浅灰蓝

        if slide_type == "cover":
            # 封面页我们仍用固定高级模板（可同样做动态推理，这里简略）
            title = slide_data.get("title", "")
            subtitle = slide_data.get("subtitle", "")
            _add_cover_slide(slide, title, subtitle)
            continue

        if slide_type == "toc":
            items = slide_data.get("items", [])
            _add_toc_slide(slide, items)
            continue

        # 内容页：获取标题和要点
        title = slide_data.get("title", "")
        bullets = slide_data.get("bullets", [])
        if not title and not bullets:
            continue

        # === ReAct 核心：动态推理本页布局 ===
        layout_instruction = get_layout_instruction(title, bullets, style, few_shot_prompt)

        # 绘制标题
        t = layout_instruction.get("title", {})
        _draw_title(slide, title, t)

        # 绘制内容文本
        c = layout_instruction.get("content", {})
        if c:
            _draw_content(slide, c)

        # 如果需要关系图，绘制图
        diagram = layout_instruction.get("diagram")
        if diagram:
            draw_diagram(slide, diagram)

        # === 新增：添加图标到页面右上角 ===
        icon_keyword = slide_data.get("icon_keyword")
        if icon_keyword:
            add_icon_to_slide(slide, icon_keyword, downloaded_icons)
    
    prs.save(filepath)
    state["final_pptx_path"] = filepath
    return state

def _add_cover_slide(slide, title, subtitle):
    """固定封面模板（可保留）"""
    # 深色背景
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = RGBColor(0x1A, 0x56, 0xDB)
    # 标题
    left, top, width, height = Inches(2), Inches(2.5), Inches(9), Inches(1.5)
    txBox = slide.shapes.add_textbox(left, top, width, height)
    tf = txBox.text_frame
    p = tf.paragraphs[0]
    p.text = title
    p.font.size = Pt(48)
    p.font.bold = True
    p.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    p.alignment = PP_ALIGN.CENTER
    if subtitle:
        top2 = Inches(4.2)
        txBox2 = slide.shapes.add_textbox(left, top2, width, Inches(1))
        tf2 = txBox2.text_frame
        p2 = tf2.paragraphs[0]
        p2.text = subtitle
        p2.font.size = Pt(28)
        p2.font.color.rgb = RGBColor(0xCC, 0xCC, 0xCC)
        p2.alignment = PP_ALIGN.CENTER

def _add_toc_slide(slide, items):
    """目录页模板"""
    left, top = Inches(2), Inches(1.5)
    width, height = Inches(9), Inches(5)
    txBox = slide.shapes.add_textbox(left, top, width, height)
    tf = txBox.text_frame
    tf.word_wrap = True
    for i, item in enumerate(items):
        if i == 0:
            p = tf.paragraphs[0]
        else:
            p = tf.add_paragraph()
        p.text = f"{i+1}.  {item}"
        p.font.size = Pt(28)
        p.font.color.rgb = RGBColor(0x33, 0x33, 0x33)
        p.space_after = Pt(18)

def _draw_title(slide, text, style_dict):
    x = Inches(style_dict.get("x", 1.5))
    y = Inches(style_dict.get("y", 0.5))
    w = Inches(style_dict.get("width", 10))
    h = Inches(style_dict.get("height", 0.8))
    font_size = Pt(style_dict.get("font_size", 36))
    color = hex_to_rgb(style_dict.get("color", "#1A56DB"))
    
    txBox = slide.shapes.add_textbox(x, y, w, h)
    tf = txBox.text_frame
    p = tf.paragraphs[0]
    p.text = text
    p.font.size = font_size
    p.font.bold = True
    p.font.color.rgb = color
    p.alignment = PP_ALIGN.LEFT

def _draw_content(slide, content_dict):
    x = Inches(content_dict.get("x", 1.5))
    y = Inches(content_dict.get("y", 2.0))
    w = Inches(content_dict.get("width", 10))
    h = Inches(content_dict.get("height", 5.0))
    items = content_dict.get("items", [])
    
    txBox = slide.shapes.add_textbox(x, y, w, h)
    tf = txBox.text_frame
    tf.word_wrap = True
    
    for i, item in enumerate(items):
        text = item.get("text", "")
        font_size = Pt(item.get("font_size", 22))
        indent = item.get("indent_level", 0) * 0.3  # 缩进英寸
        
        if i == 0:
            p = tf.paragraphs[0]
        else:
            p = tf.add_paragraph()
        p.text = text
        p.font.size = font_size
        p.font.color.rgb = RGBColor(0x44, 0x44, 0x44)
        p.level = item.get("indent_level", 0)
        p.space_after = Pt(12)
        # 设置左边距缩进
        pPr = p._pPr
        if pPr is None:
            pPr = p._p.get_or_add_pPr()
        pPr.set("marL", str(int(indent * 914400)))  # EMU