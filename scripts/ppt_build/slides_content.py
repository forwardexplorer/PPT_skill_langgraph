"""GE-VPR content slides. Every slide registers its content blocks in a Tracker
and returns it so the assembler can assert no overlaps.

Content is drawn from: Shang et al., "Robust Global Localization for Urban
Autonomous Vehicles via 3D Geometric-Enhanced Visual Place Recognition,"
IEEE T-ITS, vol. 26, no. 11, 2025.

Geometry is inherited from the proven overlap-safe layout; only content and
figure references target GE-VPR.
"""
from pptx.util import Inches, Pt
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from . import theme as T
from .layout import add_rect, add_text, add_pic, set_bg, rgb, Tracker
from .components import title_band, footer, card, card_header, bullets, metric_chip

FIG = None  # set by assembler: dict of figure paths


def _new(prs, section, title, page, total):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide)
    tr = Tracker(f"p{page}:{title}")
    title_band(slide, tr, section, title)
    footer(slide, page, total)
    return slide, tr


# ==================== SECTION 1: RESEARCH BACKGROUND ====================
def bg_motivation(prs, page, total):
    slide, tr = _new(prs, "Background",
                     "Motivation: Reliable Global Localization for Urban AVs", page, total)
    # left: context card
    card(slide, tr, "ctx", T.MARGIN, 1.5, 6.0, 2.55, accent=T.PRIMARY)
    card_header(slide, T.MARGIN + 0.2, 1.62, 5.6, T.PRIMARY, "Application Context")
    bullets(slide, T.MARGIN + 0.28, 2.15, 5.55, 1.85, [
        ("Autonomous vehicles ", "need accurate, long-term global localization in complex urban traffic."),
        ("VPR detects loop closures ", "to re-localize and cancel accumulated tracking drift."),
        ("Purely vision-based: ", "cameras are low-cost and information-rich."),
    ], size=12.5, gap=7)
    # right: challenge card
    card(slide, tr, "chal", 6.85, 1.5, 5.95, 2.55, accent=T.RED)
    card_header(slide, 7.05, 1.62, 5.5, T.RED, "Core Challenges")
    bullets(slide, 7.13, 2.15, 5.5, 1.85, [
        ("GPS unreliable: ", "signals blocked / multipath in dense urban canyons."),
        ("VO / SLAM drift: ", "odometry error accumulates over long routes."),
        ("2D appearance is fragile: ", "viewpoint, illumination & weather changes."),
    ], size=12.5, gap=7, lead_color=T.RED)
    # bottom band: requirement metrics
    add_rect(slide, T.MARGIN, 4.35, 12.23, 2.4, fill=T.BAND_BG,
             shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    tr.add("band", T.MARGIN, 4.35, 12.23, 2.4)
    add_text(slide, T.MARGIN + 0.25, 4.5, 11.7, 0.4,
             [("Goal: robust, drift-free global localization from vision alone", 14, T.NAVY, True)])
    metric_chip(slide, 0.9, 5.05, 2.7, 1.5, "Vision-only", "no LiDAR needed", T.PRIMARY)
    metric_chip(slide, 3.85, 5.05, 2.7, 1.5, "GPS-free", "loop-closure re-loc.", T.TEAL)
    metric_chip(slide, 6.8, 5.05, 2.7, 1.5, "+5% R@1", "recall gain", T.GREEN)
    metric_chip(slide, 9.75, 5.05, 2.7, 1.5, "Robust", "vs. appearance change", T.ORANGE)
    return slide, tr


def bg_related(prs, page, total):
    slide, tr = _new(prs, "Background", "Related Work & Research Gap", page, total)
    cols = [
        ("2D Visual PR", T.PRIMARY, [
            "Handcrafted (SIFT/ORB) → NetVLAD, MixVPR",
            "Foundation models: CLIP, DINOv2",
            "Fragile to viewpoint / weather change",
        ]),
        ("3D Point-cloud PR", T.CYAN, [
            "Stable geometry, view-invariant",
            "LCDNet, PointNet++ on LiDAR clouds",
            "Needs costly sensors; lacks semantics",
        ]),
        ("Multi-modal 2D-3D", T.ORANGE, [
            "AdaFusion, SfM+MLP (Oertel et al.)",
            "Combine appearance + geometry",
            "Naive concat: modules stay isolated",
        ]),
    ]
    x = T.MARGIN; w = 3.94; gap = 0.22
    for i, (name, col, items) in enumerate(cols):
        cx = x + i * (w + gap)
        card(slide, tr, f"c{i}", cx, 1.5, w, 2.85, accent=col)
        card_header(slide, cx + 0.18, 1.62, w - 0.3, col, name)
        bullets(slide, cx + 0.26, 2.2, w - 0.42, 2.0,
                [it for it in items], size=11.6, gap=7, lead_color=col)
    # gap statement
    add_rect(slide, T.MARGIN, 4.6, 12.23, 2.15, fill=T.NAVY,
             shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    tr.add("gap", T.MARGIN, 4.6, 12.23, 2.15)
    add_text(slide, T.MARGIN + 0.3, 4.75, 11.6, 0.45,
             [("⚠  Research Gap", 15, "8FE3F0", True)])
    add_text(slide, T.MARGIN + 0.3, 5.22, 11.6, 1.4, [
        [("Existing methods either rely on expensive LiDAR, or ", 13, "E6EEFB", False),
         ("fuse 2D & 3D too weakly", 13, "FFFFFF", True),
         (" — simple descriptor concatenation lets low-quality 3D degrade strong 2D features.", 13, "E6EEFB", False)],
        [("Our idea: use SLAM point clouds and a ", 13, "E6EEFB", False),
         ("hybrid 2D-3D descriptor modifier", 13, "8FE3F0", True),
         (" to fine-tune — not replace — the 2D descriptor.", 13, "E6EEFB", False)],
    ], line_spacing=1.14, space_after=8)
    return slide, tr


# ============ SECTION 2: SYSTEM MODEL & PROBLEM FORMULATION ============
def sys_scene(prs, page, total):
    slide, tr = _new(prs, "System Model",
                     "System Model: Purely-Vision Global Localization Pipeline", page, total)
    # the wide schematic
    iw, ih = 12.23, 4.5
    ix = T.MARGIN
    iy = 1.5
    add_pic(slide, FIG["scene"], ix, iy, iw, ih)
    tr.add("scene", ix, iy, iw, ih)
    # caption strip
    add_rect(slide, T.MARGIN, 6.12, 12.23, 0.72, fill=T.BAND_BG,
             shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    tr.add("cap", T.MARGIN, 6.12, 12.23, 0.72)
    add_text(slide, T.MARGIN + 0.25, 6.12, 11.7, 0.72, [
        [("Scheme: ", 12.5, T.PRIMARY, True),
         ("the ego-camera image stream feeds a 2D VPR backbone and a dense-SLAM "
          "front-end; 2D appearance and stable 3D geometry are fused into a GE global "
          "descriptor, matched against the map to re-localize the vehicle and cancel drift.",
          12.0, T.GREY_TX, False)],
    ], anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.04)
    return slide, tr


def sys_formulation(prs, page, total):
    slide, tr = _new(prs, "System Model",
                     "Problem Formulation: Point-Cloud Generation & VPR Objective", page, total)
    # left: 3D point-cloud generation
    card(slide, tr, "map", T.MARGIN, 1.5, 6.0, 5.25, accent=T.PRIMARY)
    card_header(slide, T.MARGIN + 0.2, 1.62, 5.6, T.PRIMARY, "3D-RGB Point Cloud from SLAM")
    add_rect(slide, T.MARGIN + 0.3, 2.18, 5.4, 0.95, fill=T.BAND_BG,
             shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(slide, T.MARGIN + 0.3, 2.18, 5.4, 0.95,
             [[("[Xᵢ Yᵢ Zᵢ]ᵀ = (1/Z_inv)·K⁻¹·[uᵢ vᵢ 1]ᵀ", 15, T.NAVY, True)]],
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    bullets(slide, T.MARGIN + 0.3, 3.3, 5.4, 3.3, [
        ("Inverse-depth back-projection: ", "each pixel → a 3D point, no extra sensor."),
        ("6-D points  P ∈ ℝ^{J×6}: ", "geometry (X,Y,Z) + color (R,G,B)."),
        ("Range filtering: ", "removes sky / distant outliers with large deviation."),
        ("Zero overhead: ", "reuses the SLAM mapping intermediate data."),
    ], size=12, gap=9)
    # right: VPR objective
    card(slide, tr, "pose", 6.85, 1.5, 5.95, 5.25, accent=T.TEAL)
    card_header(slide, 7.05, 1.62, 5.5, T.TEAL, "VPR & Metric-Learning Objective")
    add_text(slide, 7.13, 2.15, 5.5, 1.7, [
        [("Global descriptor & retrieval:", 12.5, T.NAVY, True)],
        [("f(F_g) ∈ ℝ⁴⁰⁹⁶ ,   F_g = [F₂D ; F₃D]", 14, T.PRIMARY, True)],
        [("Loop closure = nearest descriptor by cosine distance", 11.5, T.GREY_TX, False)],
        [("Cᵢₖ = 1 − (Dᵢ·Dₖ) / (‖Dᵢ‖‖Dₖ‖)", 13, T.NAVY, True)],
    ], line_spacing=1.14, space_after=5)
    add_rect(slide, 7.13, 4.28, 5.5, 0.02, fill=T.CARD_LN)
    add_text(slide, 7.13, 4.4, 5.5, 2.2, [
        [("Multi-Similarity (MS) metric loss:", 12.5, T.NAVY, True)],
        [("pull positives together, push negatives apart", 11.5, T.TEAL, True)],
        [("Positives within τ_pos = 10 m ; negatives beyond τ_neg = 25 m; "
          "R@N measures whether a true loop is found in the top-N retrievals.",
          11.5, T.GREY_TX, False)],
    ], line_spacing=1.14, space_after=6)
    return slide, tr


# ================= SECTION 3: METHOD & ALGORITHM =================
def method_framework(prs, page, total):
    slide, tr = _new(prs, "Method", "Overall Architecture: Two-Branch GE-VPR", page, total)
    iw, ih = 12.23, 4.35
    add_pic(slide, FIG["framework"], T.MARGIN, 1.5, iw, ih)
    tr.add("fw", T.MARGIN, 1.5, iw, ih)
    # takeaway band
    y = 6.05
    add_rect(slide, T.MARGIN, y, 12.23, 0.85, fill=T.BAND_BG,
             shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    tr.add("tk", T.MARGIN, y, 12.23, 0.85)
    add_text(slide, T.MARGIN + 0.25, y, 11.7, 0.85, [
        [("2D branch: ", 12, T.PRIMARY, True),
         ("DINOv2 + adapter + GeM → raw descriptor.   ", 12, T.GREY_TX, False),
         ("3D branch: ", 12, T.ORANGE, True),
         ("hybrid VSA modifier fine-tunes it; PCA fuses both into the GE global descriptor.",
          12, T.GREY_TX, False)],
    ], anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.05)
    return slide, tr


def method_features(prs, page, total):
    slide, tr = _new(prs, "Method", "Hybrid 2D-3D Structural Feature Extraction", page, total)
    # left text
    card(slide, tr, "txt", T.MARGIN, 1.5, 5.7, 5.25, accent=T.ORANGE)
    card_header(slide, T.MARGIN + 0.2, 1.62, 5.3, T.ORANGE, "Geometry ⊕ Semantics")
    bullets(slide, T.MARGIN + 0.28, 2.18, 5.25, 4.4, [
        ("Voxel sparse-conv: ", "captures stable static-structure geometry (BEV pyramid)."),
        ("FPS keypoints (N=256): ", "sampled uniformly, mapped into voxel + 2D maps."),
        ("VSA aggregation: ", "f_kp = [f_pv, f_raw, f_bev] per keypoint."),
        ("2D semantics (Ds=128): ", "bilinear-sampled from the DINOv2 feature map."),
        ("Self-attention fusion: ", "focuses on buildings/landmarks, ignores dynamics."),
        ("Distinguishes scenes ", "that are geometrically alike but semantically distinct."),
    ], size=12, gap=8, lead_color=T.ORANGE)
    # right diagram
    add_pic(slide, FIG["hybrid"], 6.65, 1.7, 6.15, 4.1)
    tr.add("hyb", 6.65, 1.7, 6.15, 4.1)
    add_text(slide, 6.65, 5.9, 6.15, 0.85, [
        [("Fig. ", 11.5, T.PRIMARY, True),
         ("Keypoint geometry and 2D semantics are fused by self-attention, then "
          "aggregated by a highly-compact NetVLAD (K=4) into the descriptor modifier.",
          11.5, T.GREY_TX, False)],
    ], line_spacing=1.05)
    return slide, tr


def method_algorithm(prs, page, total):
    slide, tr = _new(prs, "Method", "Descriptor Refinement & Geometric-Enhanced Descriptor", page, total)
    # left: modifier
    card(slide, tr, "dk", T.MARGIN, 1.5, 6.0, 5.25, accent=T.PRIMARY)
    card_header(slide, T.MARGIN + 0.2, 1.62, 5.6, T.PRIMARY, "① Hybrid Descriptor Modifier")
    add_text(slide, T.MARGIN + 0.3, 2.12, 5.4, 1.35, [
        [("Fuse at the feature level, not descriptor level:", 12, T.NAVY, True)],
        [("f_r*ᵢ = self-attn( concat[ f_gᵢ , f_sᵢ ] )", 13, T.PRIMARY, True)],
        [("Highly aggregate with NetVLAD, K = 4 ≪ 64", 12, T.NAVY, True)],
    ], line_spacing=1.16, space_after=5)
    add_rect(slide, T.MARGIN + 0.3, 3.62, 5.4, 0.02, fill=T.CARD_LN)
    bullets(slide, T.MARGIN + 0.3, 3.75, 5.4, 2.9, [
        ("Compact by design: ", "K≪64 keeps only the most helpful 3D structure."),
        ("Fine-tune, not overwrite: ", "modifier adjusts the strong raw 2D descriptor."),
        ("Avoids imbalance: ", "no equal-weight concat that degrades 2D quality."),
    ], size=12, gap=9)
    # right: GE global descriptor
    card(slide, tr, "mle", 6.85, 1.5, 5.95, 5.25, accent=T.TEAL)
    card_header(slide, 7.05, 1.62, 5.5, T.TEAL, "② GE Global Descriptor")
    add_text(slide, 7.13, 2.12, 5.5, 1.5, [
        [("Concatenate raw 2D and refined 3D encodings:", 12, T.GREY_TX, False)],
        [("F_g = [ F₂D (14×D) ; F₃D (K×D) ]", 13, T.NAVY, True)],
        [("Reduce with PCA → f(F_g) ∈ ℝ⁴⁰⁹⁶", 13, T.TEAL, True)],
    ], line_spacing=1.16, space_after=5)
    add_rect(slide, 7.13, 3.75, 5.5, 0.02, fill=T.CARD_LN)
    bullets(slide, 7.13, 3.88, 5.5, 2.8, [
        ("PCA over MLP: ", "auto-balances 2D/3D, avoids overfitting confusion."),
        ("Trained by MS loss: ", "DINOv2 ViT-B/14 frozen; only adapters learned."),
        ("Result: ", "stable 3D geometry supplements rich 2D appearance."),
    ], size=12, gap=9, lead_color=T.TEAL)
    return slide, tr


# ================= SECTION 4: SIMULATION & RESULTS =================
def sim_settings(prs, page, total):
    slide, tr = _new(prs, "Results", "Simulation Settings: Urban Driving Datasets", page, total)
    # left: setup table-like card
    card(slide, tr, "set", T.MARGIN, 1.5, 6.0, 5.25, accent=T.PRIMARY)
    card_header(slide, T.MARGIN + 0.2, 1.62, 5.6, T.PRIMARY, "Experimental Setup")
    rows = [
        ("Datasets", "Oxford RobotCar + Virtual KITTI 2"),
        ("Conditions", "day/night, snow, fog, rain, viewpoint"),
        ("Keyframes", "DROID-SLAM selected, first 2.5 km"),
        ("Backbone", "DINOv2 ViT-B/14, D = 768"),
        ("Hybrid dims", "Dg=640, Ds=128, N=256, K=4"),
        ("Descriptor", "G = 4096  (after PCA)"),
        ("Hardware", "RTX-4090D · Adam · 50 epochs"),
    ]
    y = 2.2
    for i, (k, v) in enumerate(rows):
        fillc = "FFFFFF" if i % 2 else T.BAND_BG
        add_rect(slide, T.MARGIN + 0.25, y, 5.5, 0.56, fill=fillc,
                 shape=MSO_SHAPE.ROUNDED_RECTANGLE)
        add_text(slide, T.MARGIN + 0.4, y, 2.15, 0.56, [(k, 11.5, T.NAVY, True)],
                 anchor=MSO_ANCHOR.MIDDLE)
        add_text(slide, T.MARGIN + 2.45, y, 3.25, 0.56, [(v, 11, T.GREY_TX, False)],
                 anchor=MSO_ANCHOR.MIDDLE)
        y += 0.63
    # right: comparison methods + protocol
    card(slide, tr, "cmp", 6.85, 1.5, 5.95, 5.25, accent=T.ORANGE)
    card_header(slide, 7.05, 1.62, 5.5, T.ORANGE, "Compared Methods & Protocol")
    bullets(slide, 7.13, 2.2, 5.55, 2.6, [
        ("2D SOTA: ", "NetVLAD, EigenPlaces, MixVPR, CricaVPR."),
        ("3D / fusion: ", "LCDNet (pure 3D), AdaFusion (2D-3D)."),
        ("Tests: ", "intra-dataset (Oxford) + cross-dataset (vKITTI2)."),
        ("Ablation: ", "2D-only, 3D-only, naive concat, hybrid GE."),
    ], size=12, gap=8, lead_color=T.ORANGE)
    add_rect(slide, 7.13, 5.05, 5.5, 1.55, fill=T.NAVY,
             shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(slide, 7.33, 5.18, 5.1, 1.35, [
        [("Metrics", 13, "8FE3F0", True)],
        [("Recall@N (R@1/R@5) · recall @100% precision (Rp100) · "
          "Absolute Trajectory Error (ATE) for long-term localization.",
          12, "E6EEFB", False)],
    ], line_spacing=1.16, space_after=4)
    return slide, tr


def sim_recognition(prs, page, total):
    slide, tr = _new(prs, "Results", "Results I — Ablation: Complementary 2D-3D Fusion", page, total)
    add_pic(slide, FIG["ablation"], T.MARGIN, 1.55, 6.35, 4.0)
    tr.add("abl", T.MARGIN, 1.55, 6.35, 4.0)
    add_text(slide, T.MARGIN, 5.62, 6.35, 1.1, [
        [("Fig. ", 11, T.PRIMARY, True),
         ("R@1 by fusion strategy. Naive 2D⊕3D concatenation collapses at epoch 1; "
          "the hybrid GE modifier best exceeds the 2D baseline.", 11, T.GREY_TX, False)],
    ], line_spacing=1.05)
    # right analysis
    card(slide, tr, "an", 7.35, 1.55, 5.45, 5.2, accent=T.GREEN)
    card_header(slide, 7.53, 1.67, 5.1, T.GREEN, "Key Findings")
    bullets(slide, 7.6, 2.22, 5.15, 2.8, [
        ("Complementary: ", "2D & 3D features each add value; fusion is best."),
        ("Naive concat fails: ", "equal-weight 2D+3D collapses training at epoch 1."),
        ("Hybrid GE wins: ", "modifier fine-tunes without degrading 2D strength."),
    ], size=12, gap=9, lead_color=T.GREEN)
    add_rect(slide, 7.6, 5.05, 5.15, 0.02, fill=T.CARD_LN)
    metric_chip(slide, 7.6, 5.25, 2.45, 1.35, "52.7%", "hybrid GE R@1", T.PRIMARY)
    metric_chip(slide, 10.25, 5.25, 2.45, 1.35, "+5.3", "over 2D baseline", T.GREEN)
    return slide, tr


def sim_metric(prs, page, total):
    slide, tr = _new(prs, "Results", "Results II — Recall Gains, Robustness & Trajectory Accuracy", page, total)
    # recall top-left
    add_pic(slide, FIG["recall"], T.MARGIN, 1.5, 5.75, 3.45)
    tr.add("rec", T.MARGIN, 1.5, 5.75, 3.45)
    add_text(slide, T.MARGIN, 4.98, 5.75, 0.5,
             [[("R@1 vs SOTA — GE-VPR leads under env. & viewpoint variation.",
                10.5, T.GREY_TX, False)]], line_spacing=1.0)
    # ate + degrade bottom side-by-side
    add_pic(slide, FIG["ate"], T.MARGIN, 5.5, 3.0, 1.4)
    tr.add("ate", T.MARGIN, 5.5, 3.0, 1.4)
    add_pic(slide, FIG["degrade"], 3.75, 5.5, 3.0, 1.4)
    tr.add("deg", 3.75, 5.5, 3.0, 1.4)
    # right analysis
    card(slide, tr, "an", 7.05, 1.5, 5.75, 5.25, accent=T.TEAL)
    card_header(slide, 7.23, 1.62, 5.4, T.TEAL, "Findings & Robustness")
    bullets(slide, 7.3, 2.18, 5.4, 2.8, [
        ("Recall gain: ", "+5% R@1 overall, +7% vs CricaVPR under env. change."),
        ("Cross-dataset: ", "strong generalization Oxford → Virtual KITTI 2."),
        ("Degradation-robust: ", "R@1 52.7→50.5% even losing 80% of points."),
        ("Drift cancelled: ", "ATE 367.5 m (odometry) → 6.5 m (GE-VPR)."),
    ], size=12, gap=8, lead_color=T.TEAL)
    add_rect(slide, 7.3, 5.05, 5.4, 0.02, fill=T.CARD_LN)
    metric_chip(slide, 7.3, 5.25, 1.72, 1.35, "6.5 m", "final ATE", T.PRIMARY)
    metric_chip(slide, 9.14, 5.25, 1.72, 1.35, ">Rp100", "fewer false loops", T.GREEN)
    metric_chip(slide, 10.98, 5.25, 1.72, 1.35, "56×", "less drift", T.ORANGE)
    return slide, tr


def conclusion(prs, page, total):
    slide, tr = _new(prs, "Conclusion", "Conclusion & Future Work", page, total)
    card(slide, tr, "cn", T.MARGIN, 1.5, 7.5, 5.25, accent=T.PRIMARY)
    card_header(slide, T.MARGIN + 0.2, 1.62, 7.1, T.PRIMARY, "Contributions")
    bullets(slide, T.MARGIN + 0.28, 2.2, 7.1, 3.0, [
        ("GE-VPR framework: ", "purely vision-based, fuses rich 2D appearance with "
         "stable 3D point-cloud geometry for robust global localization."),
        ("Hybrid 2D-3D network: ", "VSA augments 3D structure with 2D semantics "
         "for reliable recognition in dynamic urban traffic."),
        ("Descriptor fine-tuning: ", "a highly-aggregated modifier boosts 3D awareness "
         "of conventional 2D VPR baselines — plug-and-play."),
    ], size=12.5, gap=10)
    add_rect(slide, T.MARGIN + 0.28, 5.25, 7.1, 1.3, fill=T.BAND_BG,
             shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(slide, T.MARGIN + 0.45, 5.38, 6.8, 1.05, [
        [("Outcome: ", 12.5, T.PRIMARY, True),
         (">5% R@1 improvement and long-term ATE cut from 367.5 m to 6.5 m, "
          "outperforming state-of-the-art visual localization methods.", 12.5, T.GREY_TX, False)],
    ], line_spacing=1.12)
    # right future work
    card(slide, tr, "fut", 8.35, 1.5, 4.45, 5.25, accent=T.ORANGE)
    card_header(slide, 8.53, 1.62, 4.1, T.ORANGE, "Future Work")
    bullets(slide, 8.6, 2.2, 4.05, 4.3, [
        ("2D-3D foundation models ", "for stronger joint perception."),
        ("Bi-directional matching ", "reverse loop closure under 180° views."),
        ("Full SLAM integration ", "GE-VPR inside dense semantic VO."),
        ("Next-gen AV safety ", "robust re-localization at city scale."),
    ], size=12.5, gap=11, lead_color=T.ORANGE)
    return slide, tr
