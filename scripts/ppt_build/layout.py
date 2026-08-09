"""Slide helpers + a strict overlap checker.

Every visible block is registered as a bbox. Before a slide is finalized we
assert that no two *content* blocks intersect (title band / footer excluded).
"""
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn
from . import theme as T


def rgb(hexstr):
    return RGBColor.from_string(hexstr)


class Tracker:
    """Collects bboxes on one slide and detects overlaps."""
    def __init__(self, name):
        self.name = name
        self.boxes = []   # (tag, x, y, w, h)

    def add(self, tag, x, y, w, h):
        self.boxes.append((tag, float(x), float(y), float(w), float(h)))

    def check(self, tol=0.02):
        bad = []
        n = len(self.boxes)
        for i in range(n):
            t1, x1, y1, w1, h1 = self.boxes[i]
            for j in range(i + 1, n):
                t2, x2, y2, w2, h2 = self.boxes[j]
                ox = max(0.0, min(x1 + w1, x2 + w2) - max(x1, x2))
                oy = max(0.0, min(y1 + h1, y2 + h2) - max(y1, y2))
                if ox > tol and oy > tol:
                    bad.append((self.name, t1, t2, round(ox, 2), round(oy, 2)))
        return bad


def _set_fill(shape, hexstr):
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb(hexstr)


def _no_line(shape):
    shape.line.fill.background()


def _line(shape, hexstr, w=1.0):
    shape.line.color.rgb = rgb(hexstr)
    shape.line.width = Pt(w)


def set_bg(slide, hexstr=T.LIGHT_BG):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = rgb(hexstr)


def add_rect(slide, x, y, w, h, fill=None, line=None, line_w=1.0,
             shape=MSO_SHAPE.RECTANGLE, shadow=False):
    sp = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if fill is None:
        sp.fill.background()
    else:
        _set_fill(sp, fill)
    if line is None:
        _no_line(sp)
    else:
        _line(sp, line, line_w)
    sp.shadow.inherit = False
    if shadow:
        _add_soft_shadow(sp)
    return sp


def _add_soft_shadow(sp):
    spPr = sp._element.spPr
    ef = spPr.makeelement(qn('a:effectLst'), {})
    sh = ef.makeelement(qn('a:outerShdw'),
                        {'blurRad': '55000', 'dist': '25000', 'dir': '5400000',
                         'rotWithShape': '0'})
    clr = sh.makeelement(qn('a:srgbClr'), {'val': '9AA7BD'})
    alpha = clr.makeelement(qn('a:alpha'), {'val': '38000'})
    clr.append(alpha); sh.append(clr); ef.append(sh); spPr.append(ef)


def add_text(slide, x, y, w, h, runs, align=PP_ALIGN.LEFT,
             anchor=MSO_ANCHOR.TOP, wrap=True, space_after=4,
             line_spacing=1.0):
    """runs: list of paragraphs; each paragraph is a list of (text, size, color,
    bold) run-tuples, OR a single tuple for a one-run paragraph."""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = wrap
    tf.vertical_anchor = anchor
    tf.margin_left = Emu(0); tf.margin_right = Emu(0)
    tf.margin_top = Emu(0); tf.margin_bottom = Emu(0)
    for i, para in enumerate(runs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(space_after)
        p.space_before = Pt(0)
        p.line_spacing = line_spacing
        if isinstance(para, tuple):
            para = [para]
        for (text, size, color, bold) in para:
            r = p.add_run(); r.text = text
            r.font.size = Pt(size); r.font.bold = bold
            r.font.color.rgb = rgb(color); r.font.name = T.FONT_BODY
    return tb


def add_pic(slide, path, x, y, w, h):
    return slide.shapes.add_picture(path, Inches(x), Inches(y),
                                    Inches(w), Inches(h))

