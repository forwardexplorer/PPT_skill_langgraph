"""GE-VPR method figures:
  build_framework : the two-branch GE-VPR architecture (paper Fig. 2)
  build_hybrid    : the 3D hybrid structural feature extraction / VSA fusion detail
"""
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


def _arrow(ax, p0, p1, color=NAVY, lw=2.0, ls="-", ms=15):
    ax.add_patch(FancyArrowPatch(p0, p1, arrowstyle="-|>", mutation_scale=ms,
                 color=color, lw=lw, ls=ls, zorder=2))


def build_framework(path=None):
    """Two-branch GE-VPR architecture: 2D VPR backbone (top lane) and 3D hybrid
    descriptor refinement (bottom lane), fused via PCA into the GE global descriptor."""
    path = path or os.path.join(OUT, "framework.png")
    fig, ax = plt.subplots(figsize=(11.6, 4.7), dpi=210)
    ax.set_xlim(0, 116); ax.set_ylim(0, 47); ax.axis("off")

    # lane backgrounds
    ax.add_patch(Rectangle((1, 25.5), 100, 20.5, fc="#EAF1FB", ec="#C9D6EA", lw=1.2))
    ax.add_patch(Rectangle((1, 1.0), 100, 20.5, fc="#FFF6EE", ec="#EAD3BE", lw=1.2))
    ax.text(3, 43.6, "2D VPR BACKBONE  ·  rich appearance / color / semantics",
            fontsize=10, color=BLUE, fontweight="bold")
    ax.text(3, 19.0, "3D HYBRID REFINEMENT  ·  stable geometric structure",
            fontsize=10, color=ORANGE, fontweight="bold")

    # ---- 2D backbone lane ----
    _box(ax, 4, 30, 13, 9, "RGB\nimage", "#FFFFFF", NAVY, NAVY, 8.4)
    _box(ax, 21, 30, 16, 9, "DINOv2 ViT\n+ conv adapter", "#FFFFFF", ACC, ACC, 7.9)
    _box(ax, 41, 30, 15, 9, "multi-level\nGeM + attn.", "#FFFFFF", ACC, ACC, 8)
    _box(ax, 60, 30, 15, 9, "raw 2D desc.\nF₂D (14×D)", "#FFFFFF", NAVY, NAVY, 8)
    for x0, x1 in ((17, 20.5), (37, 40.5), (56, 59.5)):
        _arrow(ax, (x0, 34.5), (x1, 34.5), GREY, 1.7, ms=13)

    # ---- 3D refinement lane ----
    _box(ax, 4, 6, 13, 9, "dense-SLAM\nfront-end", "#FFFFFF", TEAL, TEAL, 8)
    _box(ax, 21, 6, 16, 9, "3D-RGB point\ncloud P∈ℝ^{J×6}", "#FFFFFF", TEAL, TEAL, 7.7)
    _box(ax, 41, 6, 15, 9, "hybrid VSA\n2D-3D fusion", "#FFFFFF", ORANGE, ORANGE, 8)
    _box(ax, 60, 6, 15, 9, "modifier F₃D\nNetVLAD K=4", "#FFFFFF", ORANGE, ORANGE, 7.9)
    for x0, x1 in ((17, 20.5), (37, 40.5), (56, 59.5)):
        _arrow(ax, (x0, 10.5), (x1, 10.5), ORANGE, 1.7, ms=13)
    # 2D semantics injected into the VSA fusion (cross-lane, dashed)
    _arrow(ax, (48.5, 29.5), (48.5, 15.2), ACC, 1.6, ls=(0, (4, 2)))
    ax.text(50.0, 22.3, "2D semantics", fontsize=7.6, color=ACC, style="italic")

    # ---- fusion column ----
    _box(ax, 80, 18, 15, 11, "PCA\nfuse & reduce", "#EAF1FB", BLUE, BLUE, 8.6)
    ax.text(87.5, 20.4, "F₂D ⊕ F₃D", ha="center", fontsize=8, color=NAVY,
            fontweight="bold", zorder=4)
    _arrow(ax, (75, 34.5), (80, 27.0), NAVY, 1.9, ms=14)     # 2D into fusion
    _arrow(ax, (75, 10.5), (80, 20.0), ORANGE, 1.9, ms=14)   # 3D modifier into fusion
    _box(ax, 80, 3.0, 32, 11, "GE global descriptor   f(F_g) ∈ ℝ⁴⁰⁹⁶",
         BLUE, BLUE, "white", 8.8)
    _arrow(ax, (87.5, 17.9), (87.5, 14.1), BLUE, 2.0, ms=13)
    # descriptor role annotation
    ax.text(96.5, 33.5, "loop closure\n& global\nre-localization", ha="center",
            va="center", fontsize=8, color=GREEN, fontweight="bold")
    _arrow(ax, (100.5, 8.5), (104, 14.0), GREEN, 1.8, ms=13)
    ax.add_patch(Circle((104, 33.5), 0.0))  # spacer no-op keeps layout intent

    fig.subplots_adjust(left=0.005, right=0.995, top=0.995, bottom=0.005)
    fig.savefig(path, dpi=210, facecolor="white"); plt.close(fig)
    return path


def build_hybrid(path=None):
    """3D hybrid structural feature extraction: voxel sparse-conv pyramid + FPS
    keypoints + VSA aggregation fused with 2D semantics, then attention + NetVLAD."""
    path = path or os.path.join(OUT, "hybrid.png")
    fig, ax = plt.subplots(figsize=(6.6, 4.4), dpi=210)
    ax.set_xlim(0, 66); ax.set_ylim(0, 44); ax.axis("off")

    # point cloud -> voxelization
    _box(ax, 2, 30, 13, 9, "point cloud\nP∈ℝ^{J×6}", "#FFFFFF", TEAL, TEAL, 7.6)
    _box(ax, 2, 17, 13, 9, "voxelize\nLv×Wv×Hv", "#FFFFFF", TEAL, TEAL, 7.6)
    _arrow(ax, (8.5, 29.7), (8.5, 26.2), TEAL, 1.5, ms=12)

    # sparse-conv pyramid (stacked, downsampled)
    for i, (yy, ww) in enumerate([(3.0, 12), (5.4, 9.6), (7.8, 7.2)]):
        ax.add_patch(FancyBboxPatch((3 + i * 0.9, yy), ww, 6.5 - i * 0.6,
                     boxstyle="round,pad=0,rounding_size=0.3",
                     fc="#FFFFFF", ec=NAVY, lw=1.3, zorder=3 + i))
    ax.text(9.5, 6.2, "sparse-conv\nvoxel pyramid\n(2× down)", ha="center",
            va="center", fontsize=6.9, color=NAVY, fontweight="bold", zorder=8)
    _arrow(ax, (8.5, 16.7), (8.5, 10.0), TEAL, 1.5, ms=12)

    # FPS keypoints + VSA
    _box(ax, 22, 24, 15, 8.5, "FPS keypoints\nN = 256", "#FFFFFF", BLUE, BLUE, 7.6)
    _box(ax, 22, 12, 15, 8.5, "VSA aggregate\nf_kp=[f_pv,f_raw,f_bev]",
         "#FFFFFF", ORANGE, ORANGE, 6.9)
    _arrow(ax, (16, 6.5), (24, 12.2), NAVY, 1.5, ms=12)     # pyramid -> VSA
    _arrow(ax, (29.5, 23.7), (29.5, 20.7), BLUE, 1.5, ms=12)

    # 2D semantic branch (top)
    _box(ax, 22, 35, 15, 6.5, "2D semantics\nproj + bilinear", "#FFFFFF", ACC, ACC, 7.2)
    ax.text(29.5, 33.0, "f_si (Ds=128)", ha="center", fontsize=6.6, color=ACC)

    # fusion: self-attention concat
    _box(ax, 43, 20, 14, 9, "self-attention\nconcat[f_g,f_s]", "#FFFFFF", GREEN, GREEN, 7.4)
    _arrow(ax, (37, 38.0), (50, 29.2), ACC, 1.6, ms=12)      # semantics -> fusion
    _arrow(ax, (37, 16.2), (50, 19.8), ORANGE, 1.6, ms=12)   # geometry -> fusion
    ax.text(50, 17.2, "hybrid f_r*  (N×D)", ha="center", fontsize=6.8,
            color=GREEN, fontweight="bold")

    # NetVLAD aggregation -> modifier
    _box(ax, 43, 5, 14, 8, "NetVLAD\nK = 4", BLUE, BLUE, "white", 8)
    _arrow(ax, (50, 19.7), (50, 13.2), GREEN, 1.7, ms=12)
    ax.text(50, 3.2, "descriptor modifier F₃D", ha="center", fontsize=7.2,
            color=NAVY, fontweight="bold")

    fig.subplots_adjust(left=0.01, right=0.99, top=0.99, bottom=0.01)
    fig.savefig(path, dpi=210, facecolor="white"); plt.close(fig)
    return path


# backward-compat alias (assembler updated to build_hybrid)
build_topology = build_hybrid


if __name__ == "__main__":
    print(build_framework()); print(build_hybrid())
