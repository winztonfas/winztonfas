#!/usr/bin/env python3
"""Generate GitHub-native animated stock-market contribution SVGs.

Reads real 52-week contribution data from ./contrib.json and produces:
  - gemini_dark.svg  (GitHub dark mode)
  - gemini_light.svg (GitHub light mode)

Pure SVG + CSS @keyframes + SMIL animations only (zero <script>, zero external assets).
Every number plotted and displayed comes directly from contrib.json.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape


ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "contrib.json"

WIDTH = 900
HEIGHT = 240

# Shared horizontal grid: 53 week columns aligned 1:1 across chart and heatmap.
COL_COUNT = 53
ROW_COUNT = 7
COL_STEP = 15
CELL_W = 11
CELL_H = 8
CELL_GAP_Y = 2
CELL_X_OFFSET = (COL_STEP - CELL_W) / 2  # 2px left/right inset inside 15px pitch
PLOT_X0 = 42  # Left edge of col 0 slot
PLOT_W = COL_COUNT * COL_STEP  # 795px
PLOT_X1 = PLOT_X0 + PLOT_W  # 837px

# Vertical layout bands
HEADER_H = 38
CHART_TOP = 47
CHART_BOT = 128
CHART_H = CHART_BOT - CHART_TOP  # 81px (ticks at 0, 30, 60, 90 land on exact integers)
Y_MAX = 90.0

MONTH_Y = 141
HEAT_TOP = 149
FOOTER_Y = 230

# Animation timing (seconds)
SWEEP_DUR = 12.0
SWEEP_END_FRAC = 0.88  # Sweeps W00 -> W52 over 0..0.88, dwells at ATH, fades cleanly.


THEMES: dict[str, dict[str, Any]] = {
    "dark": {
        "name": "dark",
        "bg": "#0d1117",
        "panel": "#090d12",
        "border": "#262c36",
        "divider": "#1d242e",
        "grid": "#1a222d",
        "text_primary": "#e6edf3",
        "text_secondary": "#8b949e",
        "text_muted": "#7d8590",
        "bull_body": "#2ea043",
        "bull_wick": "#3fb950",
        "bear_body": "#e5534b",
        "bear_wick": "#f85149",
        "flat": "#484f58",
        "line_close": "#3fb950",
        "line_glow": "#7ee787",
        "sma": "#58a6ff",
        "area_top": "#2ea043",
        "area_top_op": "0.24",
        "area_bot_op": "0.00",
        "ath_line": "#3fb950",
        "pill_bg": "#238636",
        "pill_text": "#ffffff",
        "delta_bg": "#15321e",
        "delta_border": "#2ea043",
        "delta_text": "#56d364",
        "hud_bg": "#0d1117",
        "hud_border": "#2a313c",
        "scan_line": "#58a6ff",
        "scan_band": "#58a6ff",
        "scan_band_op": "0.09",
        "scan_dot": "#58a6ff",
        "scan_dot_core": "#a5d6ff",
        "scan_dot_stroke": "#090d12",
        "levels": ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"],
        "cell_zero_stroke": "#1f2630",
        "level_glow": "#39d353",
        "live_dot": "#3fb950",
        "today_ring": "#7ee787",
        "shadow_pill": "#090d12",
    },
    "light": {
        "name": "light",
        "bg": "#ffffff",
        "panel": "#f6f8fa",
        "border": "#d0d7de",
        "divider": "#e1e6ec",
        "grid": "#e2e7ed",
        "text_primary": "#1f2328",
        "text_secondary": "#57606a",
        "text_muted": "#656d76",
        "bull_body": "#2da44e",
        "bull_wick": "#1a7f37",
        "bear_body": "#cf222e",
        "bear_wick": "#a40e26",
        "flat": "#8c959f",
        "line_close": "#1a7f37",
        "line_glow": "#2da44e",
        "sma": "#0969da",
        "area_top": "#2da44e",
        "area_top_op": "0.18",
        "area_bot_op": "0.00",
        "ath_line": "#1a7f37",
        "pill_bg": "#1a7f37",
        "pill_text": "#ffffff",
        "delta_bg": "#dafbe1",
        "delta_border": "#2da44e",
        "delta_text": "#116329",
        "hud_bg": "#ffffff",
        "hud_border": "#c8d1da",
        "scan_line": "#0969da",
        "scan_band": "#0969da",
        "scan_band_op": "0.08",
        "scan_dot": "#0969da",
        "scan_dot_core": "#54aeff",
        "scan_dot_stroke": "#ffffff",
        "levels": ["#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39"],
        "cell_zero_stroke": "#dfe3e8",
        "level_glow": "#216e39",
        "live_dot": "#1a7f37",
        "today_ring": "#1a7f37",
        "shadow_pill": "#ffffff",
    },
}


def load_and_validate() -> dict[str, Any]:
    raw = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    contributions = raw["contributions"]
    total = int(raw["total"]["lastYear"])
    computed_total = sum(int(c["count"]) for c in contributions)
    if computed_total != total:
        raise ValueError(f"Total mismatch: file={total}, sum={computed_total}")
    if len(contributions) < 365 or len(contributions) > 371:
        raise ValueError(f"Unexpected day count: {len(contributions)}")

    # Validate chronological continuity and levels
    prev_date = None
    for entry in contributions:
        cur_date = dt.date.fromisoformat(entry["date"])
        if prev_date is not None and (cur_date - prev_date).days != 1:
            raise ValueError(f"Date gap between {prev_date} and {cur_date}")
        if not (0 <= int(entry["level"]) <= 4):
            raise ValueError(f"Invalid level in {entry}")
        prev_date = cur_date

    first_date = dt.date.fromisoformat(contributions[0]["date"])
    if first_date.weekday() != 6:  # Sunday
        raise ValueError(f"Expected first day to be Sunday, got {first_date} ({first_date:%A})")

    return raw


def compute_series(raw: dict[str, Any]) -> dict[str, Any]:
    contribs = raw["contributions"]
    n = len(contribs)
    total = int(raw["total"]["lastYear"])
    user = str(raw.get("user", "winztonfas"))

    # Exact trailing 7-day rolling contribution sum at every day
    roll7 = [
        sum(int(contribs[j]["count"]) for j in range(max(0, i - 6), i + 1))
        for i in range(n)
    ]

    # Weekly OHLC derived purely from real trailing 7-day rolling commit sums
    candles: list[dict[str, Any]] = []
    for w in range(COL_COUNT):
        start = w * 7
        end = min(n, start + 7)
        if start >= n:
            break
        op = roll7[start - 1] if start > 0 else 0
        cl = roll7[end - 1]
        window = [op] + roll7[start:end]
        hi = max(window)
        lo = min(window)
        wk_sum = sum(int(contribs[j]["count"]) for j in range(start, end))
        wk_max_day = max(int(contribs[j]["count"]) for j in range(start, end))
        start_date = dt.date.fromisoformat(contribs[start]["date"])
        end_date = dt.date.fromisoformat(contribs[end - 1]["date"])
        candles.append(
            {
                "week": w,
                "start_date": start_date,
                "end_date": end_date,
                "open": op,
                "high": hi,
                "low": lo,
                "close": cl,
                "sum": wk_sum,
                "max_day": wk_max_day,
                "days": end - start,
            }
        )

    # 4-week simple moving average of weekly close
    sma4 = []
    for i in range(len(candles)):
        win = candles[max(0, i - 3) : i + 1]
        sma4.append(sum(c["close"] for c in win) / len(win))

    # Summary stats (all exact from contrib.json)
    active_days = sum(1 for c in contribs if int(c["count"]) > 0)
    peak_day = max(contribs, key=lambda c: int(c["count"]))
    peak_week = max(candles, key=lambda c: c["sum"])
    max_roll7 = max(roll7)
    end_roll7 = roll7[-1]
    prev_close = candles[-2]["close"]
    wow_delta = end_roll7 - prev_close

    cur_streak = best_streak = 0
    for c in contribs:
        if int(c["count"]) > 0:
            cur_streak += 1
            best_streak = max(best_streak, cur_streak)
        else:
            cur_streak = 0

    # Month label positions: first week containing the 1st of a month
    # (Skip leading partial Dec 2025 to avoid collision with Jan, or show cleanly.)
    months: list[tuple[int, str]] = []
    seen_ym: set[tuple[int, int]] = set()
    for w, cnd in enumerate(candles):
        d = cnd["start_date"]
        # Check if the 1st of a month falls in this week column (or col 0)
        for offset in range(cnd["days"]):
            cur = d + dt.timedelta(days=offset)
            ym = (cur.year, cur.month)
            if ym not in seen_ym and (cur.day == 1 or w == 0):
                seen_ym.add(ym)
                months.append((w, cur.strftime("%b").upper()))
                break

    # If col 0 and col 2 are both present ("DEC" and "JAN"), drop leading partial DEC
    # when fewer than 2 columns apart so labels never crowd.
    if len(months) >= 2 and months[1][0] - months[0][0] < 3:
        months = months[1:]

    return {
        "user": user,
        "total": total,
        "contribs": contribs,
        "days": n,
        "first_date": contribs[0]["date"],
        "last_date": contribs[-1]["date"],
        "roll7": roll7,
        "candles": candles,
        "sma4": sma4,
        "active_days": active_days,
        "peak_day": peak_day,
        "peak_week": peak_week,
        "max_roll7": max_roll7,
        "end_roll7": end_roll7,
        "prev_close": prev_close,
        "wow_delta": wow_delta,
        "cur_streak": cur_streak,
        "best_streak": best_streak,
        "months": months,
    }


def col_center_x(w: int) -> float:
    return PLOT_X0 + w * COL_STEP + COL_STEP / 2


def val_to_y(v: float) -> float:
    clamped = max(0.0, min(Y_MAX, v))
    return CHART_BOT - (clamped / Y_MAX) * CHART_H


def fmt(v: float) -> str:
    s = f"{v:.1f}"
    return s[:-2] if s.endswith(".0") else s


def smooth_monotone_cubic(
    points: list[tuple[float, float]],
) -> tuple[str, list[tuple[tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float]]]]:
    """Return SVG path and Bezier segments for a monotone-clamped cubic Hermite curve."""
    if len(points) < 2:
        return "", []
    n = len(points)
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    deltas = [(ys[i + 1] - ys[i]) / (xs[i + 1] - xs[i]) for i in range(n - 1)]
    m = [0.0] * n
    m[0] = deltas[0]
    m[-1] = deltas[-1]
    for i in range(1, n - 1):
        if deltas[i - 1] * deltas[i] <= 0:
            m[i] = 0.0
        else:
            m[i] = (deltas[i - 1] + deltas[i]) / 2.0
    for i in range(n - 1):
        if deltas[i] == 0.0:
            m[i] = 0.0
            m[i + 1] = 0.0
        else:
            a = m[i] / deltas[i]
            b = m[i + 1] / deltas[i]
            sq = a * a + b * b
            if sq > 9.0:
                tau = 3.0 / (sq ** 0.5)
                m[i] = tau * a * deltas[i]
                m[i + 1] = tau * b * deltas[i]

    parts = [f"M{fmt(xs[0])},{fmt(ys[0])}"]
    segments = []
    for i in range(n - 1):
        dx = xs[i + 1] - xs[i]
        p0 = (xs[i], ys[i])
        c1 = (xs[i] + dx / 3.0, max(CHART_TOP, min(CHART_BOT, ys[i] + m[i] * dx / 3.0)))
        c2 = (xs[i + 1] - dx / 3.0, max(CHART_TOP, min(CHART_BOT, ys[i + 1] - m[i + 1] * dx / 3.0)))
        p1 = (xs[i + 1], ys[i + 1])
        segments.append((p0, c1, c2, p1))
        parts.append(
            f"C{fmt(c1[0])},{fmt(c1[1])} {fmt(c2[0])},{fmt(c2[1])} {fmt(p1[0])},{fmt(p1[1])}"
        )
    return " ".join(parts), segments


def eval_cubic(
    p0: tuple[float, float],
    c1: tuple[float, float],
    c2: tuple[float, float],
    p1: tuple[float, float],
    u: float,
) -> tuple[float, float]:
    iu = 1.0 - u
    x = iu**3 * p0[0] + 3 * iu**2 * u * c1[0] + 3 * iu * u**2 * c2[0] + u**3 * p1[0]
    y = iu**3 * p0[1] + 3 * iu**2 * u * c1[1] + 3 * iu * u**2 * c2[1] + u**3 * p1[1]
    return x, y


def estimate_polyline_length(points: list[tuple[float, float]]) -> float:
    total = 0.0
    for i in range(len(points) - 1):
        dx = points[i + 1][0] - points[i][0]
        dy = points[i + 1][1] - points[i][1]
        total += (dx * dx + dy * dy) ** 0.5
    return total


def build_keytimes_and_values(
    candles: list[dict[str, Any]],
    segments: list[tuple[tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float]]],
) -> tuple[str, str, str, str, str]:
    """Build synchronized SMIL keyTimes/values for linear scanline & curve-locked tracer dot."""
    n = len(candles)
    # Scanline moves strictly linearly in X across weeks 0..n-1
    line_kt = [(i / (n - 1)) * SWEEP_END_FRAC for i in range(n)]
    line_xs = [col_center_x(i) for i in range(n)]
    line_kt.extend([0.965, 1.0])
    line_xs.extend([line_xs[-1], line_xs[0]])

    # Tracer dot samples 4 sub-steps per Bezier segment so it hugs the exact spline
    # while matching constant horizontal velocity with the vertical scanline.
    sub_steps = 4
    dot_kt: list[float] = []
    dot_xs: list[float] = []
    dot_ys: list[float] = []
    x0 = col_center_x(0)
    x_span = col_center_x(n - 1) - x0
    for seg in segments:
        p0, c1, c2, p1 = seg
        for s in range(sub_steps):
            u = s / sub_steps
            bx, by = eval_cubic(p0, c1, c2, p1, u)
            t = ((bx - x0) / x_span) * SWEEP_END_FRAC
            dot_kt.append(t)
            dot_xs.append(bx)
            dot_ys.append(by)
    end_x, end_y = segments[-1][3]
    dot_kt.extend([SWEEP_END_FRAC, 0.965, 1.0])
    dot_xs.extend([end_x, end_x, dot_xs[0]])
    dot_ys.extend([end_y, end_y, dot_ys[0]])

    line_kt_str = ";".join(f"{t:.4f}" for t in line_kt)
    line_dx_str = ";".join(f"{fmt(x)},0" for x in line_xs)
    dot_kt_str = ";".join(f"{t:.4f}" for t in dot_kt)
    dot_x_str = ";".join(fmt(x) for x in dot_xs)
    dot_y_str = ";".join(fmt(y) for y in dot_ys)
    return line_kt_str, line_dx_str, dot_kt_str, dot_x_str, dot_y_str


def render_svg(series: dict[str, Any], theme: dict[str, Any]) -> str:
    candles = series["candles"]
    sma4 = series["sma4"]
    contribs = series["contribs"]
    n_weeks = len(candles)

    close_pts = [(col_center_x(i), val_to_y(c["close"])) for i, c in enumerate(candles)]
    sma_pts = [(col_center_x(i), val_to_y(v)) for i, v in enumerate(sma4)]
    close_path, close_segs = smooth_monotone_cubic(close_pts)
    sma_path, _ = smooth_monotone_cubic(sma_pts)

    area_path = (
        f"{close_path} L{fmt(close_pts[-1][0])},{CHART_BOT} "
        f"L{fmt(close_pts[0][0])},{CHART_BOT} Z"
    )

    curve_len = estimate_polyline_length(close_pts) * 1.12
    dash_comet = 115
    dash_gap = max(900, int(curve_len) + 120)

    # Exact coordinates for live ATH / final close marker
    last_c = candles[-1]
    last_x = col_center_x(last_c["week"])
    last_y = val_to_y(last_c["close"])
    max_y = val_to_y(series["max_roll7"])

    line_kt_str, line_dx_str, dot_kt_str, dot_x_str, dot_y_str = build_keytimes_and_values(
        candles, close_segs
    )

    wow_sign = "+" if series["wow_delta"] >= 0 else ""
    wow_label = f"{wow_sign}{series['wow_delta']}"

    title_txt = escape(
        f"$WINZ GitHub Contribution Index — {series['total']} contributions ({series['first_date']} to {series['last_date']})"
    )
    desc_txt = escape(
        f"Animated stock-market candlestick and contribution heatmap for github.com/{series['user']}. "
        f"Total {series['total']} contributions across {series['days']} days; "
        f"trailing 7-day rolling sum {series['end_roll7']} ({wow_label} week-over-week); "
        f"peak week {series['peak_week']['sum']}; peak day {series['peak_day']['count']}; "
        f"current streak {series['cur_streak']} days, best {series['best_streak']} days."
    )

    # Build CSS inside <style> without <, >, or & characters for maximum XML safety.
    css = f"""
    .mono {{
      font-family: ui-monospace, 'SFMono-Regular', 'SF Mono', Menlo, Consolas, 'Liberation Mono', monospace;
    }}
    .sans {{
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif;
    }}
    .tabular {{
      font-variant-numeric: tabular-nums;
    }}
    @keyframes pulseRing {{
      0% {{ transform: scale(0.7); opacity: 0.78; }}
      75% {{ transform: scale(2.5); opacity: 0; }}
      100% {{ transform: scale(2.5); opacity: 0; }}
    }}
    @keyframes liveBreath {{
      0%, 100% {{ opacity: 1; }}
      50% {{ opacity: 0.42; }}
    }}
    @keyframes cometTravel {{
      0% {{ stroke-dashoffset: {dash_comet + 20}; opacity: 0; }}
      4% {{ opacity: 0.95; }}
      82% {{ stroke-dashoffset: -{int(curve_len) - 30}; opacity: 0.95; }}
      90% {{ stroke-dashoffset: -{int(curve_len) + 90}; opacity: 0; }}
      100% {{ stroke-dashoffset: -{int(curve_len) + 90}; opacity: 0; }}
    }}
    @keyframes burstGlow {{
      0%, 100% {{ opacity: 0.88; }}
      50% {{ opacity: 1; }}
    }}
    @keyframes liveCandlePulse {{
      0%, 100% {{ opacity: 1; }}
      50% {{ opacity: 0.78; }}
    }}
    @keyframes scanFade {{
      0% {{ opacity: 1; }}
      89% {{ opacity: 1; }}
      95% {{ opacity: 0; }}
      99% {{ opacity: 0; }}
      100% {{ opacity: 1; }}
    }}
    @keyframes todayHalo {{
      0%, 100% {{ opacity: 0.92; }}
      50% {{ opacity: 0.2; }}
    }}
    .ring-ath {{
      transform-box: fill-box;
      transform-origin: center;
      animation: pulseRing 2.4s cubic-bezier(0.2, 0.7, 0.3, 1) infinite;
    }}
    .ring-live {{
      transform-box: fill-box;
      transform-origin: center;
      animation: pulseRing 2.2s ease-out infinite;
    }}
    .dot-live {{
      animation: liveBreath 2.2s ease-in-out infinite;
    }}
    .comet {{
      stroke-dasharray: {dash_comet} {dash_gap};
      animation: cometTravel {SWEEP_DUR:.1f}s linear infinite;
    }}
    .scan-group {{
      animation: scanFade {SWEEP_DUR:.1f}s linear infinite;
    }}
    .cell-burst-a {{
      animation: burstGlow 3.2s ease-in-out infinite;
    }}
    .cell-burst-b {{
      animation: burstGlow 4.1s ease-in-out 0.9s infinite;
    }}
    .candle-live {{
      animation: liveCandlePulse 2.6s ease-in-out infinite;
    }}
    .today-outline {{
      animation: todayHalo 2.2s ease-in-out infinite;
    }}
    """

    out: list[str] = []
    out.append('<?xml version="1.0" encoding="UTF-8"?>')
    out.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
        f'viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-labelledby="svgTitle svgDesc">'
    )
    out.append(f"  <title id=\"svgTitle\">{title_txt}</title>")
    out.append(f"  <desc id=\"svgDesc\">{desc_txt}</desc>")

    # Defs: gradients, soft glow filters, plot clip path
    out.append("  <defs>")
    out.append(f"    <style type=\"text/css\">{css.strip()}</style>")
    out.append(
        '    <linearGradient id="areaGrad" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0%" stop-color="{theme["area_top"]}" stop-opacity="{theme["area_top_op"]}"/>'
        f'<stop offset="100%" stop-color="{theme["area_top"]}" stop-opacity="{theme["area_bot_op"]}"/>'
        "</linearGradient>"
    )
    out.append(
        '    <linearGradient id="scanWake" x1="0" y1="0" x2="1" y2="0">'
        f'<stop offset="0%" stop-color="{theme["scan_band"]}" stop-opacity="0"/>'
        f'<stop offset="100%" stop-color="{theme["scan_band"]}" stop-opacity="{theme["scan_band_op"]}"/>'
        "</linearGradient>"
    )
    out.append(
        '    <filter id="glowLine" x="-5%" y="-30%" width="110%" height="160%">'
        '<feGaussianBlur stdDeviation="2.2" result="blur"/>'
        '<feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>'
        "</filter>"
    )
    out.append(
        '    <filter id="glowDot" x="-120%" y="-120%" width="340%" height="340%">'
        '<feGaussianBlur stdDeviation="2.5" result="blur"/>'
        '<feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>'
        "</filter>"
    )
    out.append(
        f'    <clipPath id="plotClip"><rect x="{PLOT_X0}" y="{CHART_TOP - 2}" '
        f'width="{PLOT_W}" height="{CHART_H + 4}" rx="3"/></clipPath>'
    )
    out.append(
        f'    <clipPath id="scanClip"><rect x="{PLOT_X0 - 4}" y="{CHART_TOP - 4}" '
        f'width="{PLOT_W + 8}" height="{HEAT_TOP + ROW_COUNT * CELL_H + (ROW_COUNT - 1) * CELL_GAP_Y + 4 - (CHART_TOP - 4)}" rx="5"/></clipPath>'
    )
    out.append("  </defs>")

    # Outer card surface
    out.append(
        f'  <rect x="0.5" y="0.5" width="{WIDTH - 1}" height="{HEIGHT - 1}" rx="10" '
        f'fill="{theme["bg"]}" stroke="{theme["border"]}" stroke-width="1"/>'
    )

    # Subtle recessed chart & heatmap panel well
    out.append(
        f'  <rect x="{PLOT_X0 - 4}" y="{CHART_TOP - 4}" width="{PLOT_W + 8}" '
        f'height="{CHART_H + 8}" rx="5" fill="{theme["panel"]}" stroke="{theme["divider"]}" stroke-width="0.8"/>'
    )
    out.append(
        f'  <rect x="{PLOT_X0 - 4}" y="{HEAT_TOP - 4}" width="{PLOT_W + 8}" '
        f'height="{ROW_COUNT * CELL_H + (ROW_COUNT - 1) * CELL_GAP_Y + 8}" rx="5" '
        f'fill="{theme["panel"]}" stroke="{theme["divider"]}" stroke-width="0.8"/>'
    )

    # Header divider hairline
    out.append(
        f'  <line x1="16" y1="{HEADER_H}.5" x2="{WIDTH - 16}" y2="{HEADER_H}.5" '
        f'stroke="{theme["divider"]}" stroke-width="1"/>'
    )

    # ── TOP TERMINAL HEADER ───────────────────────────────────────────────
    out.append('  <g id="header">')
    # Live status pulse dot
    out.append(
        f'    <circle cx="24" cy="20" r="3.4" fill="none" stroke="{theme["live_dot"]}" '
        'stroke-width="1.2" class="ring-live"/>'
    )
    out.append(
        f'    <circle cx="24" cy="20" r="3.1" fill="{theme["live_dot"]}" class="dot-live"/>'
    )
    out.append(
        f'    <text x="36" y="24" class="mono" font-size="14" font-weight="700" '
        f'letter-spacing="0.4" fill="{theme["text_primary"]}">$WINZ</text>'
    )
    out.append(
        f'    <line x1="92" y1="12" x2="92" y2="27" stroke="{theme["border"]}" stroke-width="1"/>'
    )
    out.append(
        f'    <text x="103" y="22.5" class="mono" font-size="9" font-weight="600" '
        f'letter-spacing="1.0" fill="{theme["text_muted"]}">COMMIT INDEX · 52W</text>'
    )
    # Compact LIVE badge
    out.append(
        f'    <rect x="234" y="13" width="35" height="13" rx="3" '
        f'fill="{theme["delta_bg"]}" stroke="{theme["delta_border"]}" stroke-opacity="0.45" stroke-width="0.7"/>'
    )
    out.append(
        f'    <text x="251.5" y="22.5" text-anchor="middle" class="mono" font-size="7.5" '
        f'font-weight="700" letter-spacing="0.8" fill="{theme["delta_text"]}">LIVE</text>'
    )

    # Right KPI strip: 4 crisp institutional metrics with zero overlap
    kpis = [
        ("52W TOTAL", str(series["total"]), None, 434),
        ("7D ROLL", str(series["end_roll7"]), f"{wow_label}", 556),
        ("BEST WK", str(series["peak_week"]["sum"]), None, 704),
        ("STREAK", f"{series['cur_streak']}d", f"max {series['best_streak']}d", 808),
    ]
    sep_xs = [516, 672, 768]
    for sx in sep_xs:
        out.append(
            f'    <line x1="{sx}" y1="10" x2="{sx}" y2="28" stroke="{theme["divider"]}" stroke-width="1"/>'
        )
    for label, val, badge, kx in kpis:
        out.append(
            f'    <text x="{kx}" y="15.5" class="mono" font-size="7.2" font-weight="600" '
            f'letter-spacing="0.9" fill="{theme["text_muted"]}">{escape(label)}</text>'
        )
        out.append(
            f'    <text x="{kx}" y="29" class="mono tabular" font-size="13" font-weight="700" '
            f'fill="{theme["text_primary"]}">{escape(val)}</text>'
        )
        if badge:
            if badge.startswith("+") or badge.startswith("-"):
                bx = kx + 27
                bw = 42
                out.append(
                    f'    <rect x="{bx}" y="18.2" width="{bw}" height="13" rx="3" '
                    f'fill="{theme["delta_bg"]}" stroke="{theme["delta_border"]}" '
                    'stroke-opacity="0.45" stroke-width="0.7"/>'
                )
                out.append(
                    f'    <text x="{bx + 17}" y="27.4" text-anchor="middle" class="mono tabular" '
                    f'font-size="8" font-weight="700" fill="{theme["delta_text"]}">{escape(badge)}</text>'
                )
                # Pure SVG polygon arrow (avoids missing Unicode glyph boxes across renderers)
                tx, ty = bx + 33.5, 24.7
                if badge.startswith("+"):
                    pts = f"{tx},{ty - 2.6} {tx + 3.0},{ty + 2.4} {tx - 3.0},{ty + 2.4}"
                else:
                    pts = f"{tx},{ty + 2.6} {tx + 3.0},{ty - 2.4} {tx - 3.0},{ty - 2.4}"
                out.append(f'    <polygon points="{pts}" fill="{theme["delta_text"]}"/>')
            else:
                out.append(
                    f'    <text x="{kx + 24}" y="28.5" class="mono tabular" font-size="8.2" '
                    f'fill="{theme["text_muted"]}">{escape(badge)}</text>'
                )
    out.append("  </g>")

    # ── HORIZONTAL GRIDLINES & Y-AXIS TICKS ───────────────────────────────
    out.append('  <g id="grid">')
    for tick in (0, 30, 60, 90):
        gy = val_to_y(tick)
        stroke_op = "0.55" if tick == 0 else "0.9"
        dash = "" if tick == 0 else ' stroke-dasharray="2 3"'
        out.append(
            f'    <line x1="{PLOT_X0}" y1="{fmt(gy)}" x2="{PLOT_X1}" y2="{fmt(gy)}" '
            f'stroke="{theme["grid"]}" stroke-opacity="{stroke_op}" stroke-width="1"{dash}/>'
        )
        # Skip 90 tick label if live pill occupies the top right (prevents collision with 86 pill)
        if tick != 90:
            out.append(
                f'    <text x="{PLOT_X1 + 10}" y="{fmt(gy + 3)}" class="mono tabular" '
                f'font-size="8" fill="{theme["text_muted"]}">{tick}</text>'
            )

    # Subtle vertical quarterly guide lines
    for qw in (13, 26, 39):
        qx = col_center_x(qw)
        out.append(
            f'    <line x1="{fmt(qx)}" y1="{CHART_TOP}" x2="{fmt(qx)}" y2="{CHART_BOT}" '
            f'stroke="{theme["grid"]}" stroke-opacity="0.55" stroke-width="0.8" stroke-dasharray="2 4"/>'
        )

    # Left axis micro label
    out.append(
        f'    <text x="31" y="87.5" text-anchor="middle" class="mono" font-size="7" '
        f'font-weight="600" letter-spacing="0.9" fill="{theme["text_muted"]}" '
        'transform="rotate(-90 31 87.5)">7D SUM</text>'
    )
    out.append("  </g>")

    # ATH / current spot reference dashed line
    out.append(
        f'  <line x1="{PLOT_X0}" y1="{fmt(max_y)}" x2="{PLOT_X1}" y2="{fmt(max_y)}" '
        f'stroke="{theme["ath_line"]}" stroke-opacity="0.38" stroke-width="0.9" stroke-dasharray="3 3"/>'
    )

    # ── CHART PLOT LAYER (Clipped) ────────────────────────────────────────
    out.append('  <g id="chart" clip-path="url(#plotClip)">')

    # Soft vertical gradient area under the rolling 7D close curve
    out.append(f'    <path d="{area_path}" fill="url(#areaGrad)"/>')

    # Delicate rolling 7D close guide line behind candles so OHLC bodies read crisply
    out.append(
        f'    <path d="{close_path}" fill="none" stroke="{theme["line_close"]}" '
        'stroke-width="1.35" stroke-opacity="0.62" stroke-linecap="round" stroke-linejoin="round"/>'
    )

    # 4-week moving average trendline
    out.append(
        f'    <path d="{sma_path}" fill="none" stroke="{theme["sma"]}" '
        'stroke-width="1.2" stroke-opacity="0.76" stroke-dasharray="3.5 2.5" stroke-linecap="round"/>'
    )

    # Candles (Open/High/Low/Close of exact trailing 7-day rolling commit sums)
    out.append('    <g id="candles">')
    for i, c in enumerate(candles):
        cx = col_center_x(i)
        y_hi = val_to_y(c["high"])
        y_lo = val_to_y(c["low"])
        y_op = val_to_y(c["open"])
        y_cl = val_to_y(c["close"])
        is_last = i == n_weeks - 1
        cls_attr = ' class="candle-live"' if is_last else ""

        if c["close"] > c["open"]:
            body_col = theme["bull_body"]
            wick_col = theme["bull_wick"]
            body_op = "0.94"
        elif c["close"] < c["open"]:
            body_col = theme["bear_body"]
            wick_col = theme["bear_wick"]
            body_op = "0.90"
        else:
            body_col = theme["flat"]
            wick_col = theme["flat"]
            body_op = "0.75"

        top_y = min(y_op, y_cl)
        body_h = max(1.6, abs(y_cl - y_op))
        if abs(y_hi - y_lo) < 1.2:
            y_hi = max(CHART_TOP, top_y - 0.6)
            y_lo = min(CHART_BOT, top_y + body_h + 0.6)

        tip = (
            f"W{i:02d} ({c['start_date']:%Y-%m-%d} to {c['end_date']:%Y-%m-%d}) · "
            f"O {c['open']} H {c['high']} L {c['low']} C {c['close']} · "
            f"Week total: {c['sum']} commits"
        )
        out.append(f"      <g{cls_attr}>")
        out.append(f"        <title>{escape(tip)}</title>")
        out.append(
            f'        <line x1="{fmt(cx)}" y1="{fmt(y_hi)}" x2="{fmt(cx)}" y2="{fmt(y_lo)}" '
            f'stroke="{wick_col}" stroke-width="1.25" stroke-linecap="round"/>'
        )
        out.append(
            f'        <rect x="{fmt(cx - 3.6)}" y="{fmt(top_y)}" width="7.2" '
            f'height="{fmt(body_h)}" rx="1.2" fill="{body_col}" fill-opacity="{body_op}"/>'
        )
        out.append("      </g>")
    out.append("    </g>")

    # Animated traveling comet sheen glides cleanly along the exact 7D close path
    out.append(
        f'    <path d="{close_path}" fill="none" stroke="{theme["line_glow"]}" '
        'stroke-width="2.0" stroke-linecap="round" filter="url(#glowLine)" class="comet"/>'
    )

    # Peak breakout week callout placed cleanly in open air left of W44 (below ATH line)
    pw = series["peak_week"]
    pw_x = col_center_x(pw["week"])
    pw_y = val_to_y(pw["close"])
    out.append(
        f'    <line x1="{fmt(pw_x - 12)}" y1="{fmt(pw_y)}" x2="{fmt(pw_x - 4.5)}" y2="{fmt(pw_y)}" '
        f'stroke="{theme["text_muted"]}" stroke-opacity="0.6" stroke-width="0.8"/>'
    )
    out.append(
        f'    <text x="{fmt(pw_x - 15)}" y="{fmt(pw_y + 2.5)}" text-anchor="end" '
        f'class="mono tabular" font-size="7.4" font-weight="600" '
        f'fill="{theme["text_muted"]}">W{pw["week"]} · {pw["close"]}</text>'
    )
    # Summer wave subtle marker (W27: 23)
    w27 = candles[27]
    out.append(
        f'    <text x="{fmt(col_center_x(27))}" y="{fmt(val_to_y(w27["high"]) - 6)}" '
        f'text-anchor="middle" class="mono tabular" font-size="7" '
        f'fill="{theme["text_muted"]}">{w27["high"]}</text>'
    )

    out.append("  </g>")

    # ── LIVE ATH SPOT DOT + RIGHT QUOTE PILL ──────────────────────────────
    out.append('  <g id="athMarker">')
    out.append(
        f'    <circle cx="{fmt(last_x)}" cy="{fmt(last_y)}" r="4" fill="none" '
        f'stroke="{theme["today_ring"]}" stroke-width="1.3" class="ring-ath"/>'
    )
    out.append(
        f'    <circle cx="{fmt(last_x)}" cy="{fmt(last_y)}" r="3.2" '
        f'fill="{theme["line_glow"]}" stroke="{theme["shadow_pill"]}" stroke-width="1.2" '
        'filter="url(#glowDot)"/>'
    )
    # Right-axis live price pill (TradingView style; triangle overlaps rect by 1px to avoid seam)
    pill_x = PLOT_X1 + 6
    pill_y = max(CHART_TOP - 4, min(CHART_BOT - 14, last_y - 8.5))
    out.append(
        f'    <polygon points="{pill_x},{fmt(last_y)} {pill_x + 5.5},{fmt(last_y - 4.2)} '
        f'{pill_x + 5.5},{fmt(last_y + 4.2)}" fill="{theme["pill_bg"]}"/>'
    )
    out.append(
        f'    <rect x="{pill_x + 4}" y="{fmt(pill_y)}" width="40" height="17" rx="3.5" '
        f'fill="{theme["pill_bg"]}"/>'
    )
    out.append(
        f'    <text x="{pill_x + 24}" y="{fmt(pill_y + 11.4)}" text-anchor="middle" '
        f'class="mono tabular" font-size="9.5" font-weight="700" '
        f'fill="{theme["pill_text"]}">{series["end_roll7"]}</text>'
    )
    # Subtle ATH tag beneath pill
    out.append(
        f'    <text x="{pill_x + 24}" y="{fmt(pill_y + 24.5)}" text-anchor="middle" '
        f'class="mono" font-size="6.4" font-weight="700" letter-spacing="0.6" '
        f'fill="{theme["bull_wick"]}">ATH</text>'
    )
    out.append("  </g>")

    # ── MONTH AXIS STRIP ──────────────────────────────────────────────────
    out.append('  <g id="months">')
    for mw, mlabel in series["months"]:
        mx = PLOT_X0 + mw * COL_STEP + 2
        out.append(
            f'    <text x="{fmt(mx)}" y="{MONTH_Y}" class="mono" font-size="8" '
            f'font-weight="600" letter-spacing="0.4" fill="{theme["text_muted"]}">{mlabel}</text>'
        )
    out.append("  </g>")

    # ── 53 × 7 CONTRIBUTION HEATMAP MATRIX ────────────────────────────────
    out.append('  <g id="heatmap">')
    # Day-of-week labels (Mon=1, Wed=3, Fri=5)
    for row_idx, day_lbl in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        ry = HEAT_TOP + row_idx * (CELL_H + CELL_GAP_Y) + CELL_H - 1.2
        out.append(
            f'    <text x="{PLOT_X0 - 9}" y="{fmt(ry)}" text-anchor="end" class="mono" '
            f'font-size="7.5" fill="{theme["text_muted"]}">{day_lbl}</text>'
        )

    last_day_idx = len(contribs) - 1
    for idx, entry in enumerate(contribs):
        w = idx // 7
        r = idx % 7
        cnt = int(entry["count"])
        lvl = int(entry["level"])
        cx = PLOT_X0 + w * COL_STEP + CELL_X_OFFSET
        cy = HEAT_TOP + r * (CELL_H + CELL_GAP_Y)
        fill = theme["levels"][lvl]
        stroke_attr = (
            f' stroke="{theme["cell_zero_stroke"]}" stroke-width="0.6"'
            if lvl == 0
            else ""
        )
        cls_attr = ""
        if lvl >= 3:
            cls_attr = ' class="cell-burst-a"' if idx % 2 == 0 else ' class="cell-burst-b"'
        word = "contribution" if cnt == 1 else "contributions"
        tip = f"{entry['date']}: {cnt} {word}"
        out.append(
            f'    <rect x="{fmt(cx)}" y="{fmt(cy)}" width="{CELL_W}" height="{CELL_H}" '
            f'rx="2" fill="{fill}"{stroke_attr}{cls_attr}><title>{escape(tip)}</title></rect>'
        )
        if idx == last_day_idx:
            # Pulsing highlight ring on final day (2026-12-25)
            out.append(
                f'    <rect x="{fmt(cx - 1)}" y="{fmt(cy - 1)}" width="{CELL_W + 2}" '
                f'height="{CELL_H + 2}" rx="2.6" fill="none" stroke="{theme["today_ring"]}" '
                'stroke-width="1.1" class="today-outline"/>'
            )
    out.append("  </g>")

    # ── SYNCHRONIZED TERMINAL SCANLINE + TRACER BEAD ──────────────────────
    heat_bot = HEAT_TOP + ROW_COUNT * CELL_H + (ROW_COUNT - 1) * CELL_GAP_Y
    out.append('  <g id="scanner" class="scan-group" clip-path="url(#scanClip)" pointer-events="none">')
    out.append(
        f'    <g transform="translate({fmt(col_center_x(0))},0)">'
        f'<rect x="-34" y="{CHART_TOP - 2}" width="34" height="{heat_bot - CHART_TOP + 4}" '
        'fill="url(#scanWake)"/>'
        f'<line x1="0" y1="{CHART_TOP - 2}" x2="0" y2="{heat_bot + 2}" '
        f'stroke="{theme["scan_line"]}" stroke-opacity="0.58" stroke-width="1" stroke-dasharray="2 2"/>'
        f'<rect x="{fmt(-COL_STEP / 2 + 1)}" y="{HEAT_TOP - 1.5}" '
        f'width="{COL_STEP - 2}" height="{heat_bot - HEAT_TOP + 3}" rx="2.5" '
        f'fill="none" stroke="{theme["scan_line"]}" stroke-opacity="0.62" stroke-width="1"/>'
        f'<animateTransform attributeName="transform" type="translate" '
        f'values="{line_dx_str}" '
        f'keyTimes="{line_kt_str}" dur="{SWEEP_DUR:.1f}s" repeatCount="indefinite" calcMode="linear"/>'
        "</g>"
    )
    # Crisp filter-free double-circle tracer bead locked onto the exact Bezier close curve
    out.append(
        f'    <g transform="translate({fmt(close_pts[0][0])},{fmt(close_pts[0][1])})">'
        f'<circle cx="0" cy="0" r="6.2" fill="{theme["scan_dot"]}" fill-opacity="0.22"/>'
        f'<circle cx="0" cy="0" r="3.2" fill="{theme["scan_dot_core"]}" '
        f'stroke="{theme["scan_dot"]}" stroke-width="1.4"/>'
        f'<circle cx="0" cy="0" r="1.1" fill="{theme["scan_dot_stroke"]}" fill-opacity="0.85"/>'
        f'<animateTransform attributeName="transform" type="translate" '
        f'values="{";".join(f"{x},{y}" for x, y in zip(dot_x_str.split(";"), dot_y_str.split(";")))}" '
        f'keyTimes="{dot_kt_str}" dur="{SWEEP_DUR:.1f}s" repeatCount="indefinite" calcMode="linear"/>'
        "</g>"
    )
    out.append("  </g>")

    # ── LIVE DISCRETE OHLC READOUT HUD (Top-left open quadrant of chart) ──
    hud_x, hud_y, hud_w, hud_h = PLOT_X0 + 8, CHART_TOP + 5, 204, 21
    out.append('  <g id="ohlcHud">')
    out.append(
        f'    <rect x="{hud_x}" y="{hud_y}" width="{hud_w}" height="{hud_h}" rx="4" '
        f'fill="{theme["hud_bg"]}" fill-opacity="0.94" stroke="{theme["hud_border"]}" stroke-width="0.8"/>'
    )
    for i, c in enumerate(candles):
        init_op = "1" if i == 0 else "0"
        # Switch right as scanline enters week i's column (midpoint between i-1 and i)
        t_start = 0.0 if i == 0 else ((i - 0.5) / (n_weeks - 1)) * SWEEP_END_FRAC
        if i < n_weeks - 1:
            t_end = ((i + 0.5) / (n_weeks - 1)) * SWEEP_END_FRAC
            op_kt = f"0;{t_start:.4f};{t_end:.4f};1"
            op_vals = "0;1;0;0" if i > 0 else "1;1;0;0"
        else:
            op_kt = f"0;{t_start:.4f};0.965;1"
            op_vals = "0;1;1;0"
        dir_color = (
            theme["bull_wick"]
            if c["close"] > c["open"]
            else (theme["bear_wick"] if c["close"] < c["open"] else theme["text_muted"])
        )
        out.append(f'    <g opacity="{init_op}">')
        out.append(
            f'      <circle cx="{hud_x + 9.5}" cy="{hud_y + 10.5}" r="2.4" fill="{dir_color}"/>'
        )
        out.append(
            f'      <text x="{hud_x + 16.5}" y="{hud_y + 13.4}" '
            f'class="mono tabular" font-size="8" fill="{theme["text_muted"]}">'
            f'<tspan font-weight="700" fill="{theme["text_primary"]}">W{i:02d}</tspan>'
            f'<tspan dx="5" fill="{theme["text_secondary"]}">{c["start_date"]:%b %d}</tspan>'
            f'<tspan dx="7">O</tspan><tspan dx="2" fill="{theme["text_primary"]}">{c["open"]}</tspan>'
            f'<tspan dx="5.5">H</tspan><tspan dx="2" fill="{theme["text_primary"]}">{c["high"]}</tspan>'
            f'<tspan dx="5.5">L</tspan><tspan dx="2" fill="{theme["text_primary"]}">{c["low"]}</tspan>'
            f'<tspan dx="5.5">C</tspan><tspan dx="2" font-weight="700" fill="{dir_color}">{c["close"]}</tspan>'
            f'<tspan dx="6.5" fill="{theme["text_muted"]}" fill-opacity="0.45">|</tspan>'
            f'<tspan dx="5.5">WK</tspan><tspan dx="2.5" font-weight="600" fill="{theme["text_secondary"]}">{c["sum"]}</tspan>'
            "</text>"
        )
        out.append(
            f'      <animate attributeName="opacity" values="{op_vals}" keyTimes="{op_kt}" '
            f'dur="{SWEEP_DUR:.1f}s" repeatCount="indefinite" calcMode="discrete"/>'
        )
        out.append("    </g>")
    out.append("  </g>")

    # ── FOOTER / LEGEND BAR ───────────────────────────────────────────────
    out.append('  <g id="footer">')
    left_meta = (
        f"@{series['user']} · {series['first_date']} – {series['last_date']} · "
        f"{series['active_days']}/{series['days']} active days · "
        f"peak day {series['peak_day']['count']} ({series['peak_day']['date'][5:]})"
    )
    out.append(
        f'    <text x="{PLOT_X0 - 2}" y="{FOOTER_Y}" class="mono tabular" '
        f'font-size="8" fill="{theme["text_muted"]}">{escape(left_meta)}</text>'
    )

    # Chart legend
    lx = 556
    out.append(
        f'    <rect x="{lx}" y="{FOOTER_Y - 7}" width="5" height="7.5" rx="1" fill="{theme["bull_body"]}"/>'
    )
    out.append(
        f'    <text x="{lx + 8}" y="{FOOTER_Y}" class="mono" font-size="7.8" fill="{theme["text_muted"]}">Bull</text>'
    )
    out.append(
        f'    <rect x="{lx + 34}" y="{FOOTER_Y - 7}" width="5" height="7.5" rx="1" fill="{theme["bear_body"]}"/>'
    )
    out.append(
        f'    <text x="{lx + 42}" y="{FOOTER_Y}" class="mono" font-size="7.8" fill="{theme["text_muted"]}">Bear</text>'
    )
    out.append(
        f'    <line x1="{lx + 68}" y1="{FOOTER_Y - 3}" x2="{lx + 81}" y2="{FOOTER_Y - 3}" '
        f'stroke="{theme["sma"]}" stroke-width="1.4" stroke-dasharray="3 2"/>'
    )
    out.append(
        f'    <text x="{lx + 85}" y="{FOOTER_Y}" class="mono" font-size="7.8" fill="{theme["text_muted"]}">SMA4</text>'
    )
    out.append(
        f'    <line x1="{lx + 114}" y1="{FOOTER_Y - 3}" x2="{lx + 127}" y2="{FOOTER_Y - 3}" '
        f'stroke="{theme["line_close"]}" stroke-width="1.6"/>'
    )
    out.append(
        f'    <text x="{lx + 131}" y="{FOOTER_Y}" class="mono" font-size="7.8" fill="{theme["text_muted"]}">7D</text>'
    )

    # Heatmap Less..More scale
    sx = 735
    out.append(
        f'    <text x="{sx - 5}" y="{FOOTER_Y}" text-anchor="end" class="mono" '
        f'font-size="7.8" fill="{theme["text_muted"]}">Less</text>'
    )
    for lv, color in enumerate(theme["levels"]):
        stroke_attr = (
            f' stroke="{theme["cell_zero_stroke"]}" stroke-width="0.6"' if lv == 0 else ""
        )
        out.append(
            f'    <rect x="{sx + lv * 13}" y="{FOOTER_Y - 7}" width="10" height="8" '
            f'rx="1.8" fill="{color}"{stroke_attr}/>'
        )
    out.append(
        f'    <text x="{sx + 5 * 13 + 3}" y="{FOOTER_Y}" class="mono" '
        f'font-size="7.8" fill="{theme["text_muted"]}">More</text>'
    )
    out.append("  </g>")

    out.append("</svg>\n")
    return "\n".join(out)


def main() -> None:
    raw = load_and_validate()
    series = compute_series(raw)
    for mode, filename in (("dark", "gemini_dark.svg"), ("light", "gemini_light.svg")):
        svg = render_svg(series, THEMES[mode])
        out_path = ROOT / filename
        out_path.write_text(svg, encoding="utf-8")
        print(f"Wrote {out_path.name} ({len(svg):,} bytes)")


if __name__ == "__main__":
    main()
