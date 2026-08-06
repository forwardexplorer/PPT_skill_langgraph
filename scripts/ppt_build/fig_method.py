"""Method figures: overall framework flowchart, and the semantic-topology
projection diagram."""
import os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Rectangle, Circle
from .fig_scene import OUT, NAVY, BLUE, ACC, TEAL, GREEN, ORANGE, RED, GREY


def _box(ax, x, y, w, h, text, fc, ec, tc="white", fs=8.5, r=0.06, bold=True):
    ax.add_patch(FancyBboxPatch((x, y), w, h,
                 boxstyle=f"round,pad=0,rounding_size={r}", fc=fc, ec=ec,
                 lw=1.6, zorder=3))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs,
            color=tc, fontweight="bold" if bold else "normal", zorder=4)


def _arrow(ax, p0, p1, color=NAVY, lw=2.0, ls="-"):
    ax.add_patch(FancyArrowPatch(p0, p1, arrowstyle="-|>", mutation_scale=15,
                 color=color, lw=lw, ls=ls, zorder=2))


def build_framework(path=None):
    """Two-lane offline/online framework flowchart."""
    path = path or os.path.join(OUT, "framework.png")
    fig, ax = plt.subplots(figsize=(11.6, 4.7), dpi=210)
    ax.set_xlim(0, 116); ax.set_ylim(0, 47); ax.axis("off")

    # lane backgrounds
    ax.add_patch(Rectangle((1, 25.5), 114, 20.5, fc="#EAF1FB", ec="#C9D6EA", lw=1.2))
    ax.add_patch(Rectangle((1, 1.0), 114, 20.5, fc="#FFF6EE", ec="#EAD3BE", lw=1.2))
    ax.text(3, 43.5, "OFFLINE  ·  Mapping Step", fontsize=11, color=BLUE, fontweight="bold")
    ax.text(3, 19.0, "ONLINE  ·  Localization Step", fontsize=11, color=ORANGE, fontweight="bold")

    # offline lane
    _box(ax, 4, 30, 15, 9, "Image &\n3D Data", "#FFFFFF", NAVY, NAVY, 8.4)
    _box(ax, 24, 34.5, 17, 6.5, "Handcrafted\nH · L", "#FFFFFF", ACC, ACC, 8)
    _box(ax, 24, 27, 17, 6.5, "Conv. C +\nSem.Topo S", "#FFFFFF", ORANGE, ORANGE, 8)
    _box(ax, 46, 30, 15, 9, "Feature Model\nΩ=(H,L,C,S,O)", "#FFFFFF", NAVY, NAVY, 7.8)
    _box(ax, 66, 30, 16, 9, "3D Assoc.\nColmap", "#FFFFFF", TEAL, TEAL, 8)
    _box(ax, 88, 30, 22, 9, "Scene Map\n(offline model)", BLUE, BLUE, "white", 9)
    _arrow(ax, (19, 34.5), (23.5, 35.5)); _arrow(ax, (19, 33), (23.5, 31))
    _arrow(ax, (41, 35), (45.5, 35.5)); _arrow(ax, (41, 30.5), (45.5, 33))
    _arrow(ax, (61, 34.5), (65.5, 34.5)); _arrow(ax, (82, 34.5), (87.5, 34.5))

    # online lane
    _box(ax, 4, 6, 15, 9, "Query\nImage", "#FFFFFF", NAVY, NAVY, 8.4)
    _box(ax, 24, 6, 20, 9, "DK-KNN\nScene Recognition", "#FFFFFF", BLUE, BLUE, 8)
    _box(ax, 49, 6, 20, 9, "PnP + MLE\nMetric Localization", "#FFFFFF", TEAL, TEAL, 8)
    _box(ax, 74, 6, 16, 9, "Pose [R,t]", "#FFFFFF", GREEN, GREEN, 8.5)
    _box(ax, 94, 6, 18, 9, "2D Position\n< 0.5 m", GREEN, GREEN, "white", 9)
    _arrow(ax, (19, 10.5), (23.5, 10.5), ORANGE)
    _arrow(ax, (44, 10.5), (48.5, 10.5), ORANGE)
    _arrow(ax, (69, 10.5), (73.5, 10.5), ORANGE)
    _arrow(ax, (90, 10.5), (93.5, 10.5), ORANGE)
    # map -> recognition (cross-lane)
    _arrow(ax, (99, 29.5), (40, 15.2), BLUE, 1.8, ls=(0, (5, 3)))
    ax.text(74, 22.6, "map matching / retrieval", fontsize=8, color=BLUE,
            style="italic", ha="center")

    fig.subplots_adjust(left=0.005, right=0.995, top=0.995, bottom=0.005)
    fig.savefig(path, dpi=210, facecolor="white"); plt.close(fig)
    return path


def build_topology(path=None):
    """Semantic topology: shapes projected onto u/v axes -> matrix S."""
    path = path or os.path.join(OUT, "topology.png")
    fig, ax = plt.subplots(figsize=(6.6, 4.4), dpi=210)
    ax.set_xlim(0, 66); ax.set_ylim(0, 44); ax.axis("off")

    # image coordinate frame
    ax.add_patch(Rectangle((6, 9), 34, 30, fc="#F2F6FC", ec=NAVY, lw=1.6))
    ax.annotate("", xy=(43, 9), xytext=(6, 9),
                arrowprops=dict(arrowstyle="-|>", color=NAVY, lw=1.8))
    ax.annotate("", xy=(6, 42), xytext=(6, 9),
                arrowprops=dict(arrowstyle="-|>", color=NAVY, lw=1.8))
    ax.text(44.5, 8.2, "u", fontsize=12, color=NAVY, fontweight="bold")
    ax.text(4.4, 43, "v", fontsize=12, color=NAVY, fontweight="bold")

    # semantic feature regions (different shapes)
    feats = [((15, 30), TEAL, "s1"), ((27, 33), ORANGE, "s2"),
             ((33, 20), GREEN, "s3"), ((20, 16), RED, "s4")]
    for (fx, fy), col, lab in feats:
        ax.add_patch(Circle((fx, fy), 2.6, fc=col, ec="white", lw=1.4, zorder=4))
        ax.text(fx, fy, lab, ha="center", va="center", fontsize=7.5,
                color="white", fontweight="bold", zorder=5)
        # projections
        ax.plot([fx, fx], [fy, 9], color=col, lw=1.0, ls=(0, (2, 2)), zorder=3)
        ax.plot([fx, 6], [fy, fy], color=col, lw=1.0, ls=(0, (2, 2)), zorder=3)
        ax.add_patch(Circle((fx, 9), 0.7, fc=col, ec="none", zorder=4))
        ax.add_patch(Circle((6, fy), 0.7, fc=col, ec="none", zorder=4))
    ax.text(23, 40.3, "feature regions projected on axes", ha="center",
            fontsize=8.2, color=GREY)

    # arrow to matrix
    ax.annotate("", xy=(52, 24), xytext=(45, 24),
                arrowprops=dict(arrowstyle="-|>", color=NAVY, lw=2.0))

    # topology matrix S
    ax.add_patch(FancyBboxPatch((51, 12), 13.5, 24,
                 boxstyle="round,pad=0,rounding_size=0.4", fc="white",
                 ec=BLUE, lw=1.8, zorder=3))
    ax.text(57.7, 33.6, "S = [Su; Sv]", ha="center", fontsize=9,
            color=BLUE, fontweight="bold", zorder=4)
    rng = np.array([[1, 0, 1], [0, 1, 1], [1, 1, 0], [1, 0, 0]])
    for i in range(4):
        for j in range(3):
            v = rng[i, j]
            ax.add_patch(Rectangle((52.5 + j * 3.5, 27.5 - i * 3.5), 3, 3,
                         fc=(BLUE if v else "#FFFFFF"), ec="#B9C6DC", lw=0.8,
                         zorder=4))
            ax.text(54 + j * 3.5, 29 - i * 3.5, str(v), ha="center", va="center",
                    fontsize=7, color=("white" if v else GREY), zorder=5)
    ax.text(57.7, 10.2, "binary topology code", ha="center", fontsize=8,
            color=GREY)

    fig.subplots_adjust(left=0.01, right=0.99, top=0.99, bottom=0.01)
    fig.savefig(path, dpi=210, facecolor="white"); plt.close(fig)
    return path
