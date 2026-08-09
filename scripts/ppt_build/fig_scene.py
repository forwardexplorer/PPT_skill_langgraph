"""GE-VPR scene schematic: the full purely-vision global-localization pipeline.

Rendered as one wide PNG so its internal elements never collide with slide text.
Depicts: urban autonomous vehicle + camera under challenging conditions →
dense-SLAM front-end → 3D-RGB point cloud + 2D DINOv2 backbone →
2D-3D hybrid feature fusion → GE global descriptor → loop-closure / global
re-localization against the map database (drift eliminated).
Online Iconify icons are rasterized and composited onto the axis.
"""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle, FancyArrowPatch, Circle
from .icons import draw_icon_on_ax

OUT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..",
                                   "outputs", "figs"))
os.makedirs(OUT, exist_ok=True)

NAVY = "#1F3864"; BLUE = "#1A56DB"; ACC = "#2E86DE"; TEAL = "#17A2B8"
GREEN = "#2E9E5B"; ORANGE = "#E8833A"; RED = "#D64545"; GREY = "#6B7280"


def _panel(ax, x, y, w, h, fc="#FFFFFF", ec="#D6DEEA", lw=1.4, r=0.03, z=1):
    p = FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
                       fc=fc, ec=ec, lw=lw, zorder=z)
    ax.add_patch(p)


def _arrow(ax, p0, p1, color=NAVY, lw=2.2, ls="-", z=8, ms=18):
    ax.add_patch(FancyArrowPatch(p0, p1, arrowstyle="-|>", mutation_scale=ms,
                 color=color, lw=lw, ls=ls, zorder=z))


def build_scene(path=None):
    path = path or os.path.join(OUT, "scene_schematic.png")
    fig, ax = plt.subplots(figsize=(12.4, 4.9), dpi=210)
    ax.set_xlim(0, 124); ax.set_ylim(0, 49); ax.axis("off")

    # =============== LEFT: urban driving under perceptual challenges ===============
    _panel(ax, 1.5, 2.0, 40, 43, fc="#F2F6FC", ec="#C9D6EA", r=0.02)
    ax.text(21.5, 43.3, "Urban Autonomous Driving",
            ha="center", va="center", fontsize=12, fontweight="bold", color=NAVY)

    # road strip with vehicle + camera FoV
    ax.add_patch(Rectangle((4, 13.5), 35, 6.5, fc="#5B6B86", ec="none", zorder=2))
    for lx in range(7, 39, 6):
        ax.add_patch(Rectangle((lx, 16.4), 3.0, 0.7, fc="#E8EDF5", ec="none", zorder=3))
    # camera field of view
    ax.add_patch(plt.Polygon([(19, 20.5), (33, 33), (36, 22)],
                             closed=True, fc=ACC, alpha=0.13, ec="none", zorder=3))
    draw_icon_on_ax(ax, "mdi:car-side", (14, 18.4), 0.34, color=BLUE)
    draw_icon_on_ax(ax, "mdi:cctv", (18.6, 22.4), 0.11, color=NAVY)
    ax.text(14, 11.6, "ego-vehicle + monocular camera", ha="center", va="center",
            fontsize=8, color=BLUE, fontweight="bold")

    # GPS denied / unreliable
    draw_icon_on_ax(ax, "mdi:crosshairs-gps", (33, 38), 0.14, color="8AA0C0")
    ax.add_patch(Circle((33, 38), 2.7, fill=False, ec=RED, lw=2.2, zorder=8))
    ax.plot([31.0, 35.0], [40.0, 36.0], color=RED, lw=2.2, zorder=9)
    ax.text(33, 34.2, "GPS unreliable", ha="center", va="center", fontsize=7.6,
            color=RED, style="italic", fontweight="bold")

    # perceptual challenge chips
    chal = [("mdi:weather-fog", (8.5, 30.5), GREY, "weather"),
            ("mdi:weather-night", (8.5, 25.0), NAVY, "day / night"),
            ("mdi:eye-arrow-right", (8.5, 37.5), ORANGE, "viewpoint")]
    for name, (sx, sy), col, lab in chal:
        ax.add_patch(Circle((sx, sy), 1.9, fc="white", ec=col, lw=1.4, zorder=5))
        draw_icon_on_ax(ax, name, (sx, sy), 0.085, color=col.lstrip("#"))
        ax.text(sx + 3.0, sy, lab, ha="left", va="center", fontsize=7.6, color=col)
    ax.text(21.5, 6.8, "loop closures re-localize the vehicle & cancel VO drift",
            ha="center", va="center", fontsize=8, color=GREY, style="italic")

    # query image out to the pipeline
    _arrow(ax, (41.8, 24), (47.5, 24), NAVY, 2.4)
    ax.text(44.6, 26.0, "query\nimage seq.", ha="center", va="center", fontsize=7.8,
            color=NAVY, fontweight="bold")

    # =============== MIDDLE: GE-VPR dual-branch feature engine ===============
    # 2D VPR backbone (top)
    _panel(ax, 48, 25.0, 43, 19.5, fc="#EAF1FB", ec="#C9D6EA", r=0.02)
    ax.text(50.0, 42.8, "2D VPR Backbone", ha="left", va="center",
            fontsize=10.5, fontweight="bold", color=BLUE)
    draw_icon_on_ax(ax, "mdi:image-outline", (54.0, 36.5), 0.11, color=NAVY)
    ax.text(54.0, 32.6, "RGB image", ha="center", fontsize=7.2, color=GREY)
    _panel(ax, 60, 27.4, 12.5, 14.2, fc="#FFFFFF", ec=ACC, lw=1.5, r=0.05, z=3)
    ax.text(66.2, 39.4, "DINOv2 ViT", ha="center", fontsize=8, fontweight="bold",
            color=NAVY, zorder=4)
    ax.text(66.2, 36.7, "+ multi-scale\nconv. adapter", ha="center", fontsize=7,
            color=GREY, zorder=4)
    ax.text(66.2, 31.6, "multi-level\nGeM pooling", ha="center", fontsize=7,
            color=ACC, zorder=4, fontweight="bold")
    _panel(ax, 76, 30.0, 13, 9.0, fc="#FFFFFF", ec=NAVY, lw=1.5, r=0.05, z=3)
    ax.text(82.5, 34.5, "raw 2D\ndescriptor\nF₂D", ha="center", va="center",
            fontsize=7.8, color=NAVY, fontweight="bold", zorder=4)
    _arrow(ax, (56.5, 35.0), (59.5, 34.6), GREY, 1.6, ms=13)
    _arrow(ax, (72.5, 34.5), (75.5, 34.5), GREY, 1.6, ms=13)

    # 3D hybrid refinement (bottom)
    _panel(ax, 48, 3.0, 43, 20.5, fc="#FFF6EE", ec="#EAD3BE", r=0.02)
    ax.text(50.0, 21.6, "3D Hybrid Refinement", ha="left", va="center",
            fontsize=10.5, fontweight="bold", color=ORANGE)
    draw_icon_on_ax(ax, "mdi:motion-play-outline", (54.0, 15.5), 0.11, color=TEAL)
    ax.text(54.0, 11.4, "dense-SLAM\nfront-end", ha="center", fontsize=6.9, color=GREY)
    _panel(ax, 59.5, 6.0, 13, 12.5, fc="#FFFFFF", ec=TEAL, lw=1.5, r=0.05, z=3)
    draw_icon_on_ax(ax, "mdi:cube-scan", (65.9, 14.6), 0.11, color=TEAL)
    ax.text(65.9, 10.6, "3D-RGB\npoint cloud\n(X,Y,Z,R,G,B)", ha="center",
            va="center", fontsize=6.8, color=NAVY, fontweight="bold", zorder=4)
    _panel(ax, 76, 6.0, 13, 12.5, fc="#FFFFFF", ec=ORANGE, lw=1.5, r=0.05, z=3)
    ax.text(82.5, 15.9, "VSA fusion", ha="center", fontsize=7.8, fontweight="bold",
            color=ORANGE, zorder=4)
    ax.text(82.5, 11.0, "sparse-conv +\nkeypoints +\n2D semantics", ha="center",
            va="center", fontsize=6.8, color=GREY, zorder=4)
    _arrow(ax, (56.5, 13.0), (59.0, 12.5), GREY, 1.6, ms=13)
    _arrow(ax, (72.5, 12.2), (75.5, 12.2), GREY, 1.6, ms=13)
    # 2D semantics feeding the VSA (cross-branch)
    _arrow(ax, (82.5, 29.6), (82.5, 18.7), ACC, 1.7, ls=(0, (4, 2)), z=6, ms=13)
    ax.text(84.3, 24.0, "2D semantics", ha="left", va="center", fontsize=6.9,
            color=ACC, style="italic")

    # =============== RIGHT: descriptor modifier -> GE global descriptor ===============
    _panel(ax, 76, 20.0, 13, 8.5, fc="#FFFFFF", ec=ORANGE, lw=1.5, r=0.06, z=3)
    ax.text(82.5, 24.2, "descriptor\nmodifier\nF₃D (K=4)", ha="center", va="center",
            fontsize=7.4, color=ORANGE, fontweight="bold", zorder=4)
    _arrow(ax, (82.5, 18.5), (82.5, 19.9), ORANGE, 1.7, ms=12)

    # fusion node
    _panel(ax, 94.5, 18.0, 12.5, 11.5, fc="#EAF1FB", ec=BLUE, lw=1.8, r=0.06, z=3)
    ax.text(100.75, 26.4, "PCA\nfuse & refine", ha="center", va="center",
            fontsize=8.2, color=BLUE, fontweight="bold", zorder=4)
    ax.text(100.75, 21.0, "F₂D ⊕ F₃D", ha="center", va="center", fontsize=8.6,
            color=NAVY, fontweight="bold", zorder=4)
    _arrow(ax, (82.5, 34.5), (94.2, 27.5), NAVY, 1.9, ms=14)  # 2D in
    _arrow(ax, (89.2, 23.8), (94.2, 23.8), ORANGE, 1.9, ms=14)  # 3D modifier in

    # GE global descriptor
    _panel(ax, 94.5, 6.0, 12.5, 9.0, fc=BLUE, ec=BLUE, r=0.06, z=3)
    ax.text(100.75, 12.6, "GE global", ha="center", fontsize=8.4, color="white",
            fontweight="bold", zorder=4)
    ax.text(100.75, 9.4, "descriptor\nf(F_g) ∈ ℝ⁴⁰⁹⁶", ha="center", va="center",
            fontsize=7.6, color="#DCE6FA", zorder=4)
    _arrow(ax, (100.75, 17.9), (100.75, 15.1), BLUE, 2.0, ms=13)

    # =============== FAR RIGHT: map database + loop closure ===============
    _panel(ax, 110, 6.0, 12.5, 38.5, fc="#F2F6FC", ec="#C9D6EA", r=0.03)
    ax.text(116.25, 42.7, "Map DB", ha="center", fontsize=9.5, fontweight="bold",
            color=NAVY)
    draw_icon_on_ax(ax, "mdi:database-search", (116.25, 34.0), 0.19, color=BLUE)
    ax.text(116.25, 27.0, "global\ndescriptor\ndatabase", ha="center", va="center",
            fontsize=7.4, color=GREY)
    draw_icon_on_ax(ax, "mdi:map-marker-check", (116.25, 18.0), 0.15, color=GREEN)
    ax.text(116.25, 12.6, "loop closure\n& global\nre-localization", ha="center",
            va="center", fontsize=7.2, color=GREEN, fontweight="bold")
    _arrow(ax, (107.2, 10.5), (109.6, 13.0), BLUE, 2.0, ms=14)  # descriptor -> DB
    # feedback to vehicle (drift correction) — routed high above all panels
    ax.add_patch(FancyArrowPatch((116.25, 44.7), (21.5, 45.6), arrowstyle="-|>",
                 mutation_scale=13, color=GREEN, lw=1.7, ls=(0, (5, 3)),
                 connectionstyle="arc3,rad=0.08", zorder=6))
    ax.text(68, 48.2, "re-localization constraint  →  cancels trajectory drift",
            ha="center", va="center", fontsize=8, color=GREEN, fontweight="bold")

    fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
    fig.savefig(path, dpi=210, transparent=False, facecolor="white")
    plt.close(fig)
    return path


if __name__ == "__main__":
    print(build_scene())
