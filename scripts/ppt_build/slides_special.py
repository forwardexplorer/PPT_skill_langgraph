"""Cover, section-divider and closing slides."""
from pptx.util import Inches, Pt
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from . import theme as T
from .layout import add_rect, add_text, add_pic, set_bg, rgb
from .icons import render_icon

SECTIONS = ["Research Background", "System Model & Problem",
            "Method & Algorithm", "Simulation & Results"]


def cover(slide):
    set_bg(slide, T.NAVY)
    # decorative bands
    add_rect(slide, 0, 0, T.SW, 0.18, fill=T.ACCENT)
    add_rect(slide, 0, T.SH - 0.18, T.SW, 0.18, fill=T.ACCENT)
    add_rect(slide, 0, 5.55, T.SW, 0.03, fill="3A5490")
    # venue
    add_text(slide, 1.0, 0.9, 11.3, 0.4,
             [("IEEE TRANSACTIONS ON INTELLIGENT TRANSPORTATION SYSTEMS · 2026",
               13, "9FB6E0", True)], align=PP_ALIGN.CENTER)
    # main title
    add_text(slide, 1.0, 1.95, 11.3, 2.2, [
        [("Robust Global Localization for Urban Autonomous Vehicles",
          30, "FFFFFF", True)],
        [("via 3D Geometric-Enhanced Visual Place Recognition", 30, "FFFFFF", True)],
    ], align=PP_ALIGN.CENTER, line_spacing=1.08)
    add_text(slide, 1.0, 4.20, 11.3, 0.9,
             [("GE-VPR · Fusing Rich 2D Appearance with Stable 3D Geometry",
               18, "8FE3F0", False)], align=PP_ALIGN.CENTER)
    # authors / affiliation
    add_text(slide, 1.0, 5.75, 11.3, 1.1, [
        [("J. Shang · Y. Liu · Y. Xu · J. Xiao · D. Ma", 14, "D6E2F5", False)],
        [("Zhejiang University  ·  Peng Cheng Laboratory   —   IEEE T-ITS, Vol. 26, 2025",
          11.5, "9FB6E0", False)],
    ], align=PP_ALIGN.CENTER, line_spacing=1.15)


def _toc_row(slide, y, idx, text, active):
    col = T.PRIMARY if active else "FFFFFF"
    txt_col = "FFFFFF" if active else T.NAVY
    num_col = "FFFFFF" if active else T.PRIMARY
    add_rect(slide, 4.0, y, 5.35, 0.82, fill=col, line=T.PRIMARY, line_w=1.3,
             shape=MSO_SHAPE.ROUNDED_RECTANGLE, shadow=active)
    add_rect(slide, 4.18, y + 0.16, 0.5, 0.5, fill=(("FFFFFF" if active else T.BAND_BG)),
             shape=MSO_SHAPE.OVAL)
    add_text(slide, 4.18, y + 0.16, 0.5, 0.5, [(f"{idx}", 15, T.PRIMARY, True)],
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    add_text(slide, 4.95, y, 4.2, 0.82, [(text, 15, txt_col, True)],
             anchor=MSO_ANCHOR.MIDDLE)


def toc(slide, active_idx=None):
    set_bg(slide, T.LIGHT_BG)
    add_rect(slide, 0, 0, 3.35, T.SH, fill=T.NAVY)
    add_rect(slide, 3.35, 0, 0.08, T.SH, fill=T.ACCENT)
    add_text(slide, 0.5, 2.7, 2.5, 2.0, [
        [("目 录", 30, "FFFFFF", True)],
        [("Outline", 15, "9FB6E0", False)],
    ], line_spacing=1.2)
    ys = [1.35, 2.85, 4.35, 5.85]
    for i, s in enumerate(SECTIONS):
        _toc_row(slide, ys[i], i + 1, s, active=(active_idx == i))


def divider(slide, idx, title_cn, title_en):
    set_bg(slide, T.NAVY)
    add_rect(slide, 0, 0, T.SW, 0.16, fill=T.ACCENT)
    add_rect(slide, 0, T.SH - 0.16, T.SW, 0.16, fill=T.ACCENT)
    add_text(slide, 1.4, 2.55, 2.4, 1.8,
             [(f"{idx:02d}", 88, "3A5490", True)], anchor=MSO_ANCHOR.MIDDLE)
    add_rect(slide, 4.25, 2.75, 0.05, 1.55, fill=T.ACCENT)
    add_text(slide, 4.7, 2.7, 8.0, 1.7, [
        [(title_cn, 34, "FFFFFF", True)],
        [(title_en, 17, "8FE3F0", False)],
    ], anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.25)


def closing(slide):
    set_bg(slide, T.NAVY)
    add_rect(slide, 0, 0, T.SW, 0.18, fill=T.ACCENT)
    add_rect(slide, 0, T.SH - 0.18, T.SW, 0.18, fill=T.ACCENT)
    add_text(slide, 1.0, 2.75, 11.3, 1.2,
             [("Thank You", 46, "FFFFFF", True)], align=PP_ALIGN.CENTER)
    add_text(slide, 1.0, 4.05, 11.3, 0.7,
             [("Questions & Discussion Welcome", 18, "8FE3F0", False)],
             align=PP_ALIGN.CENTER)
