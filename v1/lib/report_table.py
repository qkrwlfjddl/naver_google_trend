"""보고서 모양의 표 — 검색어 비교 표 · 연도별 비교 표.

  table_html(labels, data, cols)   기간(최근부터) × 검색어(· 출처) — 값 · 직전 기간 대비 (· 검색어1 대비 차이)
  year_table_html(df)              월(주차) × 연도(최근 해부터) — 값 · 'YYYY년 대비' (naver_trend._year_frame 모양)
Streamlit 을 쓰지 않는다 (tests/ 에서 가짜 값으로 시험) · CSS 는 inject() 로 한 번 넣는다.
"""
from __future__ import annotations

from html import escape

import pandas as pd

CSS = """<style>
.rt-box { resize: vertical; overflow: auto; min-height: 120px; border: 1px solid #E1E6EE; border-radius: 2px;
          background: #FFFFFF; margin: .2rem 0 .1rem; }
table.rt { border-collapse: separate; border-spacing: 0; font-size: .86rem; width: 100%; }
.rt th, .rt td { border-bottom: 1px solid #E8ECF2; border-right: 1px solid #EDF0F4; color: #172033;
                 padding: .3rem .4rem; text-align: center; white-space: nowrap; }
.rt th:last-child, .rt td:last-child { border-right: 0; }
.rt thead tr:first-child th { position: sticky; top: 0; z-index: 3; color: #FFFFFF; font-size: .85rem;
                              font-weight: 850; padding: .42rem; }
.rt thead tr:nth-child(2) th { position: sticky; top: 33px; z-index: 2; background: #F7F9FC; color: #172033;
                               font-size: .8rem; font-weight: 750; }
.rt thead th.gl { background: #F7F9FC !important; color: #172033 !important; position: sticky; left: 0; z-index: 4; }
.rt tbody td:first-child { position: sticky; left: 0; z-index: 1; background: #FFFFFF; font-weight: 800; }
.rt tbody tr:hover td { background: #F8FAFD; }
.rt tbody tr.summary td { background: #FFF8DE; font-weight: 800; }
.rt tbody tr.summary td:first-child { background: #FFF3BE; }
.rt td.cur { background: #FFF8F9; font-weight: 750; }
.rt th.c1, .rt td.c1 { background: #EAF2FD !important; }
.rt th.c2, .rt td.c2 { background: #E8F5EC !important; }
.rt tbody tr.summary td.c1 { background: #D5E5FA !important; }
.rt tbody tr.summary td.c2 { background: #D2EBDA !important; }
.rt .g { font-weight: 800; }
.rt .g.up { color: #D43B49; } .rt .g.down { color: #2E76D0; } .rt .g.flat { color: #68748A; }
.rt-hint { text-align: center; font-size: .7rem; color: #A0AAB8; margin: 2px 0 .4rem; }
</style>"""


def inject() -> None:
    import streamlit as st
    st.markdown(CSS, unsafe_allow_html=True)


def _num(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(f) else f


def val_txt(v) -> str:
    f = _num(v)
    if f is None:
        return "–"
    return f"{round(f):,}" if abs(f - round(f)) < 1e-9 else f"{f:.1f}"


def growth(cur, prev) -> float | None:
    c, p = _num(cur), _num(prev)
    if c is None or p is None or p == 0:
        return None
    return (c - p) / p * 100


def growth_span(cur, prev) -> str:
    g = growth(cur, prev)
    if g is None:
        return '<span class="g flat">–</span>'
    cls, arr = ("up", "▲") if g > 0 else (("down", "▼") if g < 0 else ("flat", ""))
    return f'<span class="g {cls}">{arr}{abs(g):.1f}%</span>'


def diff_span(cur, base) -> str:
    """검색어1 대비 차이 (상대값 차이 · 단위 p)."""
    c, b = _num(cur), _num(base)
    if c is None or b is None:
        return '<span class="g flat">–</span>'
    d = c - b
    cls = "up" if d > 0 else ("down" if d < 0 else "flat")
    return f'<span class="g {cls}">{d:+.1f}</span>'


BOX_H = 360                          # 표 처음 높이(px) — 넘치면 스크롤 · 아래 모서리를 끌어 늘린다


def _wrap(head: str, body: str, n_rows: int, min_w: int, max_h: int | None = None) -> str:
    """처음 높이 = 줄이 적으면 딱 맞게, 많으면 BOX_H (max_h 를 주면 그 값). 아래 모서리를 끌어 늘리거나 줄인다."""
    h = min(max_h or BOX_H, 33 * (n_rows + 2) + 18)
    return (f'<div class="rt-box" style="height:{h}px"><table class="rt" style="min-width:{min_w}px">'
            f'<thead>{head}</thead><tbody>{body}</tbody></table></div>'
            '<div class="rt-hint">↕ 아래 모서리를 끌어 높이 조절</div>')


def _mean(vals) -> float | None:
    xs = [f for f in (_num(v) for v in vals) if f is not None]
    return sum(xs) / len(xs) if xs else None


def table_html(labels: list[str], data: dict, cols: list[dict], first: str = "기간", max_h: int | None = None,
               newest_first: bool = True) -> str:
    """기간 × 줄 표. labels · data 는 오래된 순서 그대로 준다 (data = {key: 값 목록}).
    cols = [{key, top(머리 위 칸 · 같은 top 이 이어지면 합친다), color, sub(작은 머리 · 없으면 ''),
             vs(비교할 key · 없으면 None), vs_name}]
      → 칸 = 값 · 직전 기간 대비(바로 앞 기간과의 증감률) · (vs_name 대비 차이 = 값 − vs_name 값)
    newest_first = 최근 기간이 맨 위. 맨 위 '평균' 줄 = 기간 평균 (직전 기간 대비 칸은 비움 · 차이 칸은 평균끼리)."""
    width = {c["key"]: 2 + (1 if c.get("vs") else 0) for c in cols}
    groups: list[list] = []
    for c in cols:
        if groups and groups[-1][0] == c["top"]:
            groups[-1][2] += width[c["key"]]
        else:
            groups.append([c["top"], c.get("color", "#1A3A7A"), width[c["key"]]])
    head1 = f'<th class="gl" rowspan="2">{escape(first)}</th>' + "".join(
        f'<th colspan="{n}" style="background:{col}">{escape(t)}</th>' for t, col, n in groups)
    head2 = ""
    for c in cols:
        sub = f"{c['sub']} " if c.get("sub") else ""
        head2 += f'<th>{escape(sub)}값</th><th class="c1">{escape(sub)}직전 기간 대비</th>'
        if c.get("vs"):
            head2 += f'<th class="c2">{escape(str(c.get("vs_name") or ""))} 대비 차이</th>'

    def cells(i: int | None) -> str:
        out = []
        for c in cols:
            vals = data.get(c["key"]) or []
            if i is None:                                   # 평균 줄
                v = _mean(vals)
                out.append(f'<td class="cur">{val_txt(v)}</td><td class="c1"></td>')
                if c.get("vs"):
                    out.append(f'<td class="c2">{diff_span(v, _mean(data.get(c["vs"]) or []))}</td>')
                continue
            v = vals[i] if i < len(vals) else None
            p = vals[i - 1] if 0 < i <= len(vals) else None
            out.append(f'<td class="cur">{val_txt(v)}</td><td class="c1">{growth_span(v, p)}</td>')
            if c.get("vs"):
                b = (data.get(c["vs"]) or [None] * (i + 1))
                out.append(f'<td class="c2">{diff_span(v, b[i] if i < len(b) else None)}</td>')
        return "".join(out)

    idx = range(len(labels) - 1, -1, -1) if newest_first else range(len(labels))
    body = [f'<tr class="summary"><td>평균</td>{cells(None)}</tr>']
    body += [f"<tr><td>{escape(str(labels[i]))}</td>{cells(i)}</tr>" for i in idx]
    min_w = 110 + sum(width.values()) * 84
    return _wrap(f"<tr>{head1}</tr><tr>{head2}</tr>", "".join(body), len(body), min_w)


def compare_cols(names: list[str], colors: list[str], vs_first: bool = True) -> list[dict]:
    """검색어 비교 표 칸 — 검색어1 은 값 · 직전 기간 대비, 나머지는 + 검색어1 대비 차이."""
    return [{"key": n, "top": n, "color": colors[i % len(colors)], "sub": "",
             "vs": names[0] if (vs_first and i) else None, "vs_name": names[0]} for i, n in enumerate(names)]


YEAR_COLORS = ["#8C9BAE", "#2673D9", "#2F8B57", "#F1A22B", "#7556C8", "#00A3A3", "#C86BB0", "#E0658A",
               "#6B8E23", "#A0522D"]


def year_table_html(df: pd.DataFrame, max_h: int | None = None) -> str:
    """연도별 비교 표 — 세로 = 월(또는 월 · 주차), 가로 = 최근 해부터 (2026 · 2025 · 2024 …).
    해마다 값 · 'YYYY년 대비'(바로 전 해 같은 달과의 증감률) — 가장 오래된 해는 값만. 가장 최근 해 = 빨강 머리.
    df = naver_trend._year_frame 모양 (year · x · label · ratio). 한 칸에 여러 점(일간)이면 평균.
    맨 위 '평균' 줄 = 그 해 평균 · 증감률은 두 해 모두 값이 있는 칸끼리만 (올해가 덜 찬 경우 공정하게)."""
    if df is None or df.empty:
        return ""
    g = df.groupby(["label", "year"], as_index=False).agg(ratio=("ratio", "mean"), x=("x", "min"))
    order = g.groupby("label")["x"].min().sort_values().index.tolist()
    years = sorted(g["year"].unique(), reverse=True)                  # 최근 해부터
    v = {(r.label, r.year): float(r.ratio) for r in g.itertuples()}
    n = len(years)
    older = {y: (years[i + 1] if i + 1 < n else None) for i, y in enumerate(years)}
    head1 = '<th class="gl" rowspan="2">기간</th>' + "".join(
        f'<th colspan="{2 if older[y] else 1}" style="background:{"#D73543" if i == 0 else YEAR_COLORS[(n - 1 - i) % 10]}">'
        f'{y}년</th>' for i, y in enumerate(years))
    head2 = "".join(f'<th>값</th><th class="c1">{older[y]}년 대비</th>' if older[y] else "<th>값</th>" for y in years)

    def avg(y, labs):
        xs = [v[(lab, y)] for lab in labs if (lab, y) in v]
        return sum(xs) / len(xs) if xs else None

    summ = []
    for y in years:
        mine = [lab for lab in order if (lab, y) in v]
        summ.append(f'<td class="cur">{val_txt(avg(y, mine))}</td>')
        if older[y]:
            both = [lab for lab in mine if (lab, older[y]) in v]
            summ.append(f'<td class="c1">{growth_span(avg(y, both), avg(older[y], both))}</td>')
    body = [f'<tr class="summary"><td>평균</td>{"".join(summ)}</tr>']
    for lab in order:
        cells = []
        for y in years:
            cur = v.get((lab, y))
            cells.append(f'<td class="cur">{val_txt(cur)}</td>')
            if older[y]:
                cells.append(f'<td class="c1">{growth_span(cur, v.get((lab, older[y])))}</td>')
        body.append(f"<tr><td>{escape(str(lab))}</td>{''.join(cells)}</tr>")
    min_w = 100 + (2 * n - 1) * 78
    return _wrap(f"<tr>{head1}</tr><tr>{head2}</tr>", "".join(body), len(body), min_w)
