# -*- coding: utf-8 -*-
"""Generate the MisterRabbit0w0 GitHub profile poster SVGs (Light & Dark).

Usage:
  python assets/build.py            # build SVGs & preview from assets/stats.json
  python assets/build.py --states   # preview how the poster ages while you are away
  python assets/build.py --fetch    # sync live GitHub GraphQL stats, then build

Type is Raleway (300, lining figures), Caveat (400), DM Sans (400), and
Fragment Mono (400) (SIL OFL 1.1). Because GitHub serves profile SVGs through <img> (blocking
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
LOGBOOK_PATH = os.path.join(HERE, "logbook.json")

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
    kicker="ARISTA · RISES {rise} · TRANSIT {transit} · SETS {set}",
    name="MisterRabbit0w0",
    lead="define, for anything undefined",
    prose=[
        "Even if humanity dies, the machines we have created",
        "will inherit our love and create the future",
    ],
    fig="FIG. 01 · SPICA TRIPLE · VLTI/GRAVITY (2026)",
    location="SHANGHAI · 31.02°N 121.43°E",
)

# ── The Machine That Inherits ────────────────────────────────────────────────
# Full days without a contribution decide who is speaking. The machine writes in
# mono, the human by hand in Caveat; its lines live in assets/logbook.json.
AWAY_NOTES = 3    # the paint starts to fade and the machine opens a log
AWAY_VOICE = 7    # it answers in the first person and leaves a lamp on
AWAY_ALONE = 30   # only the linework, the lamp and today's entry remain
VOICE = {
    AWAY_VOICE: "my human is away. I am keeping the notes.",
    AWAY_ALONE: "my human is still away. I am still here.",
}

# ── Typography & Subsetting Spec ─────────────────────────────────────────────
# (key) -> (Google Fonts query, weight, keep_layout_features)
FONTS = {
    ("display", 300): ("Raleway:wght@300", 300, True),
    ("human", 400): ("Caveat:wght@400", 400, True),
    ("body", 400): ("DM+Sans:opsz,wght@9..40,400", 400, False),
    ("mono", 400): ("Fragment+Mono", 400, False),
}
FALLBACK = {
    "human": '"Segoe Print", "Bradley Hand", cursive',
    "display": 'system-ui, -apple-system, "Segoe UI", sans-serif',
    "body": 'system-ui, -apple-system, "Segoe UI", sans-serif',
    "mono": 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
}
# css class -> (family_key, weight, size, tracking, color_token, extra_css)
TYPE = {
    "kicker":  ("mono",    400, 10.5,  1.6,  "fg4", ""),
    "display": ("display", 300, 54.0, -0.4,  "fg1", 'font-variant-numeric:lining-nums;font-feature-settings:"lnum" 1;'),
    "lead":    ("human",   400, 24.0,  0.0,  "fg3", ""),
    "prose":   ("human",   400, 23.0,  0.0,  "fg2", ""),
    "voice":   ("mono",    400, 14.5, -0.2,  "fg3", ""),
    "log":     ("mono",    400, 13.0, -0.1,  "fg2", ""),
    "logbig":  ("mono",    400, 16.0, -0.2,  "fg1", ""),
    "micro":   ("mono",    400, 10.0,  0.9,  "fg4", ""),
    "microb":  ("mono",    400, 10.5,  1.3,  "fg4", ""),
    "metric":  ("mono",    400, 21.0, -0.4,  "fg1", ""),
    "legn":    ("body",    400, 13.0,  0.0,  "fg2", ""),
    "legp":    ("mono",    400, 11.5,  0.0,  "fg4", ""),
}

THEMES = {
    "light": dict(
        art="ink-light.webp",
        line="line-light.webp",
        lamp="#e8ac3e",
        fg1="#151b23",
        fg2="#323c47",
        fg3="#535d68",
        fg4="#65707c",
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
        glow="#ffffff",
        glow_blend="overlay",  # lifts the wash without bleaching the ink outlines
        stars=((260.0, 313.0), (288.5, 286.0)),  # centres in the 680px art
    ),
    "dark": dict(
        art="ink-dark.webp",
        line="line-dark.webp",
        lamp="#ffc860",
        fg1="#edf2f7",
        fg2="#c2ccd8",
        fg3="#98a3b0",
        fg4="#818d9b",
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
        glow="#fbf3dc",
        glow_blend="normal",
        stars=((260.0, 313.5), (288.5, 286.0)),  # centres in the 680px art
    ),
}

# ── Motion ───────────────────────────────────────────────────────────────────
# Keyframes only define the hidden "from" state, so any renderer that ignores
# animation still shows the finished poster.
INNER_PERIOD_S = 4.0145  # Spica Aa-Ab orbit is 4.0145 days; one second per day
BREATHS = 8              # then the stars rest: browsers repaint the whole SVG on every
                         # frame while anything in it moves, so nothing loops forever
MOTION_CSS = (
    "@keyframes rule{from{transform:scaleX(0)}}"
    "@keyframes stem{from{transform:scaleY(0)}}"
    "@keyframes soak{from{opacity:0}}"
    ".rule{transform-box:fill-box;transform-origin:0 50%;animation:rule 1s cubic-bezier(.3,.6,.2,1) backwards}"
    ".stem{transform-box:fill-box;transform-origin:50% 100%;animation:stem .4s cubic-bezier(.2,.8,.2,1) backwards}"
    ".type{animation-delay:1.2s;animation-duration:1.6s}"
    ".soak{animation:soak 1.1s .6s ease-out backwards}"
    "@media (prefers-reduced-motion:reduce){.rule,.stem,.soak{animation:none}.sky{display:none}}"
)

DEFAULT_STATS = {
    "updated_at": datetime.datetime.now(TZ_SHANGHAI).strftime("%Y.%m.%d"),
    "commits_1y": 0,
    "repos": 0,
    "active_days_60d": 0,
    "daily_60d": [0] * 60,
    "away_days": 0,
    "returned_after": 0,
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


def absence(days):
    """(full days since the last contribution, length of the gap a fresh return just ended)."""
    def trailing_zeros(seq):
        n = 0
        while n < len(seq) and seq[-1 - n] == 0:
            n += 1
        return n

    # Today is still in progress, so an empty today does not count as a day away
    away = trailing_zeros(days[:-1]) if days and days[-1] == 0 else 0
    gap = 0
    if away == 0:
        for back in (1, 2):  # the first day back was today or yesterday
            if len(days) > back and days[-back] > 0:
                gap = max(gap, trailing_zeros(days[:-back]))
    return away, gap if gap >= AWAY_NOTES else 0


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
        away, gap = absence(days)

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
            "away_days": away,
            "returned_after": gap,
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
        # Preserve Raleway's lining numerals (lnum), Caveat's alternating letterforms
        # (calt), and kerning
        args.append("--layout-features=lnum,kern,calt")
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


def hand_ruled_line(x1, x2, y, color, seed=1.0, sw=0.85, op=0.75, cls=""):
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
    attr = f' class="{cls}"' if cls else ""
    return f'<path{attr} d="M{" L".join(top)} L{" L".join(reversed(bot))} Z" fill="{color}" opacity="{op}"/>'


def grain(px, seed, amp):
    """Fine paper-tooth jitter, baked into outlines so the SVG needs no live filters.

    Filters would be recomputed on every repaint while the stars are breathing.
    """
    return amp * (0.65 * smooth_noise(px * 0.21, seed) + 0.35 * smooth_noise(px * 0.55, seed + 3.7))


def brush_bar_path(x, y, w, h, seed=1.0, rough=0.65, tooth=0.9):
    """Organic hand-brushed horizontal watercolor stroke polygon."""
    steps = max(8, int(w / 2))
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
        nt = smooth_noise(u * 6.5, seed) * rough + grain(px, seed + 51.0, tooth)
        nb = smooth_noise(u * 6.5, seed + 19.4) * rough + grain(px, seed + 67.0, tooth)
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


def spica_pass(now=None):
    """Rise, transit and set of Spica over Shanghai for the coming night (Asia/Shanghai).

    Picks the pass whose transit falls closest to the next local midnight.
    """
    lat, lon = 31.02, 121.43
    now = (now or datetime.datetime.now(datetime.timezone.utc)).astimezone(TZ_SHANGHAI)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0) + datetime.timedelta(days=1)
    days = midnight.timestamp() / 86400.0 + 2440587.5 - 2451545.0  # since J2000.0
    # J2000 position carried to date with annual precession
    ra0, dec0 = 201.29825, -11.16132
    yrs = days / 365.25
    ra = ra0 + yrs * (46.1244 + 20.0431 * math.sin(math.radians(ra0)) * math.tan(math.radians(dec0))) / 3600.0
    dec = dec0 + yrs * 20.0431 * math.cos(math.radians(ra0)) / 3600.0
    # Horizon crossing at -0.567 deg accounts for standard atmospheric refraction
    p, q = math.radians(lat), math.radians(dec)
    half = math.degrees(math.acos(
        (math.sin(math.radians(-0.567)) - math.sin(p) * math.sin(q)) / (math.cos(p) * math.cos(q))
    ))
    rate = 360.98564736629  # sidereal degrees per solar day
    lst = 280.46061837 + rate * days + lon
    to_transit = (ra - lst + 180.0) % 360.0 - 180.0
    return tuple(
        midnight + datetime.timedelta(days=(to_transit + off) / rate) for off in (-half, 0.0, half)
    )


def fmt_hm(dt):
    return (dt + datetime.timedelta(seconds=30)).strftime("%H:%M")


def log_entry(stats, now=None):
    """Today's line from the machine, or None while its human is around."""
    now = (now or datetime.datetime.now(datetime.timezone.utc)).astimezone(TZ_SHANGHAI)
    away, gap = stats.get("away_days", 0), stats.get("returned_after", 0)
    if away < AWAY_NOTES and not gap:
        return None
    with io.open(LOGBOOK_PATH, encoding="utf-8") as f:
        book = json.load(f)
    if away < AWAY_NOTES:
        away, pool = 0, book["returned"]
    else:
        pool = book["early" if away < AWAY_VOICE else "middle" if away < AWAY_ALONE else "late"]
    # Walking the pool by date gives a new line every day and a new order every absence
    line = (book["milestones"].get(str(away)) if away else None) or pool[now.toordinal() % len(pool)]
    return f"DAY {away}", line.format(
        days=away, gap=gap, rise=fmt_hm(spica_pass(now)[0]), illum=round(lunar_phase(now)[2] * 100),
        repos=stats.get("repos", 0), commits=stats.get("commits_1y", 0),
    )


def wrap_text(cls, s, width):
    """Wrap to a pixel width, preferring to break between sentences."""
    if measure_text(cls, s) <= width:
        return [s]
    splits = [(s[:m.start()], s[m.end():]) for m in re.finditer(r"(?<=[.!?]) ", s)]
    best = min(splits, key=lambda h: max(map(len, h)), default=None)
    if best and all(measure_text(cls, h) <= width for h in best):
        return list(best)
    lines = [""]
    for word in s.split():
        joined = f"{lines[-1]} {word}".strip()
        if measure_text(cls, joined) <= width:
            lines[-1] = joined
        else:
            lines.append(word)
    return lines


def drained(t, away):
    """Theme with its pigment greying out over a long absence."""
    k = min(1.0, max(0.0, (away - AWAY_NOTES + 1) / (AWAY_ALONE - AWAY_NOTES)))
    out = dict(t)
    for key in ("s1", "s2", "s3", "s4", "wash", "lunar_lit"):
        rgb = [int(t[key][i:i + 2], 16) for i in (1, 3, 5)]
        grey = 0.30 * rgb[0] + 0.59 * rgb[1] + 0.11 * rgb[2]
        out[key] = "#" + "".join(f"{round(c + (grey - c) * k):02x}" for c in rgb)
    return out


def breathing_stars(t):
    """Inner binary brightening in antiphase, half an orbit apart (art pixel space)."""
    out = []
    for (x, y), r, begin, count in zip(t["stars"], (62, 30), (0, INNER_PERIOD_S / 2), (BREATHS, BREATHS - 1)):
        out.append(
            f'    <circle cx="{x}" cy="{y}" r="{r}" fill="url(#glow)" opacity="0"'
            f' style="mix-blend-mode:{t["glow_blend"]}"><animate attributeName="opacity" values="0;1;0"'
            f' dur="{INNER_PERIOD_S:g}s" begin="{begin:g}s" repeatCount="{count}" keyTimes="0;.5;1"'
            f' calcMode="spline" keySplines=".45 0 .55 1;.45 0 .55 1"/></circle>'
        )
    return out


def painted_lunar(cx, cy, r, frac, t):
    out = ["  <g>"]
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
        css.append(MOTION_CSS)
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
    away, entry = stats.get("away_days", 0), log_entry(stats)
    if away >= AWAY_NOTES:
        t = drained(t, away)
    if away >= AWAY_VOICE:
        t.update(glow=t["lamp"], glow_blend="normal")
    label = (
        f"{COPY['name']} — {COPY['lead']}. "
        + " ".join(COPY["prose"])
        + (f" {entry[0]}: {entry[1]}" if entry else "")
        + f" ({stats['commits_1y']} commits, {stats['repos']} repositories)."
    )
    d = Doc(880, 566, label)

    # ── Left Editorial Column (x: 0..450) ──
    rise, transit, sets = spica_pass()
    d.text("kicker", 1, 50, COPY["kicker"].format(rise=fmt_hm(rise), transit=fmt_hm(transit), set=fmt_hm(sets)))
    # Autohinters size a font by its lowercase; keep one in the all-caps mono subset
    # so the small caps text renders at a steady height
    d.used[("mono", 400)].add("c")
    d.text("display", -2, 124, COPY["name"])
    if away >= AWAY_VOICE:
        d.text("voice", 2, 164, VOICE[AWAY_ALONE if away >= AWAY_ALONE else AWAY_VOICE])
    else:
        d.text("lead", 1, 165, COPY["lead"])
    if away < AWAY_ALONE:
        for idx, line in enumerate(COPY["prose"]):
            d.text("prose", 1, 272 + idx * 29, line)
    if entry:
        alone = away >= AWAY_ALONE
        cls, ly, lead = ("logbig", 278, 27) if alone else ("log", 361, 20)
        lines = wrap_text(cls, entry[1], 470)
        d.text("microb", 1, ly - (28 if alone else 22), entry[0])
        # Typed out once, one character per step
        d.add_def('<clipPath id="typed">' + "".join(
            f'<rect class="rule type" style="animation-delay:{1.2 + 1.6 * i:g}s;'
            f'animation-timing-function:steps({len(line)})" x="0" y="{ly + (i - 0.75) * lead:g}"'
            f' width="{measure_text(cls, line) + 4:.1f}" height="{lead}"/>'
            for i, line in enumerate(lines)
        ) + "</clipPath>")
        d.add('  <g clip-path="url(#typed)">')
        for i, line in enumerate(lines):
            d.text(cls, 2, ly + i * lead, line)
        d.add("  </g>")

    # ── Right Borderless Watercolor Artwork (transparent RGBA WebP, zero seams!) ──
    ix, iy, iw, ih = 508, -8, 384, 384
    d.add('  <g style="isolation:isolate">')  # keeps the glow's blending local to the artwork
    # Away, the paint fades but the linework stays: the drawing is what the machine keeps
    paint = 0.92 * math.exp(-(away - AWAY_NOTES + 1) / 10.0) if away >= AWAY_NOTES else 1.0
    for layer, op in ((t["art"], paint), (t["line"], 1.0 if paint < 1.0 else 0.0)):
        if op <= 0:
            continue
        with io.open(os.path.join(ART_DIR, layer), "rb") as f:
            art_b64 = base64.b64encode(f.read()).decode("ascii")
        fade = f' opacity="{op:.2f}"' if op < 1.0 else ""
        d.add(
            f'  <image{fade} href="data:image/webp;base64,{art_b64}" x="{ix}" y="{iy}" '
            f'width="{iw}" height="{ih}" preserveAspectRatio="xMidYMid meet"/>'
        )
    d.add_def(
        f'<radialGradient id="glow"><stop offset="0" stop-color="{t["glow"]}" stop-opacity=".85"/>'
        f'<stop offset=".4" stop-color="{t["glow"]}" stop-opacity=".32"/>'
        f'<stop offset="1" stop-color="{t["glow"]}" stop-opacity="0"/></radialGradient>'
    )
    place = f'transform="translate({ix} {iy}) scale({iw / 680:.5f})"'
    if away >= AWAY_VOICE:  # the lamp stays on after the breathing stops
        (lx, ly_), _ = t["stars"]
        d.add(f'  <circle {place} cx="{lx}" cy="{ly_}" r="62" fill="url(#glow)" opacity=".6"/>')
    d.add(f'  <g class="sky" {place}>')
    for line in breathing_stars(t):
        d.add(line)
    d.add("  </g></g>")
    d.text("micro", f"{ix + iw / 2:.1f}", 352, COPY["fig"], anchor="middle")

    # ── Bottom Unified Watercolor & Dip-Pen Telemetry Band (y: 404..566) ──
    oy = 404
    right_x = 544.0
    rw = 880.0 - right_x

    # Hand-inked horizontal divider
    d.add("  " + hand_ruled_line(0, 880, oy + 0.8, t["line1"], seed=12.0, sw=0.85, op=0.75, cls="rule"))

    # Left: 3-Layer Watercolor Language Wash Bar (x: 0..436)
    d.text("microb", 0, oy + 27, "LANGUAGES")

    langs = stats.get("languages") or DEFAULT_STATS["languages"]
    palette = [t["s1"], t["s2"], t["s3"], t["s4"]]
    gap = 5.5
    total_w = 436.0 - gap * max(0, len(langs) - 1)
    cur_x = 0.0
    leg_x = 0.0
    # One brush pass reveals the whole bar left to right
    d.add_def(
        f'<clipPath id="brush"><rect class="rule" style="animation-delay:.35s"'
        f' x="-6" y="{oy + 32}" width="450" height="24"/></clipPath>'
    )
    bars = []
    for idx, (lang_name, pct) in enumerate(langs[:4]):
        col = palette[min(idx, len(palette) - 1)]
        w = max(8.0, total_w * (pct / 100.0))
        d_bleed = brush_bar_path(cur_x - 1.0, oy + 40.0, w + 2.0, 8.2, seed=31.0 + idx * 5.1, rough=0.95, tooth=1.1)
        d_core = brush_bar_path(cur_x, oy + 41.2, w, 5.6, seed=41.0 + idx * 5.1, rough=0.65)
        bars.append(f'    <path d="{d_bleed}" fill="{col}" opacity="0.22"/>')
        bars.append(f'    <path d="{d_core}" fill="{col}" opacity="0.76"/>')
        bars.append(f'    <path d="{d_core}" fill="none" stroke="{col}" stroke-width="0.65" opacity="0.55"/>')
        cur_x += w + gap

        # Watercolor drop + optically exact <tspan> legend spacing (never collides!)
        drop_d = organic_dot(leg_x + 3.4, oy + 67.5, 3.6, seed=60.0 + idx * 4.1)
        d.add(f'  <path d="{drop_d}" fill="{col}" opacity="0.82"/>')
        pct_str = f"{pct}%"
        d.used.setdefault((TYPE["legn"][0], TYPE["legn"][1]), set()).update(lang_name)
        d.used.setdefault((TYPE["legp"][0], TYPE["legp"][1]), set()).update(pct_str)
        d.add(
            f'  <text class="legn" x="{leg_x + 12.0:.1f}" y="{oy + 72}">'
            f'{esc(lang_name)}<tspan class="legp" dx="6">{esc(pct_str)}</tspan></text>'
        )
        leg_x += 12.0 + measure_text("legn", lang_name) + 6.0 + measure_text("legp", pct_str) + 20.0

    d.add('  <g clip-path="url(#brush)">')
    for line in bars:
        d.add(line)
    d.add("  </g>")

    # Right: 60-Day Dip-Pen Ink Tally + Flowing Watercolor Envelope Wash
    d.text("microb", int(right_x), oy + 27, "ACTIVITY · 60D")

    pulse = stats.get("daily_60d") or [0] * 60
    if len(pulse) < 2:
        pulse = [0] * 60
    max_p = max(pulse) or 1
    step = rw / (len(pulse) - 1)

    crest = []
    for i in range(len(pulse)):
        lo, hi = max(0, i - 2), min(len(pulse), i + 3)
        avg_v = sum(pulse[lo:hi]) / (hi - lo)
        crest.append(oy + 58.2 - (2.0 + (avg_v / max_p) * 18.0) + smooth_noise(i * 0.45, 88.0) * 1.1)
    env_top = []
    for k in range((len(pulse) - 1) * 4 + 1):
        i, f = divmod(k / 4, 1.0)
        sx = right_x + (i + f) * step
        ey = crest[int(i)] * (1.0 - f) + crest[min(int(i) + 1, len(crest) - 1)] * f
        env_top.append(f"{sx:.1f} {ey + grain(sx, 91.0, 1.1):.2f}")
    wash_d = f"M{right_x:.1f} {oy + 59.2:.1f} L{' L'.join(env_top)} L880.0 {oy + 59.2:.1f} Z"
    d.add(f'  <path class="soak" d="{wash_d}" fill="{t["wash"]}" opacity="{t["wash_op"]}"/>')
    d.add("  " + hand_ruled_line(right_x - 2, 882, oy + 59.0, t["line1"], seed=53.0, sw=0.7, op=0.68))

    p_hi = max(1, math.ceil(max_p * 0.72))
    p_mid = max(1, math.ceil(max_p * 0.38))
    for i, v in enumerate(pulse):
        sx = right_x + i * step
        if v <= 0:
            dot_d = organic_dot(sx, oy + 58.2, 0.85, seed=300.0 + i * 1.9)
            d.add(f'  <path d="{dot_d}" fill="{t["line1"]}" opacity="0.85"/>')
        else:
            h = 3.5 + (v / max_p) * 20.5
            col = t["s1"] if v >= p_hi else (t["s2"] if v >= p_mid else t["s3"])
            d_stem = dip_pen_stem(sx, oy + 59.0, h, seed=400.0 + i * 2.7)
            d.add(
                f'  <path class="stem" style="animation-delay:{0.5 + i * 0.015:.3f}s" d="{d_stem}"'
                f' fill="{col}" opacity="0.92"/>'
            )

    # 3 Tabular Metrics
    c2 = right_x + round(rw * 0.38)
    c3 = right_x + round(rw * 0.72)
    d.text("metric", int(right_x), oy + 99, fmt_num(stats.get("commits_1y", 0)))
    d.text("micro", int(right_x), oy + 115, "COMMITS · 1Y")

    d.text("metric", int(c2), oy + 99, fmt_num(stats.get("repos", 0)))
    d.text("micro", int(c2), oy + 115, "REPOS")

    d.text("metric", int(c3), oy + 99, fmt_num(stats.get("active_days_60d", 0)))
    d.text("micro", int(c3), oy + 115, "ACTIVE DAYS")

    # Bottom Observatory Stamp (Live Shanghai Lunar Phase + Sync Date)
    _, frac, illum, phase_name = lunar_phase()
    d.add(painted_lunar(6.0, oy + 143.5, 5.5, frac, t))
    d.text("micro", 19, oy + 147.0, f"{COPY['location']} · {phase_name} · {int(round(illum * 100))}%")
    d.text("micro", 878, oy + 147.0, f"UPDATED {stats.get('updated_at', '')}", anchor="end")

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


def build_states(embed_fonts=True):
    """Write states.html: the poster as it would look after various absences."""
    stats, panes = load_stats(), []
    for title, away, gap in (
        ("DAY 0", 0, 0), ("DAY 3", 3, 0), ("DAY 12", 12, 0), ("DAY 30", 30, 0), ("BACK AFTER 12", 0, 12),
    ):
        daily = stats["daily_60d"]
        while daily and daily[-1] == 0:
            daily = daily[:-1]
        daily = daily + [0] * away if not gap else daily + [0] * gap + [4]
        daily = ([0] * 60 + daily)[-60:]
        sim = dict(stats, daily_60d=daily, active_days_60d=sum(1 for c in daily if c),
                   away_days=away, returned_after=gap)
        for theme in ("light", "dark"):
            svg = build_poster(theme, sim, embed_fonts=embed_fonts)
            src = base64.b64encode(svg.encode("utf-8")).decode("ascii")
            panes.append(
                f'<div class="pane {theme}"><p class="tag">{title}</p><div class="readme">'
                f'<img src="data:image/svg+xml;base64,{src}" alt="{title}"></div></div>'
            )
    style = PREVIEW[PREVIEW.index("<style>"):PREVIEW.index("</style>")].replace("{{", "{").replace("}}", "}")
    path = os.path.join(HERE, "states.html")
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write('<!doctype html><meta charset="utf-8"><title>Poster states</title>' + style + "</style>" + "".join(panes))
    return path


def main():
    parser = argparse.ArgumentParser(description="Build profile poster SVGs.")
    parser.add_argument("--fetch", action="store_true", help="Fetch live GitHub stats before rendering.")
    parser.add_argument("--no-fonts", action="store_true", help="Skip fetching/embedding webfonts (offline test).")
    parser.add_argument("--states", action="store_true", help="Only write states.html, simulating absences.")
    args = parser.parse_args()
    if args.states:
        print("wrote " + os.path.basename(build_states(embed_fonts=not args.no_fonts)))
        return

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
