"""Download Iconify SVGs and rasterize them to transparent PNGs via matplotlib
(pure-python, no cairo). Cached under outputs/icons."""
import os
import re
import ssl
import urllib.request

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import PathPatch
from svgpath2mpl import parse_path

_CTX = ssl.create_default_context()
_CTX.check_hostname = False
_CTX.verify_mode = ssl.CERT_NONE

ICON_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "outputs", "icons")
ICON_DIR = os.path.abspath(ICON_DIR)
os.makedirs(ICON_DIR, exist_ok=True)

_SVG_CACHE = {}


def _fetch_svg(name):
    if name in _SVG_CACHE:
        return _SVG_CACHE[name]
    url = f"https://api.iconify.design/{name.replace(':', '/')}.svg"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=25, context=_CTX) as r:
        svg = r.read().decode("utf-8")
    _SVG_CACHE[name] = svg
    return svg


def _paths_and_viewbox(svg):
    m = re.search(r'viewBox="([-\d.\s]+)"', svg)
    vb = [float(v) for v in m.group(1).split()] if m else [0, 0, 24, 24]
    ds = re.findall(r'<path[^>]*\sd="([^"]+)"', svg)
    return ds, vb


def render_icon(name, color="1A56DB", px=256, key=None):
    """Return a filepath to a transparent PNG of the icon in the given color."""
    key = key or f"{name.replace(':', '_')}_{color}"
    out = os.path.join(ICON_DIR, f"{key}.png")
    if os.path.exists(out):
        return out
    svg = _fetch_svg(name)
    ds, vb = _paths_and_viewbox(svg)
    fig, ax = plt.subplots(figsize=(2, 2), dpi=px / 2)
    for d in ds:
        try:
            p = parse_path(d)
            ax.add_patch(PathPatch(p, facecolor="#" + color, edgecolor="none"))
        except Exception:
            continue
    ax.set_xlim(vb[0], vb[0] + vb[2])
    ax.set_ylim(vb[1], vb[1] + vb[3])
    ax.invert_yaxis()
    ax.set_aspect("equal")
    ax.axis("off")
    fig.savefig(out, transparent=True, bbox_inches="tight", pad_inches=0)
    plt.close(fig)
    return out


def draw_icon_on_ax(ax, name, xy, zoom, color="1A56DB"):
    """Composite an icon onto an existing matplotlib axis (for schematics)."""
    from matplotlib.offsetbox import OffsetImage, AnnotationBbox
    import matplotlib.image as mpimg
    path = render_icon(name, color=color, px=256)
    img = mpimg.imread(path)
    ab = AnnotationBbox(OffsetImage(img, zoom=zoom), xy, frameon=False,
                        box_alignment=(0.5, 0.5), zorder=6)
    ax.add_artist(ab)
