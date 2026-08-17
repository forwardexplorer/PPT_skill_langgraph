"""Approximate PPTX -> PNG previewer using real shape geometry, so layout and
overlaps can be inspected visually. Not pixel-perfect, but faithful to boxes."""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle
from pptx import Presentation
from pptx.util import Emu
from pptx.enum.shapes import MSO_SHAPE_TYPE

EMU = 914400.0


def _rgb(color):
    try:
        return "#" + str(color.rgb)
    except Exception:
        return None


def render(pptx_path, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    prs = Presentation(pptx_path)
    sw = prs.slide_width / EMU
    sh = prs.slide_height / EMU
    paths = []
    for idx, slide in enumerate(prs.slides, 1):
        fig, ax = plt.subplots(figsize=(sw, sh), dpi=96)
        ax.set_xlim(0, sw); ax.set_ylim(0, sh); ax.invert_yaxis(); ax.axis("off")
        # background
        try:
            bg = _rgb(slide.background.fill.fore_color) or "#FFFFFF"
        except Exception:
            bg = "#FFFFFF"
        ax.add_patch(Rectangle((0, 0), sw, sh, fc=bg, ec="none", zorder=0))
        for shp in slide.shapes:
            _draw_shape(ax, shp)
        fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
        p = os.path.join(out_dir, f"slide_{idx:02d}.png")
        fig.savefig(p, dpi=96); plt.close(fig)
        paths.append(p)
    return paths


def _draw_shape(ax, shp):
    try:
        x = shp.left / EMU; y = shp.top / EMU
        w = shp.width / EMU; h = shp.height / EMU
    except Exception:
        return
    # picture
    if shp.shape_type == MSO_SHAPE_TYPE.PICTURE:
        try:
            import matplotlib.image as mpimg
            img = mpimg.imread(shp.image.blob and _tmp(shp))
            ax.imshow(img, extent=(x, x + w, y + h, y), zorder=3, aspect="auto")
            return
        except Exception:
            ax.add_patch(Rectangle((x, y), w, h, fc="#DDE6F2", ec="#9FB0CC", zorder=3))
            ax.text(x + w / 2, y + h / 2, "[figure]", ha="center", va="center",
                    fontsize=8, color="#6B7280"); return
    # autoshape fill/line
    fc = "none"; ec = "none"
    try:
        if shp.fill.type is not None and shp.fill.type == 1:
            fc = _rgb(shp.fill.fore_color) or "none"
    except Exception:
        pass
    try:
        ec = _rgb(shp.line.color) or "none"
    except Exception:
        pass
    has_geom = shp.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE
    if has_geom and (fc != "none" or ec != "none"):
        ax.add_patch(FancyBboxPatch((x, y), w, h,
                     boxstyle="round,pad=0,rounding_size=0.04",
                     fc=(fc if fc != "none" else "none"),
                     ec=(ec if ec != "none" else "none"), lw=1.0, zorder=2))
    # text
    if shp.has_text_frame:
        _draw_text(ax, shp, x, y, w, h)


def _tmp(shp):
    import tempfile, hashlib
    blob = shp.image.blob
    key = hashlib.md5(blob).hexdigest()[:10]
    p = os.path.join(tempfile.gettempdir(), f"pv_{key}.png")
    if not os.path.exists(p):
        with open(p, "wb") as f:
            f.write(blob)
    return p


def _draw_text(ax, shp, x, y, w, h):
    tf = shp.text_frame
    n = max(1, len(tf.paragraphs))
    line_h = h / n
    for i, p in enumerate(tf.paragraphs):
        txt = "".join(r.text for r in p.runs) or p.text
        if not txt.strip():
            continue
        size = 12
        color = "#333333"
        bold = False
        if p.runs:
            r0 = p.runs[0]
            if r0.font.size:
                size = r0.font.size.pt
            c = _rgb(r0.font.color)
            if c:
                color = c
            bold = bool(r0.font.bold)
        align = {1: "center", 2: "right"}.get(
            p.alignment if p.alignment is not None else 0, "left")
        ha = align
        tx = x + (w / 2 if ha == "center" else (w - 0.05 if ha == "right" else 0.05))
        ty = y + line_h * (i + 0.5)
        ax.text(tx, ty, txt, ha=ha, va="center", fontsize=size * 0.72,
                color=color, fontweight=("bold" if bold else "normal"),
                zorder=5, wrap=True)


if __name__ == "__main__":
    import sys
    pp = sys.argv[1] if len(sys.argv) > 1 else "outputs/A_visual_localization.pptx"
    out = os.path.join(os.path.dirname(pp), "preview")
    for f in render(pp, out):
        print(f)
