"""Assemble the full deck, then assert no content blocks overlap."""
import os
from pptx import Presentation
from pptx.util import Inches
from . import theme as T
from . import slides_content as SC
from . import slides_special as SS
from .fig_scene import build_scene
from .fig_method import build_framework, build_topology
from .fig_results import (build_accuracy, build_cdf, build_error_bar,
                          build_time_pie)

OUT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..",
                                       "outputs"))


def render_all_figs():
    return {
        "scene": build_scene(),
        "framework": build_framework(),
        "topology": build_topology(),
        "acc": build_accuracy(),
        "cdf": build_cdf(),
        "err": build_error_bar(),
        "pie": build_time_pie(),
    }


def build(output_name="A_visual_localization"):
    figs = render_all_figs()
    SC.FIG = figs

    prs = Presentation()
    prs.slide_width = Inches(T.SW)
    prs.slide_height = Inches(T.SH)

    trackers = []

    def blank():
        return prs.slides.add_slide(prs.slide_layouts[6])

    TOTAL = 18
    # 1 cover
    SS.cover(blank())
    # 2 outline
    SS.toc(blank())
    # 3 divider 1
    SS.divider(blank(), 1, "研究背景", "Research Background")
    # 4-5 background
    trackers.append(SC.bg_motivation(prs, 4, TOTAL)[1])
    trackers.append(SC.bg_related(prs, 5, TOTAL)[1])
    # 6 divider 2
    SS.divider(blank(), 2, "系统模型", "System Model & Problem Formulation")
    # 7-8 system model
    trackers.append(SC.sys_scene(prs, 7, TOTAL)[1])
    trackers.append(SC.sys_formulation(prs, 8, TOTAL)[1])
    # 9 divider 3
    SS.divider(blank(), 3, "研究方法", "Method & Algorithm")
    # 10-12 method
    trackers.append(SC.method_framework(prs, 10, TOTAL)[1])
    trackers.append(SC.method_features(prs, 11, TOTAL)[1])
    trackers.append(SC.method_algorithm(prs, 12, TOTAL)[1])
    # 13 divider 4
    SS.divider(blank(), 4, "仿真结果", "Simulation & Results")
    # 14-16 results
    trackers.append(SC.sim_settings(prs, 14, TOTAL)[1])
    trackers.append(SC.sim_recognition(prs, 15, TOTAL)[1])
    trackers.append(SC.sim_metric(prs, 16, TOTAL)[1])
    # 17 conclusion
    trackers.append(SC.conclusion(prs, 17, TOTAL)[1])
    # 18 closing
    SS.closing(blank())

    # ---- overlap verification ----
    all_bad = []
    for tr in trackers:
        all_bad.extend(tr.check())
    if all_bad:
        print("OVERLAP DETECTED:")
        for b in all_bad:
            print("  ", b)
        raise SystemExit("Aborting: overlapping content blocks found.")
    print(f"Overlap check passed for {len(trackers)} content slides.")

    path = os.path.join(OUT_DIR, f"{output_name}.pptx")
    prs.save(path)
    print("Saved:", path)
    return path


if __name__ == "__main__":
    build()
