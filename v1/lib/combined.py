"""🔀 네이버 · 구글 검색 트렌드 한 화면 비교.

조건(검색어 · 네이버 하위 검색어 · 기간 · 단위 · 지역)을 한 번 넣으면
  · 구글 트렌드     = 검색어 그대로 하나 (구글은 주제어 · 하위 검색어 구분이 없다 · 최대 5개 비교)
  · 네이버 데이터랩 = 검색어를 주제어 이름으로, 하위 검색어 묶음을 센다 (하위 검색어를 비우면 검색어 그대로)
구글만 보는 페이지(sources=("구글",))는 하위 검색어 칸이 없다.
로 같이 조회해서 그래프 · 표로 보여 준다.

두 곳 모두 '같이 조회한 검색어 중 기간 최대 = 100' 상대값이라 서로 절대량 비교는 안 된다.
값은 받은 그대로 보여 준다 (다시 맞추지 않는다).
Streamlit 밖 계산(naver_frame · bucket · wide_table)은 tests/ 에서 가짜 값으로 시험한다.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from lib import google_trend as gt
from lib import naver_trend as nt

MAX_TOPICS = 5
UNITS = ["일별", "주별", "월별"]
QUICK = {"3개월": 90, "1년": 365, "3년": 365 * 3, "5년": 1800}
NAVER_MIN = date(2016, 1, 1)
GOOGLE_MIN = date(2004, 1, 1)
SRC_COLOR = {"네이버": "#03C75A", "구글": "#4285F4"}
LINE_COLORS = ["#D73543", "#2673D9", "#2F8B57", "#F1A22B", "#7556C8"]
GEOS = {"대한민국": "KR", "서울": "KR-11", "부산": "KR-26", "대구": "KR-27", "인천": "KR-28", "광주": "KR-29",
        "대전": "KR-30", "울산": "KR-31", "경기": "KR-41", "전 세계": ""}
EXAMPLES = [("공인중개사", "공인중개사,공인중개사 시험"), ("공무원", "공무원,공무원 시험")]   # (검색어, 네이버 하위 검색어)
COLS = ["date", "keyword", "value"]


# ───────────────────────── 계산 (Streamlit 안 씀) ─────────────────────────
def parse_topics(rows: list[tuple[str, str]]) -> list[dict]:
    """(검색어, 네이버 하위 검색어 '쉼표') 줄들 → [{name, query, keywords}] — 빈 줄은 뺀다.
    name = 화면 이름 (겹치면 (2)) · query = 구글에 보낼 검색어 (입력 그대로) · keywords = 네이버 하위 검색어."""
    out, seen = [], {}
    for name, kw in rows:
        nm = str(name or "").strip()
        if not nm:
            continue
        kws = [k.strip() for k in str(kw or "").split(",") if k.strip()] or [nm]
        seen[nm] = seen.get(nm, 0) + 1
        out.append({"name": nm if seen[nm] == 1 else f"{nm} ({seen[nm]})", "query": nm, "keywords": kws})
    return out[:MAX_TOPICS]


def naver_body(topics: list[dict], start: date, end: date) -> dict:
    """네이버 데이터랩 요청 — 항상 일별로 받고 주 · 월은 bucket() 으로 묶는다 (구글과 같은 방식으로)."""
    return {"startDate": f"{start:%Y-%m-%d}", "endDate": f"{end:%Y-%m-%d}", "timeUnit": "date",
            "keywordGroups": [{"groupName": t["name"], "keywords": t["keywords"][:20]} for t in topics]}


def naver_frame(data: dict, start: date, end: date) -> pd.DataFrame:
    """데이터랩 응답 → date · keyword · value. 빠진 날(검색량 0)은 0 으로 채운다."""
    days = pd.date_range(start, end, freq="D")
    rows = []
    for r in data.get("results") or []:
        pt = {pd.Timestamp(p["period"]): float(p.get("ratio") or 0) for p in r.get("data") or []}
        rows += [{"date": d, "keyword": r.get("title"), "value": pt.get(d, 0.0)} for d in days]
    return pd.DataFrame(rows, columns=COLS)


def bucket(df: pd.DataFrame, unit: str) -> pd.DataFrame:
    """일별 값 → 단위 평균. 주별 = 일요일 시작 주 (구글 트렌드 주와 같게) · 월별 = 그 달 1일."""
    if df is None or df.empty:
        return pd.DataFrame(columns=COLS)
    x = df.copy()
    x["date"] = pd.to_datetime(x["date"])
    if unit == "주별":
        x["date"] = x["date"] - pd.to_timedelta((x["date"].dt.weekday + 1) % 7, unit="D")
    elif unit == "월별":
        x["date"] = x["date"].dt.to_period("M").dt.to_timestamp()
    return x.groupby(["keyword", "date"], as_index=False, sort=False)["value"].mean()[COLS].sort_values(
        ["keyword", "date"], kind="stable").reset_index(drop=True)


def step_of(df: pd.DataFrame) -> str:
    """받은 값의 날짜 간격 — 일 · 주 · 월 (구글은 기간이 길면 일별을 주지 않는다)."""
    if df is None or df.empty:
        return "-"
    d = pd.Series(sorted(pd.to_datetime(df["date"]).unique())).diff().dt.days.dropna()
    if d.empty:
        return "-"
    m = float(d.median())
    return "일별" if m <= 1 else ("주별" if m <= 7 else "월별")


def wide_table(frames: dict[str, pd.DataFrame], names: list[str]) -> pd.DataFrame:
    """{출처: date·keyword·value} → 기간 × (주제어 · 출처) 넓은 표 (CSV · 화면 표)."""
    parts = []
    for src, f in frames.items():
        if f is not None and not f.empty:
            parts.append(f.assign(src=src))
    if not parts:
        return pd.DataFrame()
    x = pd.concat(parts, ignore_index=True)
    t = x.pivot_table(index="date", columns=["keyword", "src"], values="value", aggfunc="first")
    order = [(n, s) for n in names for s in frames if (n, s) in t.columns]
    return t[order].sort_index()


def period_label(t: pd.Timestamp, unit: str) -> str:
    t = pd.Timestamp(t)
    if unit == "월별":
        return f"{t:%Y-%m}"
    return f"{t:%Y-%m-%d}" + (" 주" if unit == "주별" else "")


# ───────────────────────── 받아오기 ─────────────────────────
def load_naver(topics: list[dict], start: date, end: date) -> tuple[pd.DataFrame | None, str | None]:
    cid, csec = nt._get_naver_keys()
    if not (cid and csec):
        return None, "네이버 API 키가 없습니다 (NAVER_CLIENT_ID · NAVER_CLIENT_SECRET 또는 secrets.toml [naver])."
    a = max(start, NAVER_MIN)
    try:
        status, data = nt._fetch_naver_trend(json.dumps(naver_body(topics, a, end), sort_keys=True,
                                                        ensure_ascii=False), cid, csec)
    except Exception as e:  # noqa: BLE001
        return None, f"네이버 API 호출 실패: {e}"
    if status != 200:
        return None, f"네이버 API 오류 {status}: {data}"
    return naver_frame(data, a, end), None


def load_google(topics: list[dict], start: date, end: date, geo: str,
                provider: str) -> tuple[pd.DataFrame | None, str | None]:
    qs = tuple(t.get("query") or t["name"] for t in topics)        # 구글 = 검색어 그대로 (하위 검색어 안 씀)
    try:
        return gt.fetch(provider, qs, tuple(t["name"] for t in topics), max(start, GOOGLE_MIN), end, geo), None
    except Exception as e:  # noqa: BLE001
        return None, f"구글 트렌드 조회 실패: {e}"


# ───────────────────────── 화면 ─────────────────────────
def _on_quick(kp: str) -> None:
    ss = st.session_state
    name = ss.get(f"{kp}quick")
    if name in QUICK:
        ss[f"{kp}end"] = date.today() - timedelta(days=1)
        ss[f"{kp}start"] = ss[f"{kp}end"] - timedelta(days=QUICK[name] - 1)
        ss[f"{kp}unit"] = "일별" if QUICK[name] <= 90 else ("주별" if QUICK[name] <= 1100 else "월별")
    ss[f"{kp}quick"] = None


def _conditions(kp: str, sources: tuple[str, ...]) -> dict | None:
    """조회 조건 상자 (form — 입력할 때마다 다시 부르지 않고 '조회' 를 눌러야 부른다)."""
    ss = st.session_state
    ss.setdefault(f"{kp}end", date.today() - timedelta(days=1))
    ss.setdefault(f"{kp}start", ss[f"{kp}end"] - timedelta(days=364))
    ss.setdefault(f"{kp}unit", "주별")
    ss.setdefault(f"{kp}n", 2)
    with st.container(border=True, key=f"periodbox_{kp}"):
        st.markdown('<div class="period-title">🔎 조회 조건</div>', unsafe_allow_html=True)
        q1, q2, q3 = st.columns([2.2, 1, 1], vertical_alignment="bottom")
        q1.pills("빠른 기간", list(QUICK), key=f"{kp}quick", on_change=_on_quick, args=(kp,))
        if q2.button("＋ 검색어", key=f"{kp}add", width="stretch", disabled=ss[f"{kp}n"] >= MAX_TOPICS):
            ss[f"{kp}n"] += 1
        if q3.button("－ 검색어", key=f"{kp}rm", width="stretch", disabled=ss[f"{kp}n"] <= 1):
            ss[f"{kp}n"] -= 1
        with st.form(f"{kp}form", border=False):
            rows = []
            has_naver = "네이버" in sources
            if has_naver:
                for i in range(ss[f"{kp}n"]):
                    ex_t, ex_k = EXAMPLES[i] if i < len(EXAMPLES) else ("", "")
                    c1, c2 = st.columns([1, 2])
                    rows.append((c1.text_input(f"검색어{i + 1}", key=f"{kp}t{i}",
                                               placeholder=f"예: {ex_t}" if ex_t else ""),
                                 c2.text_input(f"네이버 하위 검색어{i + 1} (쉼표로 여러 개)",
                                               key=f"{kp}k{i}", placeholder=f"예: {ex_k}" if ex_k else "")))
            else:                                       # 구글만 — 검색어 칸만 한 줄에 (최대 5개 비교)
                cols = st.columns(ss[f"{kp}n"])
                for i, c in enumerate(cols):
                    ex_t = EXAMPLES[i][0] if i < len(EXAMPLES) else ""
                    rows.append((c.text_input(f"검색어{i + 1}", key=f"{kp}t{i}",
                                              placeholder=f"예: {ex_t}" if ex_t else ""), ""))
            has_google = "구글" in sources
            lo = GOOGLE_MIN if has_google else NAVER_MIN
            if ss[f"{kp}start"] < lo:
                ss[f"{kp}start"] = lo
            cs = st.columns([1, 1, 1.4, 1.2] if has_google else [1, 1, 1.4], vertical_alignment="bottom")
            d0, d1, u = cs[:3]
            g = cs[3] if has_google else None
            start = d0.date_input("시작일", key=f"{kp}start", min_value=lo, format="YYYY-MM-DD")
            end = d1.date_input("종료일", key=f"{kp}end", min_value=lo, max_value=date.today(),
                                format="YYYY-MM-DD")
            unit = u.segmented_control("단위", UNITS, key=f"{kp}unit", required=True)
            geo = (g.selectbox("구글 지역", list(GEOS), key=f"{kp}geo", help="네이버는 지역을 고를 수 없습니다 (전국).")
                   if has_google else "대한민국")
            st.form_submit_button("🔍 조회", type="primary", width="stretch", key=f"{kp}go")
    topics = parse_topics(rows)
    if not topics:
        msg = {("네이버",): "네이버는 하위 검색어를 넣으면 그 묶음으로 셉니다 (최대 5개 비교).",
               ("구글",): "구글은 검색어 그대로 최대 5개까지 비교합니다."}.get(
            tuple(sources), "구글은 검색어 그대로 비교하고, 네이버는 하위 검색어를 넣으면 그 묶음으로 셉니다.")
        st.info("검색어를 하나 이상 넣고 🔍 조회를 누르세요. " + msg)
        return None
    if start > end:
        start, end = end, start
    return {"topics": topics, "start": start, "end": end, "unit": unit, "geo": GEOS.get(geo, "KR"), "geo_name": geo}


def _line(fig: go.Figure, f: pd.DataFrame, name: str, color: str, dash: str | None = None, hover: str = "") -> None:
    f = f.sort_values("date")
    fig.add_trace(go.Scatter(x=f["date"], y=f["value"], name=name, mode="lines",
                             line={"color": color, "width": 2.4, "dash": dash},
                             hovertemplate=f"{escape(hover or name)} %{{y:.1f}}<extra></extra>"))


def _layout(fig: go.Figure, height: int = 320) -> None:
    fig.update_layout(height=height, margin={"l": 10, "r": 10, "t": 30, "b": 10}, paper_bgcolor="#FFFFFF",
                      plot_bgcolor="#FFFFFF", hovermode="x unified", dragmode=False,
                      legend={"orientation": "h", "yanchor": "bottom", "y": 1.0, "x": 0},
                      font={"family": "Pretendard, Malgun Gothic, sans-serif", "color": "#4C586D", "size": 11})
    fig.update_yaxes(gridcolor="#E8ECF2", zeroline=False, rangemode="tozero", tickformat=".0f")
    fig.update_xaxes(showgrid=False, tickformat="%Y-%m-%d")


def table_html(t: pd.DataFrame, unit: str) -> str:
    """wide_table → 보고서 모양 표. 출처가 하나면 검색어별 (값 · 직전 기간 대비 · 검색어1 대비 차이),
    둘이면 검색어마다 네이버 (값 · 직전 기간 대비) · 구글 (값 · 직전 기간 대비)."""
    from lib import report_table as rt
    names = list(dict.fromkeys(n for n, _ in t.columns))
    srcs = list(dict.fromkeys(s_ for _, s_ in t.columns))
    labels = [period_label(d, unit) for d in t.index]
    data = {f"{n}|{s_}": list(t[(n, s_)]) for n, s_ in t.columns}
    if len(srcs) == 1:
        s0 = srcs[0]
        cols = [{"key": f"{n}|{s0}", "top": n, "color": LINE_COLORS[i % 5], "sub": "",
                 "vs": f"{names[0]}|{s0}" if i else None, "vs_name": names[0]} for i, n in enumerate(names)]
    else:
        cols = []
        for i, n in enumerate(names):
            for s_ in srcs:
                if (n, s_) not in t.columns:
                    continue
                cols.append({"key": f"{n}|{s_}", "top": n, "color": LINE_COLORS[i % 5], "sub": s_,
                             "vs": None, "vs_name": ""})      # 네이버 · 구글은 기준이 달라 빼지 않는다
    return rt.table_html(labels, data, cols)


def render(sources: tuple[str, ...] = ("네이버", "구글"), kp: str = "cb_", title: str | None = None,
           warn: bool = True, inner_card: bool = True) -> None:
    """한 화면 — sources 로 네이버 · 구글 · 둘 다를 고른다. 구글 페이지는 아래 '검색어 비교' 로 이 함수를 쓴다
    (title · warn 으로 제목 · 가짜 데이터 경고를 바꾼다)."""
    nt._inject_css()
    provider = gt.provider_name()
    st.markdown(f"### {escape(title)}" if title else
                f"### {'🔀' if len(sources) > 1 else '🔵'} {escape(' · '.join(sources))} 검색 트렌드")
    if warn and "구글" in sources and provider == "fake":
        st.warning("구글 트렌드는 지금 **가짜 데이터**입니다. SerpApi 키(SERPAPI_KEY)를 넣거나 "
                   "공식 API 가 연결되면 실제 값으로 바뀝니다.")
    cond = _conditions(kp, sources)
    if cond is None:
        return
    topics, a, b, unit = cond["topics"], cond["start"], cond["end"], cond["unit"]
    frames: dict[str, pd.DataFrame] = {}
    with st.spinner("불러오는 중…"):
        if "네이버" in sources:
            f, err = load_naver(topics, a, b)
            if err:
                st.error(err)
            elif f is not None:
                frames["네이버"] = f
        if "구글" in sources:
            f, err = load_google(topics, a, b, cond["geo"], provider)
            if err:
                st.error(err)
            elif f is not None:
                frames["구글"] = f
    if not frames:
        return
    notes = []
    if "구글" in frames:
        gs = step_of(frames["구글"])
        if gs in UNITS and UNITS.index(unit) < UNITS.index(gs):
            notes.append(f"구글은 이 기간에 **{gs}** 값만 줍니다 (기간이 약 9개월보다 길면 일별을 주지 않음).")
    if "네이버" in frames and a < NAVER_MIN:
        notes.append(f"네이버는 {NAVER_MIN:%Y-%m-%d} 부터만 있습니다.")
    for n in notes:
        st.caption("ℹ " + n)

    names = [t["name"] for t in topics]
    by = {s: bucket(f, unit) for s, f in frames.items()}
    with st.container(border=inner_card, key=f"card_{kp}chart" if inner_card else f"{kp}chart"):
        view = (st.segmented_control("보기", ["검색어별 (네이버 vs 구글)", "출처별 (검색어끼리)"],
                                     key=f"{kp}view", required=True, default="검색어별 (네이버 vs 구글)")
                if len(by) > 1 else "출처별 (검색어끼리)")      # 출처가 하나면 고를 것이 없다
        show = by                                       # 네이버 · 구글 값을 받은 그대로 (다시 맞추지 않는다)
        if view and view.startswith("검색어별"):
            per_row = 2
            for r in range(0, len(names), per_row):
                cols = st.columns(min(per_row, len(names) - r))
                for j, n in enumerate(names[r:r + per_row]):
                    with cols[j]:
                        st.markdown(f"**{escape(n)}**")
                        fig = go.Figure()
                        for s, f in show.items():
                            _line(fig, f[f["keyword"] == n], s, SRC_COLOR[s], hover=f"{s}")
                        _layout(fig, 300)
                        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False},
                                        key=f"{kp}fig_kw_{r + j}")
        else:
            cols = st.columns(len(show))
            for j, (s, f) in enumerate(show.items()):
                with cols[j]:
                    st.markdown(f"**{escape(s)}**")
                    fig = go.Figure()
                    for i, n in enumerate(names):
                        _line(fig, f[f["keyword"] == n], n, LINE_COLORS[i % 5], hover=n)
                    _layout(fig, 340)
                    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False}, key=f"{kp}fig_src_{j}")
        st.caption("값 = 같이 조회한 검색어 중 기간 최고점 = 100 기준 상대값 (네이버 · 구글 각각 · 받은 그대로). "
                   + ("네이버 50 과 구글 50 은 기준이 달라 같은 양이 아닙니다." if len(by) > 1 else ""))

    t = wide_table(show, names)
    st.markdown(f"##### 📋 {unit} 표")
    if t.empty:
        st.info("표에 보일 값이 없습니다.")
    else:
        from lib import report_table as rt
        rt.inject()
        st.markdown(table_html(t, unit), unsafe_allow_html=True)
        st.caption("최근 기간이 맨 위 · 직전 기간 대비 = 바로 앞 기간(바로 아래 줄)과의 증감률 · "
                   + ("네이버 · 구글은 기준이 달라 서로 빼는 칸은 두지 않았습니다" if len(show) > 1
                      else "검색어1 대비 차이 = 그 검색어 값 − 검색어1 값"))
        csv = t.copy()
        csv.columns = [f"{n}_{s_}" for n, s_ in csv.columns]
        csv.index = [period_label(d, unit) for d in csv.index]
        st.download_button("⬇ CSV 내려받기", csv.to_csv(index_label="기간").encode("utf-8-sig"),
                           file_name=f"trend_{a:%Y%m%d}_{b:%Y%m%d}.csv", mime="text/csv", key=f"{kp}csv")
