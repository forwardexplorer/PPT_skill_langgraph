"""Content slides. Every slide registers its content blocks in a Tracker and
returns it so the assembler can assert no overlaps."""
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


# ================= SECTION 1: RESEARCH BACKGROUND =================
def bg_motivation(prs, page, total):
    slide, tr = _new(prs, "Background", "Motivation: Why Localization in Underground Parking Lots", page, total)
    # left: context card
    card(slide, tr, "ctx", T.MARGIN, 1.5, 6.0, 2.55, accent=T.PRIMARY)
    card_header(slide, T.MARGIN + 0.2, 1.62, 5.6, T.PRIMARY, "Application Context")
    bullets(slide, T.MARGIN + 0.28, 2.15, 5.55, 1.85, [
        ("Intelligent Vehicles (IVs) ", "need accurate, reliable self-localization for full-scenario deployment."),
        ("Underground parking lots ", "are key transport infrastructure in dense urban areas."),
        ("Downstream tasks: ", "reverse vehicle search, automatic parking, navigation."),
    ], size=12.5, gap=7)
    # right: challenge card
    card(slide, tr, "chal", 6.85, 1.5, 5.95, 2.55, accent=T.RED)
    card_header(slide, 7.05, 1.62, 5.5, T.RED, "Core Challenges")
    bullets(slide, 7.13, 2.15, 5.5, 1.85, [
        ("GPS / INS denied: ", "satellite signals shielded underground."),
        ("Repetitive scenes: ", "similar pillars & lanes confuse recognition."),
        ("Monotonous texture: ", "too few stable handcrafted features."),
    ], size=12.5, gap=7, lead_color=T.RED)
    # bottom band: requirement metrics
    add_rect(slide, T.MARGIN, 4.35, 12.23, 2.4, fill=T.BAND_BG,
             shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    tr.add("band", T.MARGIN, 4.35, 12.23, 2.4)
    add_text(slide, T.MARGIN + 0.25, 4.5, 11.7, 0.4,
             [("Target: a low-cost, accurate and reliable vision-based solution", 14, T.NAVY, True)])
    metric_chip(slide, 0.9, 5.05, 2.7, 1.5, "Vision", "low-cost sensor", T.PRIMARY)
    metric_chip(slide, 3.85, 5.05, 2.7, 1.5, "GPS-free", "no satellite reliance", T.TEAL)
    metric_chip(slide, 6.8, 5.05, 2.7, 1.5, "Sub-metre", "lane-level accuracy", T.GREEN)
    metric_chip(slide, 9.75, 5.05, 2.7, 1.5, "Robust", "vs. repetitive scenes", T.ORANGE)
    return slide, tr


def bg_related(prs, page, total):
    slide, tr = _new(prs, "Background", "Related Work & Research Gap", page, total)
    cols = [
        ("Wireless sensors", T.CYAN, [
            "WiFi fingerprint / UWB, trilateration",
            "WiFi error ≈ 4.5 m — not lane-level",
        ]),
        ("Measurement sensors", T.ORANGE, [
            "LiDAR / IMU, progressive algorithms",
            "Error accumulates: >2.5 m per 700 m",
        ]),
        ("Vision-based", T.PRIMARY, [
            "SLAM & map-aided; rich, low-cost info",
            "Monotonous scenes break feature tracking",
        ]),
    ]
    x = T.MARGIN; w = 3.94; gap = 0.22
    for i, (name, col, items) in enumerate(cols):
        cx = x + i * (w + gap)
        card(slide, tr, f"c{i}", cx, 1.5, w, 2.75, accent=col)
        card_header(slide, cx + 0.18, 1.62, w - 0.3, col, name)
        bullets(slide, cx + 0.26, 2.2, w - 0.42, 1.95,
                [it for it in items], size=11.8, gap=8, lead_color=col)
    # gap statement
    add_rect(slide, T.MARGIN, 4.55, 12.23, 2.2, fill=T.NAVY,
             shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    tr.add("gap", T.MARGIN, 4.55, 12.23, 2.2)
    add_text(slide, T.MARGIN + 0.3, 4.72, 11.6, 0.45,
             [("⚠  Research Gap", 15, "8FE3F0", True)])
    add_text(slide, T.MARGIN + 0.3, 5.2, 11.6, 1.45, [
        [("Existing semantic methods extract features per region but ", 13, "E6EEFB", False),
         ("ignore the topological relationship between semantics", 13, "FFFFFF", True),
         (" — different scenes with the same semantics cannot be told apart.", 13, "E6EEFB", False)],
        [("Our idea: introduce ", 13, "E6EEFB", False),
         ("semantic topology", 13, "8FE3F0", True),
         (" into both scene recognition and metric computation.", 13, "E6EEFB", False)],
    ], line_spacing=1.15, space_after=8)
    return slide, tr


# ============ SECTION 2: SYSTEM MODEL & PROBLEM FORMULATION ============
def sys_scene(prs, page, total):
    slide, tr = _new(prs, "System Model",
                     "Scene Schematic: Offline Mapping — Online Localization", page, total)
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
         ("gridded sampling sites build an offline scene map (H,L,C,S,O); "
          "the onboard camera's query image is localized online against the map — "
          "no GPS, purely visual.", 12.5, T.GREY_TX, False)],
    ], anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.05)
    return slide, tr


def sys_formulation(prs, page, total):
    slide, tr = _new(prs, "System Model",
                     "Problem Formulation: Mapping Data & Pose Estimation", page, total)
    # left: mapping data model
    card(slide, tr, "map", T.MARGIN, 1.5, 6.0, 5.25, accent=T.PRIMARY)
    card_header(slide, T.MARGIN + 0.2, 1.62, 5.6, T.PRIMARY, "Mapping Data Model  Ω")
    add_rect(slide, T.MARGIN + 0.3, 2.18, 5.4, 0.85, fill=T.BAND_BG,
             shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(slide, T.MARGIN + 0.3, 2.18, 5.4, 0.85,
             [[("Ω = F ( H, L, C, S, O )", 20, T.NAVY, True)]],
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    bullets(slide, T.MARGIN + 0.3, 3.2, 5.4, 3.4, [
        ("H — Holistic feature: ", "improved BEBLID gray-scale descriptor."),
        ("L — Local feature: ", "SIFT keypoints for correspondence."),
        ("C — Convolutional feature: ", "YOLOv5 SPPF, 1024×20×20 tensor."),
        ("S — Semantic topology: ", "u/v projection matrix of semantics."),
        ("O — 3D information: ", "Colmap 3D points + semantic centroids."),
    ], size=12, gap=8)
    # right: pose estimation
    card(slide, tr, "pose", 6.85, 1.5, 5.95, 5.25, accent=T.TEAL)
    card_header(slide, 7.05, 1.62, 5.5, T.TEAL, "Pose Estimation Objective")
    add_text(slide, 7.13, 2.15, 5.5, 1.7, [
        [("Camera projection (PnP):", 12.5, T.NAVY, True)],
        [("ψ₁ᵢ = K·[R,t]·ψ₂ᵢ", 16, T.PRIMARY, True)],
        [("ψ₁ᵢ : local feature-point geometric constraints", 11.5, T.GREY_TX, False)],
        [("ψ₂ᵢ : semantic-topology constraints", 11.5, T.GREY_TX, False)],
    ], line_spacing=1.12, space_after=5)
    add_rect(slide, 7.13, 4.0, 5.5, 0.02, fill=T.CARD_LN)
    add_text(slide, 7.13, 4.12, 5.5, 2.5, [
        [("Maximum Likelihood Estimation:", 12.5, T.NAVY, True)],
        [("[R̂,t] = arg max ∏ P(ψ₁ᵢ | ψ₂ᵢ)", 15, T.TEAL, True)],
        [("⇒  arg min Σ eᵢ² / 2σ²   with  eᵢ = ψ₁ᵢ − K[R,t]ψ₂ᵢ", 12.5, T.PRIMARY, True)],
        [("Fuses feature-point pairs with semantic topology to refine [R,t]; "
          "the 2D vehicle position follows from a ground projection matrix.",
          12, T.GREY_TX, False)],
    ], line_spacing=1.14, space_after=6)
    return slide, tr


# ================= SECTION 3: METHOD & ALGORITHM =================
def method_framework(prs, page, total):
    slide, tr = _new(prs, "Method", "Overall Framework: Two-Stage Coarse-to-Fine Pipeline", page, total)
    iw, ih = 12.23, 4.35
    add_pic(slide, FIG["framework"], T.MARGIN, 1.5, iw, ih)
    tr.add("fw", T.MARGIN, 1.5, iw, ih)
    # three takeaway chips
    y = 6.05
    add_rect(slide, T.MARGIN, y, 12.23, 0.85, fill=T.BAND_BG,
             shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    tr.add("tk", T.MARGIN, y, 12.23, 0.85)
    add_text(slide, T.MARGIN + 0.25, y, 11.7, 0.85, [
        [("Offline: ", 12, T.PRIMARY, True),
         ("extract H,L,C,S,O and build scene map.   ", 12, T.GREY_TX, False),
         ("Online: ", 12, T.ORANGE, True),
         ("DK-KNN recognition → PnP+MLE metric localization → sub-metre pose.",
          12, T.GREY_TX, False)],
    ], anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.05)
    return slide, tr


def method_features(prs, page, total):
    slide, tr = _new(prs, "Method", "Feature Extraction & Semantic Topology Construction", page, total)
    # left text
    card(slide, tr, "txt", T.MARGIN, 1.5, 5.7, 5.25, accent=T.ORANGE)
    card_header(slide, T.MARGIN + 0.2, 1.62, 5.3, T.ORANGE, "Semantic Topology")
    bullets(slide, T.MARGIN + 0.28, 2.18, 5.25, 4.4, [
        ("Semantic dictionary: ", "static signs — exit, fire, arrow, direction, parking."),
        ("Spatial projection: ", "feature regions projected onto u & v axes."),
        ("Topology matrix S: ", "Sᵢ ∈ {0, 1, vector} encodes single / multi semantics."),
        ("Crop standardization: ", "remove leading empty sequence for pose invariance."),
        ("Scale invariance: ", "geometric centroid handles differing camera intrinsics."),
        ("Distinguishes scenes ", "that share the same semantics but differ in layout."),
    ], size=12, gap=9, lead_color=T.ORANGE)
    # right diagram
    add_pic(slide, FIG["topology"], 6.65, 1.7, 6.15, 4.1)
    tr.add("topo", 6.65, 1.7, 6.15, 4.1)
    add_text(slide, 6.65, 5.9, 6.15, 0.85, [
        [("Fig. ", 11.5, T.PRIMARY, True),
         ("Semantic feature regions are projected onto image axes to form the "
          "binary topology matrix S = [Su; Sv].", 11.5, T.GREY_TX, False)],
    ], line_spacing=1.05)
    return slide, tr


def method_algorithm(prs, page, total):
    slide, tr = _new(prs, "Method", "Core Algorithms: Dynamic K-KNN & MLE Localization", page, total)
    # left: DK-KNN
    card(slide, tr, "dk", T.MARGIN, 1.5, 6.0, 5.25, accent=T.PRIMARY)
    card_header(slide, T.MARGIN + 0.2, 1.62, 5.6, T.PRIMARY, "① Dynamic K-KNN — Recognition")
    add_text(slide, T.MARGIN + 0.3, 2.12, 5.4, 1.2, [
        [("Three feature spaces, three distances:", 12, T.NAVY, True)],
        [("• Holistic H, Sem.Topo S → Hamming    • Conv. C → Euclidean",
          11.3, T.GREY_TX, False)],
        [("Gaussian-like fusion:  Dᵢ = exp(−(dₘᵢₙ−dₖ)²/2σᵢ²)", 12, T.PRIMARY, True)],
    ], line_spacing=1.15, space_after=5)
    add_rect(slide, T.MARGIN + 0.3, 3.55, 5.4, 0.02, fill=T.CARD_LN)
    bullets(slide, T.MARGIN + 0.3, 3.68, 5.4, 3.0, [
        ("Dynamic K: ", "K⁽ⁱ⁾ from max gradient of adjacent Dᵢ — per feature space."),
        ("Adaptive: ", "clear features → small K (fast); ambiguous → large K (robust)."),
        ("Recombine & score: ", "fuse candidate sets, pick Γ* with highest probability."),
    ], size=12, gap=9)
    # right: MLE
    card(slide, tr, "mle", 6.85, 1.5, 5.95, 5.25, accent=T.TEAL)
    card_header(slide, 7.05, 1.62, 5.5, T.TEAL, "② MLE — Metric Localization")
    add_text(slide, 7.13, 2.12, 5.5, 1.4, [
        [("Traditional PnP uses only local point pairs.", 12, T.GREY_TX, False)],
        [("We fuse PnP geometry with semantic-topology constraints via MLE:",
          12, T.NAVY, True)],
        [("[R̂,t] = arg min Σ eᵢ²/2σ²", 15, T.TEAL, True)],
    ], line_spacing=1.15, space_after=5)
    add_rect(slide, 7.13, 3.7, 5.5, 0.02, fill=T.CARD_LN)
    bullets(slide, 7.13, 3.83, 5.5, 2.85, [
        ("Reprojection error: ", "eᵢ = ψ₁ᵢ − K[R,t]ψ₂ᵢ, Gaussian noise."),
        ("Semantic anchoring: ", "centroid correspondences add extra constraints."),
        ("Result: ", "lower error & variance — smoother, more robust pose."),
    ], size=12, gap=9, lead_color=T.TEAL)
    return slide, tr


# ================= SECTION 4: SIMULATION & RESULTS =================
def sim_settings(prs, page, total):
    slide, tr = _new(prs, "Results", "Simulation Settings: Two Real Underground Scenes", page, total)
    # left: setup table-like card
    card(slide, tr, "set", T.MARGIN, 1.5, 6.0, 5.25, accent=T.PRIMARY)
    card_header(slide, T.MARGIN + 0.2, 1.62, 5.6, T.PRIMARY, "Experimental Setup")
    rows = [
        ("Total area", "≈ 5000 m²  (two scenes)"),
        ("Scene #1", "closed-loop, semantics-rich"),
        ("Scene #2", "non-closed-loop, long channel"),
        ("Camera", "PointGREY, 1280 × 1024 px"),
        ("Reference GT", "LiDAR + LeGO-LOAM"),
        ("Test images", "131 (#1) / 118 (#2)"),
        ("Reproj. error", "mean ≈ 1.2 px"),
    ]
    y = 2.2
    for i, (k, v) in enumerate(rows):
        fillc = "FFFFFF" if i % 2 else T.BAND_BG
        add_rect(slide, T.MARGIN + 0.25, y, 5.5, 0.56, fill=fillc,
                 shape=MSO_SHAPE.ROUNDED_RECTANGLE)
        add_text(slide, T.MARGIN + 0.4, y, 2.2, 0.56, [(k, 11.5, T.NAVY, True)],
                 anchor=MSO_ANCHOR.MIDDLE)
        add_text(slide, T.MARGIN + 2.5, y, 3.2, 0.56, [(v, 11.5, T.GREY_TX, False)],
                 anchor=MSO_ANCHOR.MIDDLE)
        y += 0.63
    # right: comparison methods + baselines
    card(slide, tr, "cmp", 6.85, 1.5, 5.95, 5.25, accent=T.ORANGE)
    card_header(slide, 7.05, 1.62, 5.5, T.ORANGE, "Compared Methods & Protocol")
    bullets(slide, 7.13, 2.2, 5.55, 2.6, [
        ("Image-level: ", "ORB, BoW, traditional KNN, method [17]."),
        ("Metric-level: ", "ORB+PnP, BoW+PnP, ORB-SLAM3, [17]."),
        ("Ablation: ", "with vs. without MLE (semantic constraints)."),
        ("Scale recovery: ", "S1 inter-frame (LiDAR) & S2 overall length."),
    ], size=12, gap=8, lead_color=T.ORANGE)
    add_rect(slide, 7.13, 5.05, 5.5, 1.55, fill=T.NAVY,
             shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(slide, 7.33, 5.18, 5.1, 1.35, [
        [("Metrics", 13, "8FE3F0", True)],
        [("Recognition accuracy · mean localization error · "
          "standard deviation (robustness) · per-step computation time.",
          12, "E6EEFB", False)],
    ], line_spacing=1.16, space_after=4)
    return slide, tr


def sim_recognition(prs, page, total):
    slide, tr = _new(prs, "Results", "Results I — Image-Level Recognition (DK-KNN)", page, total)
    add_pic(slide, FIG["acc"], T.MARGIN, 1.55, 6.35, 4.0)
    tr.add("acc", T.MARGIN, 1.55, 6.35, 4.0)
    add_text(slide, T.MARGIN, 5.62, 6.35, 1.1, [
        [("Fig. ", 11, T.PRIMARY, True),
         ("Recognition accuracy vs. baselines. Proposed reaches 100% (#1) "
          "and 94.07% (#2).", 11, T.GREY_TX, False)],
    ], line_spacing=1.05)
    # right analysis
    card(slide, tr, "an", 7.35, 1.55, 5.45, 5.2, accent=T.GREEN)
    card_header(slide, 7.53, 1.67, 5.1, T.GREEN, "Key Findings")
    bullets(slide, 7.6, 2.22, 5.15, 2.7, [
        ("Best accuracy: ", "100% / 94.07% vs. 58.9–87.2% for baselines."),
        ("Dynamic K wins: ", "adapts K per feature space, unlike fixed-K KNN."),
        ("Efficient: ", "53.03 ms avg — only slightly above BoW (~45 ms)."),
    ], size=12, gap=9, lead_color=T.GREEN)
    add_rect(slide, 7.6, 4.95, 5.15, 0.02, fill=T.CARD_LN)
    metric_chip(slide, 7.6, 5.15, 2.45, 1.35, "100%", "Scene #1 acc.", T.PRIMARY)
    metric_chip(slide, 10.25, 5.15, 2.45, 1.35, "94.1%", "Scene #2 acc.", T.GREEN)
    return slide, tr


def sim_metric(prs, page, total):
    slide, tr = _new(prs, "Results", "Results II — Metric Localization & Efficiency", page, total)
    # CDF top-left
    add_pic(slide, FIG["cdf"], T.MARGIN, 1.5, 5.75, 3.45)
    tr.add("cdf", T.MARGIN, 1.5, 5.75, 3.45)
    add_text(slide, T.MARGIN, 4.98, 5.75, 0.5,
             [[("CDF of localization error — proposed dominates baselines.",
                10.5, T.GREY_TX, False)]], line_spacing=1.0)
    # err + pie bottom
    add_pic(slide, FIG["err"], T.MARGIN, 5.5, 3.0, 1.35 + 0.0)
    # place err and pie side-by-side smaller
    tr.add("err", T.MARGIN, 5.5, 3.0, 1.4)
    add_pic(slide, FIG["pie"], 3.75, 5.5, 3.0, 1.4)
    tr.add("pie", 3.75, 5.5, 3.0, 1.4)
    # right analysis
    card(slide, tr, "an", 7.05, 1.5, 5.75, 5.25, accent=T.TEAL)
    card_header(slide, 7.23, 1.62, 5.4, T.TEAL, "Findings & Efficiency")
    bullets(slide, 7.3, 2.18, 5.4, 2.75, [
        ("Sub-metre error: ", "0.247 m (#1) & 0.404 m (#2) mean."),
        ("MLE gain: ", "error −9.5% (#1) / −5.4% (#2), time +≤1.8%."),
        ("Robustness: ", "smallest std-dev → smoother trajectories."),
        ("Real-time: ", "≈130 ms total (40% image + 60% metric)."),
    ], size=12, gap=8, lead_color=T.TEAL)
    add_rect(slide, 7.3, 4.95, 5.4, 0.02, fill=T.CARD_LN)
    metric_chip(slide, 7.3, 5.15, 1.72, 1.35, "0.247 m", "err #1", T.PRIMARY)
    metric_chip(slide, 9.14, 5.15, 1.72, 1.35, "0.404 m", "err #2", T.GREEN)
    metric_chip(slide, 10.98, 5.15, 1.72, 1.35, "≈130 ms", "runtime", T.ORANGE)
    return slide, tr


def conclusion(prs, page, total):
    slide, tr = _new(prs, "Conclusion", "Conclusion & Future Work", page, total)
    card(slide, tr, "cn", T.MARGIN, 1.5, 7.5, 5.25, accent=T.PRIMARY)
    card_header(slide, T.MARGIN + 0.2, 1.62, 7.1, T.PRIMARY, "Contributions")
    bullets(slide, T.MARGIN + 0.28, 2.2, 7.1, 3.0, [
        ("Semantic topology model: ", "encodes spatial relations between semantics."),
        ("Dynamic K-KNN: ", "fuses handcrafted, convolutional & topology features "
         "with adaptive K for recognition."),
        ("MLE localization: ", "fuses PnP geometry with semantic constraints for "
         "accurate, robust pose."),
    ], size=12.5, gap=10)
    add_rect(slide, T.MARGIN + 0.28, 5.25, 7.1, 1.3, fill=T.BAND_BG,
             shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    add_text(slide, T.MARGIN + 0.45, 5.38, 6.8, 1.05, [
        [("Outcome: ", 12.5, T.PRIMARY, True),
         (">94% recognition and <0.5 m mean error in both scenes, "
          "outperforming state-of-the-art visual methods.", 12.5, T.GREY_TX, False)],
    ], line_spacing=1.12)
    # right future work
    card(slide, tr, "fut", 8.35, 1.5, 4.45, 5.25, accent=T.ORANGE)
    card_header(slide, 8.53, 1.62, 4.1, T.ORANGE, "Future Work")
    bullets(slide, 8.6, 2.2, 4.05, 4.3, [
        ("Object occlusion ", "handling in crowded lots."),
        ("Low-light conditions ", "via advanced imaging."),
        ("High-level semantics ", "for stronger scene understanding."),
        ("Crowdsourced mapping ", "for continuous map maintenance."),
    ], size=12.5, gap=11, lead_color=T.ORANGE)
    return slide, tr
