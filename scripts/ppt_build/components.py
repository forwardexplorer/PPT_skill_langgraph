"""Higher-level slide components built on layout primitives."""
from pptx.util import Inches, Pt
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from . import theme as T
from .layout import add_rect, add_text, rgb, Tracker


def title_band(slide, tr, section, title):
    """Top title band: thin navy accent bar + section chip + page title.
    Registered under a non-content tag so it is excluded from overlap rules."""
    # left accent bar
    add_rect(slide, 0.0, 0.0, T.SW, 0.14, fill=T.PRIMARY)
    # section chip
    chip_w = 0.16 + 0.115 * len(section)
    add_rect(slide, T.MARGIN, 0.42, chip_w, 0.42, fill=T.BAND_BG,
             shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(slide, T.MARGIN, 0.42, chip_w, 0.42,
             [(section, 13, T.PRIMARY, True)],
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    # title
    add_text(slide, T.MARGIN + chip_w + 0.22, 0.40, T.SW - T.MARGIN * 2 - chip_w - 0.22, 0.48,
             [(title, 21, T.NAVY, True)], anchor=MSO_ANCHOR.MIDDLE)
    # underline rule
    add_rect(slide, T.MARGIN, 1.02, T.SW - T.MARGIN * 2, 0.022, fill=T.CARD_LN)


def footer(slide, page_no, total, tag="GE-VPR: 3D Geometric-Enhanced VPR · IEEE T-ITS 2025"):
    add_text(slide, T.MARGIN, T.FOOTER_Y, 8.5, 0.3,
             [(tag, 9, T.GREY_SUB, False)], anchor=MSO_ANCHOR.MIDDLE)
    add_text(slide, T.SW - T.MARGIN - 2.0, T.FOOTER_Y, 2.0, 0.3,
             [(f"{page_no} / {total}", 9, T.GREY_SUB, False)],
             align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE)


def card(slide, tr, tag, x, y, w, h, fill=T.CARD_BG, line=T.CARD_LN,
         accent=None, shadow=True):
    """A rounded content card. Optionally a colored accent strip on top."""
    add_rect(slide, x, y, w, h, fill=fill, line=line, line_w=1.0,
             shape=MSO_SHAPE.ROUNDED_RECTANGLE, shadow=shadow)
    if accent:
        add_rect(slide, x + 0.12, y + 0.02, w - 0.24, 0.08, fill=accent,
                 shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    tr.add(tag, x, y, w, h)


def card_header(slide, x, y, w, color, text, size=13.5):
    """Small caps-style header inside a card."""
    add_rect(slide, x, y + 0.06, 0.09, 0.26, fill=color)
    add_text(slide, x + 0.22, y, w - 0.22, 0.4,
             [(text, size, T.NAVY, True)], anchor=MSO_ANCHOR.MIDDLE)


def bullets(slide, x, y, w, h, items, size=12.5, gap=5, lead_color=T.PRIMARY,
            line_spacing=1.02):
    """items: list of (head, body) or plain str. head shown bold/colored."""
    paras = []
    for it in items:
        if isinstance(it, tuple):
            head, body = it
            row = [("▸ ", size, lead_color, True), (head, size, T.NAVY, True)]
            if body:
                row.append((body, size, T.GREY_TX, False))
            paras.append(row)
        else:
            paras.append([("▸ ", size, lead_color, True), (it, size, T.GREY_TX, False)])
    return add_text(slide, x, y, w, h, paras, space_after=gap,
                    line_spacing=line_spacing)


def metric_chip(slide, x, y, w, h, value, label, color=T.PRIMARY):
    add_rect(slide, x, y, w, h, fill="FFFFFF", line=color, line_w=1.4,
             shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(slide, x, y + 0.10, w, h * 0.55,
             [(value, 20, color, True)], align=PP_ALIGN.CENTER,
             anchor=MSO_ANCHOR.MIDDLE)
    add_text(slide, x, y + h * 0.58, w, h * 0.4,
             [(label, 9.5, T.GREY_SUB, False)], align=PP_ALIGN.CENTER,
             anchor=MSO_ANCHOR.MIDDLE)
