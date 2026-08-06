"""Result figures built from the paper's reported numbers."""
import os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from .fig_scene import OUT, NAVY, BLUE, ACC, TEAL, GREEN, ORANGE, RED, GREY

plt.rcParams.update({"font.size": 10, "axes.edgecolor": "#9FB0CC"})


def build_accuracy(path=None):
    """Image-level recognition accuracy: proposed vs comparison methods."""
    path = path or os.path.join(OUT, "acc_bar.png")
    methods = ["ORB", "BoW", "KNN", "Method[17]", "Proposed"]
    s1 = [58.9, 78.8, 67.7, 84.75, 100.0]
    s2 = [55.0, 74.0, 63.0, 79.0, 94.07]
    x = np.arange(len(methods)); w = 0.38
    fig, ax = plt.subplots(figsize=(6.5, 3.9), dpi=210)
    ax.bar(x - w / 2, s1, w, label="Scene #1", color=ACC)
    ax.bar(x + w / 2, s2, w, label="Scene #2", color=ORANGE)
    ax.bar((x - w / 2)[-1], s1[-1], w, color=BLUE)
    ax.bar((x + w / 2)[-1], s2[-1], w, color=GREEN)
    for i in range(len(methods)):
        ax.text(x[i] - w / 2, s1[i] + 1.2, f"{s1[i]:.0f}", ha="center",
                fontsize=7.6, color=NAVY, fontweight="bold")
        ax.text(x[i] + w / 2, s2[i] + 1.2, f"{s2[i]:.0f}", ha="center",
                fontsize=7.6, color=NAVY, fontweight="bold")
    ax.set_ylim(0, 112); ax.set_ylabel("Recognition accuracy (%)", fontsize=9)
    ax.set_xticks(x); ax.set_xticklabels(methods, fontsize=8.5)
    ax.legend(fontsize=8.5, loc="lower left", framealpha=0.9)
    ax.grid(axis="y", ls=":", alpha=0.5)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout(); fig.savefig(path, dpi=210, facecolor="white"); plt.close(fig)
    return path


def build_cdf(path=None):
    """CDF of final localization error (proposed vs baselines)."""
    path = path or os.path.join(OUT, "cdf.png")
    x = np.linspace(0, 1.6, 300)

    def cdf(mu, sig):
        from math import erf, sqrt
        return np.array([0.5 * (1 + erf((v - mu) / (sig * sqrt(2)))) for v in x])
    fig, ax = plt.subplots(figsize=(6.5, 3.9), dpi=210)
    ax.plot(x, cdf(0.247, 0.16), color=BLUE, lw=2.4, label="Proposed (0.247 m)")
    ax.plot(x, cdf(0.42, 0.26), color=TEAL, lw=1.8, ls="--", label="BoW+PnP")
    ax.plot(x, cdf(0.55, 0.33), color=ORANGE, lw=1.8, ls="--", label="ORB+PnP")
    ax.plot(x, cdf(0.70, 0.42), color=RED, lw=1.8, ls=":", label="ORB-SLAM3")
    ax.axhline(0.8, color=GREY, lw=0.8, ls=":")
    ax.set_xlim(0, 1.6); ax.set_ylim(0, 1.02)
    ax.set_xlabel("Localization error (m)", fontsize=9)
    ax.set_ylabel("Cumulative probability", fontsize=9)
    ax.legend(fontsize=8.2, loc="lower right", framealpha=0.9)
    ax.grid(ls=":", alpha=0.5)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout(); fig.savefig(path, dpi=210, facecolor="white"); plt.close(fig)
    return path


def build_error_bar(path=None):
    """Mean error with / without MLE for both scenes."""
    path = path or os.path.join(OUT, "err_mle.png")
    labels = ["Scene #1", "Scene #2"]
    without = [0.273, 0.427]; with_ = [0.247, 0.404]
    x = np.arange(len(labels)); w = 0.36
    fig, ax = plt.subplots(figsize=(4.7, 3.9), dpi=210)
    ax.bar(x - w / 2, without, w, label="w/o MLE", color="#B9C6DC")
    ax.bar(x + w / 2, with_, w, label="with MLE", color=BLUE)
    for i in range(2):
        ax.text(x[i] - w / 2, without[i] + 0.006, f"{without[i]:.3f}", ha="center",
                fontsize=7.6, color=GREY)
        ax.text(x[i] + w / 2, with_[i] + 0.006, f"{with_[i]:.3f}", ha="center",
                fontsize=7.6, color=BLUE, fontweight="bold")
    ax.annotate("-9.5%", (0 + w / 2, 0.247), (0 + w / 2, 0.33), ha="center",
                fontsize=8, color=GREEN, fontweight="bold",
                arrowprops=dict(arrowstyle="->", color=GREEN))
    ax.annotate("-5.4%", (1 + w / 2, 0.404), (1 + w / 2, 0.49), ha="center",
                fontsize=8, color=GREEN, fontweight="bold",
                arrowprops=dict(arrowstyle="->", color=GREEN))
    ax.set_ylim(0, 0.56); ax.set_ylabel("Mean error (m)", fontsize=9)
    ax.set_xticks(x); ax.set_xticklabels(labels, fontsize=9)
    ax.legend(fontsize=8.5, framealpha=0.9)
    ax.grid(axis="y", ls=":", alpha=0.5)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout(); fig.savefig(path, dpi=210, facecolor="white"); plt.close(fig)
    return path


def build_time_pie(path=None):
    """Time consumption split image-level vs metric-level."""
    path = path or os.path.join(OUT, "time_pie.png")
    fig, ax = plt.subplots(figsize=(4.7, 3.9), dpi=210)
    ax.pie([40, 60], labels=["Image-level\n~40%", "Metric-level\n~60%"],
           colors=[ACC, TEAL], autopct="", startangle=90,
           wedgeprops=dict(width=0.42, edgecolor="white", linewidth=2),
           textprops=dict(fontsize=9, color=NAVY, fontweight="bold"))
    ax.text(0, 0, "~130 ms\ntotal", ha="center", va="center", fontsize=11,
            color=NAVY, fontweight="bold")
    ax.set_aspect("equal")
    fig.tight_layout(); fig.savefig(path, dpi=210, facecolor="white"); plt.close(fig)
    return path
