"""Scene schematic: underground parking-lot self-localization system model.
Rendered as one wide PNG so its internal elements never collide with slide text.
"""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle, FancyArrowPatch, Circle
from matplotlib.lines import Line2D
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


def build_scene(path=None):
    path = path or os.path.join(OUT, "scene_schematic.png")
    fig, ax = plt.subplots(figsize=(12.4, 4.55), dpi=210)
    ax.set_xlim(0, 124); ax.set_ylim(0, 45.5); ax.axis("off")

    # ============ LEFT: GPS-denied underground environment ============
    _panel(ax, 1.5, 2.0, 58, 42, fc="#F2F6FC", ec="#C9D6EA", r=0.02)
    ax.text(30.5, 42.6, "Underground Parking Lot  ·  GPS / INS Denied",
            ha="center", va="center", fontsize=12.5, fontweight="bold", color=NAVY)

    # ceiling slab + pillars (cross-section feel)
    ax.add_patch(Rectangle((3.5, 37.6), 54, 1.6, fc="#B9C6DC", ec="none", zorder=2))
    for px in (9, 24, 39, 52):
        ax.add_patch(Rectangle((px, 8.5), 2.4, 29.1, fc="#CBD5E6", ec="#9FB0CC",
                               lw=0.8, zorder=2))
    # floor
    ax.add_patch(Rectangle((3.5, 6.5), 54, 2.2, fc="#5B6B86", ec="none", zorder=2))

    # blocked satellite (GPS denied)
    draw_icon_on_ax(ax, "mdi:satellite-variant", (47, 34.5), 0.19, color="8AA0C0")
    ax.add_patch(Circle((47, 34.5), 2.9, fill=False, ec=RED, lw=2.4, zorder=8))
    ax.plot([44.9, 49.1], [36.6, 32.4], color=RED, lw=2.4, zorder=8)
    ax.text(53.0, 34.5, "no GPS", ha="center", va="center", fontsize=8.5,
            color=RED, style="italic", fontweight="bold")

    # sampling grid nodes + trajectory
    gy = 12.5
    nodes = [(8, gy), (15, gy + 3), (22, gy + 4.5), (30, gy + 4), (38, gy + 2.6),
             (46, gy + 1.2), (53, gy)]
    xs = [n[0] for n in nodes]; ys = [n[1] for n in nodes]
    ax.plot(xs, ys, color=ACC, lw=2.0, ls=(0, (5, 3)), zorder=4)
    for (nx, ny) in nodes:
        ax.add_patch(Circle((nx, ny), 0.6, fc=ACC, ec="white", lw=1.0, zorder=5))
    ax.text(9.5, gy - 2.4, "gridded sampling sites", ha="left", va="center",
            fontsize=8.5, color=ACC, fontweight="bold")

    # camera field of view (behind vehicle icon)
    ax.add_patch(plt.Polygon([(31.5, gy + 5.6), (44, gy + 11.5), (45, gy + 2.5)],
                             closed=True, fc=ACC, alpha=0.13, ec="none", zorder=3))
    # intelligent vehicle + onboard camera
    draw_icon_on_ax(ax, "mdi:car-side", (30, gy + 3.6), 0.42, color=BLUE)
    draw_icon_on_ax(ax, "mdi:cctv", (32.2, gy + 8.0), 0.14, color=NAVY)
    ax.text(30, gy - 0.2, "Intelligent Vehicle", ha="center", va="center",
            fontsize=8.2, color=BLUE, fontweight="bold")

    # semantic signs on walls / floor  (ring first, icon on top)
    sem = [("mdi:exit-run", (11, 31), GREEN, 0.11),
           ("mdi:fire", (25, 32), RED, 0.10),
           ("mdi:arrow-up-bold", (40, 30), ORANGE, 0.10),
           ("mdi:sign-direction", (53, 31), TEAL, 0.11),
           ("mdi:parking", (18, 24.5), BLUE, 0.10)]
    for name, (sx, sy), col, zm in sem:
        ax.add_patch(Circle((sx, sy), 1.9, fc="white", ec=col, lw=1.5, zorder=5))
        draw_icon_on_ax(ax, name, (sx, sy), zm, color=col.lstrip("#"))
    ax.text(30.5, 20.6, "static semantics:  exit · fire · arrow · direction · parking",
            ha="center", va="center", fontsize=8, color=GREY)

    # arrow: scene -> onboard visual system
    ax.add_patch(FancyArrowPatch((57.5, 23), (63.5, 23), arrowstyle="-|>",
                 mutation_scale=18, color=NAVY, lw=2.2, zorder=8))
    ax.text(60.5, 24.6, "query\nimage", ha="center", va="center", fontsize=8,
            color=NAVY, fontweight="bold")

    # ============ RIGHT: offline map + online localization ============
    # OFFLINE mapping card
    _panel(ax, 64, 24.5, 58.5, 19.5, fc="#EAF1FB", ec="#C9D6EA", r=0.02)
    ax.text(66.2, 42.4, "OFFLINE  ·  Mapping", ha="left", va="center",
            fontsize=11, fontweight="bold", color=BLUE)
    draw_icon_on_ax(ax, "mdi:image-multiple", (69.5, 36.2), 0.13, color=NAVY)
    ax.text(69.5, 32.9, "image data", ha="center", fontsize=7.6, color=GREY)
    draw_icon_on_ax(ax, "mdi:cube-outline", (69.5, 29.6), 0.13, color=TEAL)
    ax.text(69.5, 26.6, "3D data", ha="center", fontsize=7.6, color=GREY)
    # feature model box
    _panel(ax, 78, 26.2, 20, 15.6, fc="#FFFFFF", ec="#C9D6EA", r=0.03, z=3)
    ax.text(88, 40.2, "Feature Model  Ω=(H,L,C,S,O)", ha="center", fontsize=7.8,
            fontweight="bold", color=NAVY, zorder=4)
    for i, (lab, col) in enumerate([("Holistic H", NAVY), ("Local L", ACC),
                                    ("Conv. C", TEAL), ("Sem.Topo S", ORANGE),
                                    ("3D  O", GREEN)]):
        yy = 38.2 - i * 2.35
        ax.add_patch(Rectangle((79, yy - 0.85), 18, 1.7, fc="white", ec=col,
                               lw=1.3, zorder=4))
        ax.text(80, yy, lab, ha="left", va="center", fontsize=7.6, color=col,
                fontweight="bold", zorder=5)
    draw_icon_on_ax(ax, "mdi:database", (110, 34.5), 0.20, color=BLUE)
    ax.text(110, 28.6, "Scene Map\n(offline model)", ha="center", fontsize=7.8,
            color=NAVY, fontweight="bold")
    ax.add_patch(FancyArrowPatch((72.5, 33), (77.6, 33), arrowstyle="-|>",
                 mutation_scale=13, color=GREY, lw=1.6, zorder=5))
    ax.add_patch(FancyArrowPatch((98.4, 33.5), (105.5, 34.2), arrowstyle="-|>",
                 mutation_scale=13, color=GREY, lw=1.6, zorder=5))

    # ONLINE localization card
    _panel(ax, 64, 2.0, 58.5, 20.0, fc="#FFF6EE", ec="#EAD3BE", r=0.02)
    ax.text(66.2, 20.4, "ONLINE  ·  Localization", ha="left", va="center",
            fontsize=11, fontweight="bold", color=ORANGE)
    stages = [("Scene\nRecognition", "DK-KNN\nfeature fusion", BLUE),
              ("Metric\nLocalization", "MLE  PnP +\nsem. topology", TEAL),
              ("Vehicle\nPose  [R,t]", "sub-metre\n2D position", GREEN)]
    bx = 66.5
    for i, (top, sub, col) in enumerate(stages):
        x0 = bx + i * 18.7
        _panel(ax, x0, 6.0, 15.5, 11.0, fc="white", ec=col, lw=1.6, r=0.04, z=3)
        ax.text(x0 + 7.75, 14.6, top, ha="center", va="center", fontsize=9,
                fontweight="bold", color=col, zorder=5)
        ax.text(x0 + 7.75, 9.3, sub, ha="center", va="center", fontsize=7.8,
                color=GREY, zorder=5)
        if i < 2:
            ax.add_patch(FancyArrowPatch((x0 + 15.7, 11.5), (x0 + 18.5, 11.5),
                         arrowstyle="-|>", mutation_scale=15, color=NAVY,
                         lw=2.0, zorder=6))
    # link offline map down into online recognition
    ax.add_patch(FancyArrowPatch((110, 27.5), (74, 17.3), arrowstyle="-|>",
                 mutation_scale=14, color=BLUE, lw=1.8, ls=(0, (4, 2)), zorder=6))
    ax.text(95, 22.6, "map matching", ha="center", fontsize=7.6, color=BLUE,
            style="italic")

    fig.subplots_adjust(left=0, right=1, top=1, bottom=0)
    fig.savefig(path, dpi=210, transparent=False, facecolor="white")
    plt.close(fig)
    return path
