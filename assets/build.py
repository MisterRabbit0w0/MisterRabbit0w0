# -*- coding: utf-8 -*-
"""Generate the MisterRabbit0w0 GitHub profile poster SVGs (Light & Dark).

Usage:
  python assets/build.py            # build SVGs & preview from assets/stats.json
  python assets/build.py --fetch    # sync live GitHub GraphQL stats, then build

Type is Raleway (300, lining figures), DM Sans (400), and Fragment Mono (400)
(SIL OFL 1.1). Because GitHub serves profile SVGs through <img> (blocking
external resources), each SVG embeds exact glyph subsets as base64 woff2 along
with transparent retina WebP watercolor plates. Original webfonts are cached in
assets/.fontcache/ (gitignored).
"""
import argparse
import base64
import datetime
import io
import json
import math
import os
import re
import urllib.parse
import urllib.request
from fontTools import subset

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ART_DIR = os.path.join(HERE, "art")
CACHE = os.path.join(HERE, ".fontcache")
STATS_PATH = os.path.join(HERE, "stats.json")

USERNAME = "MisterRabbit0w0"
TZ_SHANGHAI = datetime.timezone(datetime.timedelta(hours=8))
UA = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    )
}

# ── Editorial Copy ───────────────────────────────────────────────────────────
COPY = dict(
    kicker="ARISTA · ALPHA VIRGINIS Ac · 8.9 AU · 111 MAS",
    name="MisterRabbit0w0",
    lead="define, for anything undefined",
    prose=[
        "Even if humanity dies, the machines we have created",
        "will inherit our love and create the future",
    ],
    fig="FIG. 01 · SPICA TRIPLE SYSTEM · VLTI/GRAVITY (2026)",
    location="SHANGHAI · 31.02°N 121.43°E",
)

# ── Typography & Subsetting Spec ─────────────────────────────────────────────
# (key) -> (Google Fonts query, weight, keep_layout_features)
FONTS = {
    ("display", 300): ("Raleway:wght@300", 300, True),
    ("body", 400): ("DM+Sans:opsz,wght@9..40,400", 400, False),
    ("mono", 400): ("Fragment+Mono", 400, False),
}
FALLBACK = {
    "display": 'system-ui, -apple-system, "Segoe UI", sans-serif',
    "body": 'system-ui, -apple-system, "Segoe UI", sans-serif',
    "mono": 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
}
# css class -> (family_key, weight, size, tracking, color_token, extra_css)
TYPE = {
    "kicker":  ("mono",    400,  8.8,  2.0,  "fg4", ""),
    "display": ("display", 300, 52.0, -0.4,  "fg1", 'font-variant-numeric:lining-nums;font-feature-settings:"lnum" 1;'),
    "lead":    ("body",    400, 15.5,  0.1,  "fg3", ""),
    "prose":   ("body",    400, 14.5,  0.05, "fg2", ""),
    "micro":   ("mono",    400,  7.8,  1.25, "fg4", ""),
    "microb":  ("mono",    400,  8.4,  1.7,  "fg4", ""),
    "metric":  ("mono",    400, 18.0, -0.4,  "fg1", ""),
    "legn":    ("body",    400, 12.2,  0.0,  "fg2", ""),
    "legp":    ("mono",    400, 10.2,  0.0,  "fg4", ""),
}

THEMES = {
    "light": dict(
        art="ink-light.webp",
        fg1="#151b23",
        fg2="#3a4450",
        fg3="#6c7682",
        fg4="#929ca6",
        line1="#cbd5df",
        line2="#e4ebf1",
        s1="#2c4e70",
        s2="#6489ab",
        s3="#a3bdd3",
        s4="#dbe5ee",
        wash="#4c78a0",
        wash_op="0.22",
        lunar_lit="#2c4e70",
        lunar_dark="#e8eef3",
    ),
    "dark": dict(
        art="ink-dark.webp",
        fg1="#edf2f7",
        fg2="#b5c0cc",
        fg3="#7c8794",
        fg4="#5a6573",
        line1="#2c3643",
        line2="#1d242f",
        s1="#92bede",
        s2="#527aa0",
        s3="#2e4660",
        s4="#1d2838",
        wash="#5c88b2",
        wash_op="0.25",
        lunar_lit="#dcd9cf",
        lunar_dark="#1c2430",
    ),
}

DEFAULT_STATS = {
    "updated_at": datetime.datetime.now(TZ_SHANGHAI).strftime("%Y.%m.%d"),
    "commits_1y": 0,
    "repos": 0,
    "active_days_60d": 0,
    "daily_60d": [0] * 60,
    "languages": [["C++", 45], ["Python", 35], ["Other", 20]],
}


# ── GitHub Stats Fetching (GraphQL w/ Token, or Public REST Fallback) ────────
GRAPHQL_QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions
      restrictedContributionsCount
      contributionCalendar {
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
    repositories(
      ownerAffiliations: OWNER
      isFork: false
      first: 100
      orderBy: {field: PUSHED_AT, direction: DESC}
    ) {
      totalCount
      nodes {
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node { name }
          }
        }
      }
    }
  }
}
"""


def _summarize_languages(byte_map, max_named=3):
    total = sum(byte_map.values())
    if total <= 0:
        return [["Code", 100]]
    ranked = sorted(byte_map.items(), key=lambda kv: kv[1], reverse=True)
    top = ranked[:max_named]
    rest = sum(v for _, v in ranked[max_named:])
    parts = list(top)
    if rest > 0:
        parts.append(("Other", rest))
    # Largest-remainder rounding so percentages always sum strictly to 100
    exact = [(name, (val / total) * 100.0) for name, val in parts]
    floored = [[name, max(1, int(math.floor(p)))] for name, p in exact]
    diff = 100 - sum(p for _, p in floored)
    order = sorted(range(len(exact)), key=lambda i: exact[i][1] - math.floor(exact[i][1]), reverse=True)
    idx = 0
    while diff != 0 and idx < len(order) * 2:
        k = order[idx % len(order)]
        if diff > 0:
            floored[k][1] += 1
            diff -= 1
        elif floored[k][1] > 1:
            floored[k][1] -= 1
            diff += 1
        idx += 1
    return floored


def fetch_github_stats():
    """Fetch live contribution & language stats via GitHub GraphQL API."""
    token = os.environ.get("PROFILE_TOKEN") or os.environ.get("GITHUB_TOKEN")
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    now_sh = now_utc.astimezone(TZ_SHANGHAI)

    if token:
        frm = (now_utc - datetime.timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%SZ")
        to = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        payload = json.dumps({
            "query": GRAPHQL_QUERY,
            "variables": {"login": USERNAME, "from": frm, "to": to},
        }).encode("utf-8")
        req = urllib.request.Request(
            "https://api.github.com/graphql",
            data=payload,
            headers={
                "Authorization": f"bearer {token}",
                "Content-Type": "application/json",
                "User-Agent": f"{USERNAME}-profile-builder",
            },
        )
        data = json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8"))
        if "errors" in data:
            raise RuntimeError(f"GraphQL errors: {data['errors']}")
        user = data["data"]["user"]
        cc = user["contributionsCollection"]
        commits_1y = cc["totalCommitContributions"] + cc["restrictedContributionsCount"]
        days = [
            d["contributionCount"]
            for w in cc["contributionCalendar"]["weeks"]
            for d in w["contributionDays"]
        ]
        daily_60d = days[-60:] if len(days) >= 60 else ([0] * (60 - len(days)) + days)
        active_60d = sum(1 for c in daily_60d if c > 0)

        repos_obj = user["repositories"]
        byte_map = {}
        for repo in repos_obj["nodes"]:
            for edge in repo["languages"]["edges"]:
                name = edge["node"]["name"]
                byte_map[name] = byte_map.get(name, 0) + edge["size"]

        stats = {
            "updated_at": now_sh.strftime("%Y.%m.%d"),
            "commits_1y": commits_1y,
            "repos": repos_obj["totalCount"],
            "active_days_60d": active_60d,
            "daily_60d": daily_60d,
            "languages": _summarize_languages(byte_map),
        }
    else:
        # Unauthenticated public REST fallback (updates repos & languages, preserves existing activity)
        prev = load_stats()
        req = urllib.request.Request(
            f"https://api.github.com/users/{USERNAME}/repos?per_page=100&type=owner",
            headers={"User-Agent": f"{USERNAME}-profile-builder"},
        )
        repos = json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8"))
        own = [r for r in repos if not r.get("fork")]
        byte_map = {}
        for r in own[:25]:
            lreq = urllib.request.Request(
                r["languages_url"], headers={"User-Agent": f"{USERNAME}-profile-builder"}
            )
            langs = json.loads(urllib.request.urlopen(lreq, timeout=15).read().decode("utf-8"))
            for k, v in langs.items():
                byte_map[k] = byte_map.get(k, 0) + v
        stats = dict(prev)
        stats["updated_at"] = now_sh.strftime("%Y.%m.%d")
        stats["repos"] = len(own)
        if byte_map:
            stats["languages"] = _summarize_languages(byte_map)

    with io.open(STATS_PATH, "w", encoding="utf-8", newline="\n") as f:
        json.dump(stats, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"updated stats.json ({stats['commits_1y']} commits, {stats['repos']} repos, {stats['active_days_60d']} active days)")
    return stats


def load_stats():
    if os.path.exists(STATS_PATH):
        with io.open(STATS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return dict(DEFAULT_STATS)


# ── Font Fetching, Exact Subsetting & True Glyph Width Measurement ───────────
def fetch_font_woff2(query):
    """Fetch and cache the Latin woff2 from Google Fonts in assets/.fontcache/."""
    os.makedirs(CACHE, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9]+", "-", query).strip("-")
    path = os.path.join(CACHE, f"{safe}-latin.woff2")
    if os.path.exists(path):
        return path
    url = f"https://fonts.googleapis.com/css2?family={query}&display=swap"
    css = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20).read().decode("utf-8")
    block = re.search(r"/\*\s*latin\s*\*/\s*@font-face\s*\{(.*?)\}", css, re.S)
    scope = block.group(1) if block else css
    m = re.search(r"url\((https[^)]+)\)\s*format\(['\"]?woff2['\"]?\)", scope)
    if not m:
        raise RuntimeError(f"Could not locate woff2 URL for {query}: {css[:240]}")
    woff2_bytes = urllib.request.urlopen(m.group(1), timeout=20).read()
    with io.open(path, "wb") as f:
        f.write(woff2_bytes)
    return path


_METRICS_CACHE = {}


def measure_text(cls, s):
    """Compute exact rendered pixel width using the real font's hmtx advance table."""
    fam, weight, size, tracking, _, _ = TYPE[cls]
    key = (fam, weight)
    if key not in _METRICS_CACHE:
        try:
            from fontTools.ttLib import TTFont
            src = fetch_font_woff2(FONTS[key][0])
            tt = TTFont(src)
            _METRICS_CACHE[key] = (tt["head"].unitsPerEm, tt.getBestCmap(), tt["hmtx"].metrics)
        except Exception:
            _METRICS_CACHE[key] = None
    m = _METRICS_CACHE[key]
    if m is None:
        return len(s) * (size * 0.58 + tracking)
    upem, cmap, hmtx = m
    total = 0.0
    for ch in s:
        g = cmap.get(ord(ch))
        adv = hmtx[g][0] if g and g in hmtx else upem * 0.55
        total += (adv / upem) * size + tracking
    return max(0.0, total - tracking)


def face_rule(key, chars):
    """Build one @font-face CSS rule carrying an exact minimal woff2 subset."""
    fam, weight = key
    query, _, keep_features = FONTS[key]
    src = fetch_font_woff2(query)
    dst = os.path.join(CACHE, f"sub-{fam}-{weight}.woff2")
    args = [
        src,
        "--text=" + "".join(sorted(chars)),
        "--output-file=" + dst,
        "--flavor=woff2",
        "--no-hinting",
        "--desubroutinize",
    ]
    if keep_features:
        # Preserve Raleway's lining numerals (lnum) and kerning
        args.append("--layout-features=lnum,kern")
    else:
        args.extend(["--layout-features=", "--drop-tables+=GSUB,GPOS"])
    subset.main(args)
    with io.open(dst, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    os.remove(dst)
    return (
        f"@font-face{{font-family:{fam};font-style:normal;font-weight:{weight};"
        f"src:url(data:font/woff2;base64,{b64}) format('woff2')}}"
    )


def esc(s):
    return "".join(c if ord(c) < 128 and c not in "<>&" else f"&#{ord(c)};" for c in s)


# ── Procedural Hand-Inked & Watercolor SVG Primitives ────────────────────────
def _hash(i, seed):
    x = math.sin(i * 127.1 + seed * 311.7) * 43758.5453123
    return (x - math.floor(x)) * 2.0 - 1.0


def smooth_noise(t, seed):
    i0 = math.floor(t)
    f = t - i0
    u = 0.5 - 0.5 * math.cos(f * math.pi)
    return _hash(i0, seed) * (1.0 - u) + _hash(i0 + 1, seed) * u


def hand_ruled_line(x1, x2, y, color, seed=1.0, sw=0.85, op=0.75):
    """Hand-inked horizontal dip-pen divider with subtle tremor and nib taper."""
    n = 36
    pts = [(x1 + (x2 - x1) * (k / n), y + smooth_noise((k / n) * 9.0, seed) * 0.42) for k in range(n + 1)]
    top, bot = [], []
    for k, (x, py) in enumerate(pts):
        u = k / n
        taper = math.sin(u * math.pi) ** 0.35
        half = (sw * 0.5) * (0.35 + 0.65 * taper) * (1.0 + 0.22 * smooth_noise(u * 14.0, seed + 7.3))
        top.append(f"{x:.1f} {py - half:.2f}")
        bot.append(f"{x:.1f} {py + half:.2f}")
    return f'<path d="M{" L".join(top)} L{" L".join(reversed(bot))} Z" fill="{color}" opacity="{op}"/>'


def brush_bar_path(x, y, w, h, seed=1.0, rough=0.65):
    """Organic hand-brushed horizontal watercolor stroke polygon."""
    steps = max(8, int(w / 10))
    top, bot = [], []
    cy = y + h * 0.5
    for k in range(steps + 1):
        u = k / steps
        px = x + w * u
        end_env = 1.0
        if u < 0.08:
            end_env = 0.72 + 0.28 * math.sin((u / 0.08) * math.pi * 0.5)
        elif u > 0.92:
            end_env = 0.72 + 0.28 * math.sin(((1.0 - u) / 0.08) * math.pi * 0.5)
        nt = smooth_noise(u * 6.5, seed) * rough
        nb = smooth_noise(u * 6.5, seed + 19.4) * rough
        top.append(f"{px:.1f} {cy - (h * 0.5) * end_env + nt:.2f}")
        bot.append(f"{px:.1f} {cy + (h * 0.5) * end_env + nb:.2f}")
    lx = x - 0.6 + 0.3 * _hash(1, seed)
    rx = x + w + 0.6 + 0.3 * _hash(2, seed)
    return (
        f"M{lx:.1f} {cy + 0.2*_hash(3, seed):.2f} L{' L'.join(top)}"
        f" L{rx:.1f} {cy + 0.2*_hash(4, seed):.2f} L{' L'.join(reversed(bot))} Z"
    )


def dip_pen_stem(cx, y_base, h, seed):
    """Hand-inked dip-pen vertical tally stroke (gentle organic curve + nib lift)."""
    lean = smooth_noise(seed * 2.3, 5.7) * 1.15
    bend = smooth_noise(seed * 3.1, 9.2) * 0.65
    n = 6
    l_pts, r_pts = [], []
    for k in range(n + 1):
        u = k / n
        py = y_base - h * u
        px = cx + lean * u + bend * math.sin(u * math.pi)
        hw = 0.78 * (1.0 - 0.58 * u) + 0.10 * smooth_noise(u * 4.0, seed + 2.1)
        l_pts.append(f"{px - hw:.2f} {py:.2f}")
        r_pts.append(f"{px + hw:.2f} {py:.2f}")
    return f"M{' L'.join(l_pts)} L{' L'.join(reversed(r_pts))} Z"


def organic_dot(cx, cy, r, seed):
    pts = []
    for k in range(8):
        ang = (k / 8.0) * 2.0 * math.pi
        rr = r * (1.0 + 0.16 * _hash(k, seed))
        pts.append(f"{cx + rr * math.cos(ang):.2f} {cy + rr * math.sin(ang):.2f}")
    return f"M{' L'.join(pts)} Z"


def lunar_phase(dt=None):
    """Compute exact lunar age, phase fraction, illumination %, and phase name."""
    if dt is None:
        dt = datetime.datetime.now(datetime.timezone.utc)
    ref = datetime.datetime(2000, 1, 6, 18, 14, tzinfo=datetime.timezone.utc)
    synodic = 29.530588853
    age = ((dt - ref).total_seconds() / 86400.0) % synodic
    frac = age / synodic
    illum = 0.5 * (1.0 - math.cos(2.0 * math.pi * frac))
    if frac < 0.03 or frac > 0.97: name = "NEW MOON"
    elif frac < 0.22: name = "WAXING CRESCENT"
    elif frac < 0.28: name = "FIRST QUARTER"
    elif frac < 0.47: name = "WAXING GIBBOUS"
    elif frac < 0.53: name = "FULL MOON"
    elif frac < 0.72: name = "WANING GIBBOUS"
    elif frac < 0.78: name = "LAST QUARTER"
    else: name = "WANING CRESCENT"
    return age, frac, illum, name


def painted_lunar(cx, cy, r, frac, t, filt_id):
    out = [f'  <g filter="url(#{filt_id})">']
    out.append(f'    <circle cx="{cx}" cy="{cy}" r="{r}" fill="{t["lunar_dark"]}" stroke="{t["line1"]}" stroke-width="0.65"/>')
    if 0.02 < frac < 0.98:
        rx = abs(math.cos(2.0 * math.pi * frac)) * r
        if frac < 0.5:
            sw = 0 if frac > 0.25 else 1
            d = f"M{cx} {cy-r:.2f} A{r} {r} 0 0 1 {cx} {cy+r:.2f} A{rx:.2f} {r} 0 0 {sw} {cx} {cy-r:.2f} Z"
        else:
            sw = 1 if frac < 0.75 else 0
            d = f"M{cx} {cy-r:.2f} A{r} {r} 0 0 0 {cx} {cy+r:.2f} A{rx:.2f} {r} 0 0 {sw} {cx} {cy-r:.2f} Z"
        out.append(f'    <path d="{d}" fill="{t["lunar_lit"]}"/>')
    out.append("  </g>")
    return "\n".join(out)


# ── SVG Document Builder ─────────────────────────────────────────────────────
class Doc:
    """Collects SVG markup and tracks exact glyphs rendered per font weight."""

    def __init__(self, w, h, label):
        self.w, self.h, self.label = w, h, label
        self.defs, self.body, self.used = [], [], {}

    def text(self, cls, x, y, s, anchor=None, fill=None):
        fam, weight = TYPE[cls][0], TYPE[cls][1]
        self.used.setdefault((fam, weight), set()).update(s)
        attrs = f' class="{cls}" x="{x}" y="{y}"'
        if anchor:
            attrs += f' text-anchor="{anchor}"'
        if fill:
            attrs += f' fill="{fill}"'
        self.body.append(f"  <text{attrs}>{esc(s)}</text>")

    def add_def(self, markup):
        self.defs.append(markup)

    def add(self, markup):
        self.body.append(markup)

    def render(self, t, embed_fonts=True):
        css = []
        if embed_fonts:
            css.extend(face_rule(k, v) for k, v in sorted(self.used.items()))
        for cls, (fam, weight, size, tracking, tok, extra) in TYPE.items():
            if (fam, weight) not in self.used:
                continue
            css.append(
                f".{cls}{{font-family:{fam},{FALLBACK[fam]};font-weight:{weight};"
                f"font-size:{size}px;letter-spacing:{tracking}px;fill:{t[tok]};{extra}}}"
            )
        defs_inner = "<style>" + "".join(css) + "</style>" + "".join(self.defs)
        return "\n".join([
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
            f'viewBox="0 0 {self.w} {self.h}" role="img" aria-label="{esc(self.label)}">',
            f"  <defs>{defs_inner}</defs>",
            *self.body,
            "</svg>",
        ]) + "\n"


def fmt_num(n):
    return f"{n:,}" if n >= 10000 else str(n)


def build_poster(theme_name, stats, embed_fonts=True):
    t = THEMES[theme_name]
    label = (
        f"{COPY['name']} — {COPY['lead']}. "
        + " ".join(COPY["prose"])
        + f" ({stats['commits_1y']} commits, {stats['repos']} repositories)."
    )
    d = Doc(880, 556, label)

    # SVG filters for authentic procedural watercolor & wet-paper pigment edges
    d.add_def(
        '<filter id="wc_bleed" x="-6%" y="-35%" width="112%" height="170%">'
        '<feTurbulence type="fractalNoise" baseFrequency="0.065" numOctaves="3" seed="19" result="n"/>'
        '<feDisplacementMap in="SourceGraphic" in2="n" scale="3.0" xChannelSelector="R" yChannelSelector="G" result="disp"/>'
        '<feGaussianBlur in="disp" stdDeviation="0.55"/>'
        "</filter>"
        '<filter id="wc_edge" x="-8%" y="-30%" width="116%" height="160%">'
        '<feTurbulence type="fractalNoise" baseFrequency="0.12" numOctaves="3" seed="23" result="n"/>'
        '<feDisplacementMap in="SourceGraphic" in2="n" scale="1.75" xChannelSelector="R" yChannelSelector="G"/>'
        "</filter>"
    )

    # ── Left Editorial Column (x: 0..450) ──
    d.text("kicker", 1, 50, COPY["kicker"])
    d.text("display", -2, 122, COPY["name"])
    d.text("lead", 2, 160, COPY["lead"])
    for idx, line in enumerate(COPY["prose"]):
        d.text("prose", 2, 274 + idx * 26, line)

    # ── Right Borderless Watercolor Artwork (transparent RGBA WebP, zero seams!) ──
    art_path = os.path.join(ART_DIR, t["art"])
    with io.open(art_path, "rb") as f:
        art_b64 = base64.b64encode(f.read()).decode("ascii")
    ix, iy, iw, ih = 508, -8, 384, 384
    d.add(
        f'  <image href="data:image/webp;base64,{art_b64}" x="{ix}" y="{iy}" '
        f'width="{iw}" height="{ih}" preserveAspectRatio="xMidYMid meet"/>'
    )
    d.text("micro", f"{ix + iw / 2:.1f}", 352, COPY["fig"], anchor="middle")

    # ── Bottom Unified Watercolor & Dip-Pen Telemetry Band (y: 406..556) ──
    oy = 406
    right_x = 544.0
    rw = 880.0 - right_x

    # Hand-inked horizontal divider
    d.add("  " + hand_ruled_line(0, 880, oy + 0.8, t["line1"], seed=12.0, sw=0.85, op=0.75))

    # Left: 3-Layer Watercolor Language Wash Bar (x: 0..436)
    d.text("microb", 0, oy + 25, "LANGUAGES")
    d.text("micro", 436, oy + 25, "BY BYTE SHARE", anchor="end")

    langs = stats.get("languages") or DEFAULT_STATS["languages"]
    palette = [t["s1"], t["s2"], t["s3"], t["s4"]]
    gap = 5.5
    total_w = 436.0 - gap * max(0, len(langs) - 1)
    cur_x = 0.0
    leg_x = 0.0
    for idx, (lang_name, pct) in enumerate(langs[:4]):
        col = palette[min(idx, len(palette) - 1)]
        w = max(8.0, total_w * (pct / 100.0))
        d_bleed = brush_bar_path(cur_x - 1.0, oy + 37.0, w + 2.0, 8.2, seed=31.0 + idx * 5.1, rough=0.95)
        d_core = brush_bar_path(cur_x, oy + 38.2, w, 5.6, seed=41.0 + idx * 5.1, rough=0.65)
        d.add(f'  <path d="{d_bleed}" fill="{col}" opacity="0.22" filter="url(#wc_bleed)"/>')
        d.add(f'  <path d="{d_core}" fill="{col}" opacity="0.76" filter="url(#wc_edge)"/>')
        d.add(f'  <path d="{d_core}" fill="none" stroke="{col}" stroke-width="0.65" opacity="0.55" filter="url(#wc_edge)"/>')
        cur_x += w + gap

        # Watercolor drop + optically exact <tspan> legend spacing (never collides!)
        drop_d = organic_dot(leg_x + 3.2, oy + 63.0, 3.5, seed=60.0 + idx * 4.1)
        d.add(f'  <path d="{drop_d}" fill="{col}" opacity="0.82" filter="url(#wc_edge)"/>')
        pct_str = f"{pct}%"
        d.used.setdefault((TYPE["legn"][0], TYPE["legn"][1]), set()).update(lang_name)
        d.used.setdefault((TYPE["legp"][0], TYPE["legp"][1]), set()).update(pct_str)
        d.add(
            f'  <text class="legn" x="{leg_x + 11.5:.1f}" y="{oy + 67}">'
            f'{esc(lang_name)}<tspan class="legp" dx="6">{esc(pct_str)}</tspan></text>'
        )
        leg_x += 11.5 + measure_text("legn", lang_name) + 6.0 + measure_text("legp", pct_str) + 22.0

    # Right: 60-Day Dip-Pen Ink Tally + Flowing Watercolor Envelope Wash
    d.text("microb", int(right_x), oy + 25, "ACTIVITY · 60D")
    d.text("micro", 878, oy + 25, "INK LOG", anchor="end")

    pulse = stats.get("daily_60d") or [0] * 60
    if len(pulse) < 2:
        pulse = [0] * 60
    max_p = max(pulse) or 1
    step = rw / (len(pulse) - 1)

    env_top = []
    for i in range(len(pulse)):
        lo, hi = max(0, i - 2), min(len(pulse), i + 3)
        avg_v = sum(pulse[lo:hi]) / (hi - lo)
        sx = right_x + i * step
        ey = oy + 55.2 - (2.0 + (avg_v / max_p) * 18.0) + smooth_noise(i * 0.45, 88.0) * 1.1
        env_top.append(f"{sx:.1f} {ey:.1f}")
    wash_d = f"M{right_x:.1f} {oy + 56.2:.1f} L{' L'.join(env_top)} L880.0 {oy + 56.2:.1f} Z"
    d.add(f'  <path d="{wash_d}" fill="{t["wash"]}" opacity="{t["wash_op"]}" filter="url(#wc_bleed)"/>')
    d.add("  " + hand_ruled_line(right_x - 2, 882, oy + 56.0, t["line1"], seed=53.0, sw=0.7, op=0.68))

    p_hi = max(1, math.ceil(max_p * 0.72))
    p_mid = max(1, math.ceil(max_p * 0.38))
    for i, v in enumerate(pulse):
        sx = right_x + i * step
        if v <= 0:
            dot_d = organic_dot(sx, oy + 55.2, 0.85, seed=300.0 + i * 1.9)
            d.add(f'  <path d="{dot_d}" fill="{t["line1"]}" opacity="0.85"/>')
        else:
            h = 3.5 + (v / max_p) * 20.5
            col = t["s1"] if v >= p_hi else (t["s2"] if v >= p_mid else t["s3"])
            d_stem = dip_pen_stem(sx, oy + 56.0, h, seed=400.0 + i * 2.7)
            d.add(f'  <path d="{d_stem}" fill="{col}" opacity="0.92"/>')

    # 3 Tabular Metrics
    c2 = right_x + round(rw * 0.37)
    c3 = right_x + round(rw * 0.72)
    d.text("metric", int(right_x), oy + 95, fmt_num(stats.get("commits_1y", 0)))
    d.text("micro", int(right_x), oy + 108.5, "COMMITS · 1Y")

    d.text("metric", int(c2), oy + 95, fmt_num(stats.get("repos", 0)))
    d.text("micro", int(c2), oy + 108.5, "REPOS")

    d.text("metric", int(c3), oy + 95, fmt_num(stats.get("active_days_60d", 0)))
    d.text("micro", int(c3), oy + 108.5, "ACTIVE · 60D")

    # Bottom Observatory Stamp (Live Shanghai Lunar Phase + Sync Date)
    _, frac, illum, phase_name = lunar_phase()
    d.add(painted_lunar(6.0, oy + 134.5, 5.2, frac, t, "wc_edge"))
    d.text("micro", 18, oy + 137.5, f"{COPY['location']} · {phase_name} · {int(round(illum * 100))}%")
    d.text("micro", 878, oy + 137.5, f"UPDATED {stats.get('updated_at', '')}", anchor="end")

    return d.render(t, embed_fonts=embed_fonts)


# ── Local Side-by-Side Preview Page (Mirrors README.md on GitHub) ────────────
PREVIEW = """<!doctype html>
<meta charset="utf-8"><title>MisterRabbit0w0 — profile preview</title>
<style>
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans",Helvetica,Arial,sans-serif; }}
  .pane {{ padding:48px 24px; }}
  .light {{ background:#ffffff; }}
  .dark {{ background:#0d1117; }}
  .dimmed {{ background:#22272e; }}
  .readme {{ width:880px; max-width:100%; margin:0 auto; font-size:14px; line-height:1.5; }}
  .light .readme {{ color:#1f2328; }}
  .dark .readme, .dimmed .readme {{ color:#e6edf3; }}
  .readme img {{ max-width:100%; height:auto; display:block; }}
  .readme p {{ margin:18px 0 0; }}
  .readme a {{ text-decoration:none; font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; font-size:12px; }}
  .light .readme a {{ color:#3a4450; }}
  .dark .readme a, .dimmed .readme a {{ color:#9ea8b4; }}
  .tag {{ font:10.5px ui-monospace,monospace; letter-spacing:2px; opacity:.42; width:880px; max-width:100%; margin:0 auto 20px; }}
  .dark .tag, .dimmed .tag {{ color:#e6edf3; }}
</style>
<div class="pane light"><p class="tag">LIGHT &#183; as rendered on github.com</p>
  <div class="readme">{light}</div></div>
<div class="pane dark"><p class="tag">DARK &#183; as rendered on github.com</p>
  <div class="readme">{dark}</div></div>
<div class="pane dimmed"><p class="tag">DARK DIMMED &#183; verifying true alpha transparency</p>
  <div class="readme">{dark}</div></div>
"""


def build_preview():
    """Generate a 100% self-contained single-file preview.html (inlining the
    SVGs via data:image/svg+xml;base64 so downloading or opening preview.html
    alone over SSH works identically to GitHub's isolated <img> rendering)."""
    md = io.open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
    picts = re.findall(r"<picture>.*?</picture>", md, re.S)
    out = {}
    for theme in ("light", "dark"):
        body = md
        for block in picts:
            if theme == "dark":
                url = re.search(r'srcset="([^"]+)"', block).group(1)
            else:
                url = re.search(r'<img[^>]*\ssrc="([^"]+)"', block).group(1)
            alt = re.search(r'alt="([^"]*)"', block)
            wide = ' width="100%"' if re.search(r'<img[^>]*\swidth="100%"', block) else ""
            if url.startswith("./assets/"):
                svg_path = os.path.join(HERE, url.replace("./assets/", ""))
                svg_b64 = base64.b64encode(io.open(svg_path, "rb").read()).decode("ascii")
                src = f"data:image/svg+xml;base64,{svg_b64}"
            else:
                src = url
            body = body.replace(
                block,
                f'<img src="{src}" alt="{alt.group(1) if alt else ""}"{wide}>',
            )
        out[theme] = body.strip()
    path = os.path.join(HERE, "preview.html")
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(PREVIEW.format(**out))
    return path


def main():
    parser = argparse.ArgumentParser(description="Build profile poster SVGs.")
    parser.add_argument("--fetch", action="store_true", help="Fetch live GitHub stats before rendering.")
    parser.add_argument("--no-fonts", action="store_true", help="Skip fetching/embedding webfonts (offline test).")
    args = parser.parse_args()

    stats = fetch_github_stats() if args.fetch else load_stats()
    for name in ("light", "dark"):
        svg = build_poster(name, stats, embed_fonts=not args.no_fonts)
        path = os.path.join(HERE, f"poster-{name}.svg")
        with io.open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(svg)
        print(f"wrote poster-{name}.svg  {os.path.getsize(path) / 1024:5.1f}K")
    if os.path.exists(os.path.join(ROOT, "README.md")):
        print("wrote " + os.path.basename(build_preview()) + "  (open in browser to check Light / Dark / Dimmed)")


if __name__ == "__main__":
    main()
