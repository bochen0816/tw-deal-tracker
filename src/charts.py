"""價格圖表：線上價格走勢圖、會員護照期間圖。"""
from __future__ import annotations

from datetime import datetime

from site_config import esc, money


def svg_chart(points: list[tuple[str, float]], today: str, width: int = 640, height: int = 200) -> str:
    """階梯式價格走勢圖（價格維持到下一次變動）。"""
    if not points:
        return "<p class='muted'>尚無價格紀錄。</p>"
    pts = sorted(points)
    if pts[-1][0] < today:
        pts = pts + [(today, pts[-1][1])]
    if len(pts) == 1:
        pts = pts + [(today, pts[0][1])]
    d0 = datetime.strptime(pts[0][0], "%Y-%m-%d")
    d1 = datetime.strptime(pts[-1][0], "%Y-%m-%d")
    span = max((d1 - d0).days, 1)
    prices = [p for _, p in pts]
    lo, hi = min(prices), max(prices)
    pad = (hi - lo) * 0.15 or max(hi * 0.05, 1)
    lo, hi = lo - pad, hi + pad
    L, R, T, B = 70, 16, 14, 30
    W, H = width - L - R, height - T - B

    def y(v):
        return T + (hi - v) / (hi - lo) * H

    if d0 == d1:
        # 只有一天資料：畫一條從左到右的水平線（否則線段長度為 0 看不見）
        xs = [L, L + W]
    else:
        xs = [L + (datetime.strptime(ds, "%Y-%m-%d") - d0).days / span * W for ds, _ in pts]
    path = [f"M{xs[0]:.1f},{y(pts[0][1]):.1f}"]
    for xv, (_, v) in zip(xs[1:], pts[1:]):
        path.append(f"H{xv:.1f}V{y(v):.1f}")
    mn, mx = min(prices), max(prices)
    labels = [(mx, money(mx))] if mn == mx else [(mx, money(mx)), (mn, money(mn))]
    ylab = "".join(
        f"<text x='{L - 8}' y='{y(v) + 4:.1f}' text-anchor='end' class='ax'>{esc(t)}</text>"
        f"<line x1='{L}' x2='{L + W}' y1='{y(v):.1f}' y2='{y(v):.1f}' class='grid'/>" for v, t in labels
    )
    xlab = (f"<text x='{L}' y='{height - 8}' class='ax'>{esc(pts[0][0])}</text>"
            f"<text x='{L + W}' y='{height - 8}' text-anchor='end' class='ax'>{esc(pts[-1][0])}</text>")
    return (f"<svg viewBox='0 0 {width} {height}' class='chart' role='img' aria-label='價格走勢圖'>"
            f"{ylab}{xlab}<path d='{''.join(path)}' class='line'/></svg>")


def svg_periods(rows: list[dict], today: str, width: int = 640, height: int = 170) -> str:
    """會員護照每一期畫成一段橫線（期間外沒有官方賣場價格，所以留白），虛線是原價，直線標出今天。"""
    rows = [r for r in rows if r.get("sd") and r.get("ed")]
    if not rows:
        return ""
    d = lambda s: datetime.strptime(s, "%Y-%m-%d")
    d0 = min(d(r["sd"]) for r in rows)
    d1 = max([d(r["ed"]) for r in rows] + [d(today)])
    span = max((d1 - d0).days, 1)
    bases = [r["b"] for r in rows if r.get("b")]
    prices = [r["p"] for r in rows] + bases
    lo, hi = min(prices), max(prices)
    pad = (hi - lo) * 0.2 or max(hi * 0.05, 1)
    lo, hi = lo - pad, hi + pad
    L, R, T, B = 70, 16, 14, 30
    W, H = width - L - R, height - T - B
    x = lambda s: L + (d(s) - d0).days / span * W
    y = lambda v: T + (hi - v) / (hi - lo) * H
    out = []
    if bases:
        b = max(bases)
        out.append(f"<line x1='{L}' x2='{L + W}' y1='{y(b):.1f}' y2='{y(b):.1f}' class='base'/>"
                   f"<text x='{L - 8}' y='{y(b) + 4:.1f}' text-anchor='end' class='ax'>原價 {esc(money(b))}</text>")
    for r in rows:
        x0, x1 = x(r["sd"]), max(x(r["ed"]), x(r["sd"]) + 4)
        out.append(f"<line x1='{x0:.1f}' x2='{x1:.1f}' y1='{y(r['p']):.1f}' y2='{y(r['p']):.1f}' class='seg'/>"
                   f"<text x='{x0:.1f}' y='{y(r['p']) - 8:.1f}' class='ax'>{esc(money(r['p']))}</text>")
    tx = x(today)
    out.append(f"<line x1='{tx:.1f}' x2='{tx:.1f}' y1='{T}' y2='{T + H}' class='today'/>"
               f"<text x='{tx:.1f}' y='{height - 8}' text-anchor='middle' class='ax'>今天</text>")
    if tx - L > 70:   # 標籤太近會重疊，就只留「今天」
        out.append(f"<text x='{L}' y='{height - 8}' class='ax'>{esc(d0.strftime('%Y-%m-%d'))}</text>")
    if L + W - tx > 70:
        out.append(f"<text x='{L + W}' y='{height - 8}' text-anchor='end' class='ax'>{esc(d1.strftime('%Y-%m-%d'))}</text>")
    return (f"<svg viewBox='0 0 {width} {height}' class='chart' role='img' aria-label='會員護照特價期間圖'>"
            + "".join(out) + "</svg>")
