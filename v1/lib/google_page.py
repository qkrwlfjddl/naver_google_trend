"""🔵 구글 검색 트렌드 페이지 — 네이버 페이지와 같은 구성.
  위: 📅 연도별 빠른 조회 (검색어마다 따로 조회 → 해마다 1~12월 선 겹치기 + 연도별 표 · 최근 해부터)
  아래: 🔍 검색어 비교 (lib/combined.render(("구글",)) — 검색어 최대 5개 · 그래프 + 표)
차트 · 표 그리기는 네이버 것(naver_trend._year_frame · _render_year_chart_body · render_year_table)을 그대로 쓴다.
"""
from __future__ import annotations

from datetime import date
from html import escape

import pandas as pd
import streamlit as st

from lib import combined
from lib import google_trend as gt
from lib import naver_trend as nt

KP = "gy_"
UNITS = ["월간", "주간"]                 # 구글은 9개월이 넘으면 일별을 주지 않는다
GOOGLE_MIN = date(2004, 1, 1)


def _k(name: str) -> str:
    return KP + name


def year_points(df: pd.DataFrame, unit: str) -> tuple[list[dict], str]:
    """구글 표준 포맷(date · value) → 네이버 연도별 차트 점 [{period, ratio}] · 실제 단위.
    월간 = 그 달 평균 (1일 날짜). 주간 = 받은 주 그대로 — 기간이 5년이 넘어 구글이 월별만 주면 월간으로."""
    if df is None or df.empty:
        return [], unit
    x = df.assign(date=pd.to_datetime(df["date"]))
    step = combined.step_of(x)
    if unit == "주간" and step == "월별":
        unit = "월간"
    if unit == "월간":
        x = x.assign(date=x["date"].dt.to_period("M").dt.to_timestamp()).groupby("date", as_index=False)["value"].mean()
    return [{"period": f"{d:%Y-%m-%d}", "ratio": float(v)} for d, v in zip(x["date"], x["value"])], unit


def _on_quick() -> None:
    ss = st.session_state
    name = ss.get(_k("quick"))
    if name in nt.YEAR_QUICK:
        ss[_k("start")], ss[_k("end")] = _quick_range(name)
        ss[_k("quick_last")] = name


def _on_dates() -> None:
    st.session_state[_k("quick")] = None


def _quick_range(name: str) -> tuple[date, date]:
    today = date.today()
    n = nt.YEAR_QUICK.get(name, 3)
    return max(GOOGLE_MIN, date(today.year - n + 1, 1, 1)), today


def render_year(provider: str) -> None:
    ss = st.session_state
    if not (isinstance(ss.get(_k("start")), date) and isinstance(ss.get(_k("end")), date)):
        ss[_k("start")], ss[_k("end")] = _quick_range(nt.YEAR_DEFAULT_QUICK)
        ss[_k("quick")] = nt.YEAR_DEFAULT_QUICK
    if ss.get(_k("unit")) not in UNITS:
        ss[_k("unit")] = "월간"
    if isinstance(ss.get(_k("kws")), list):
        ss[_k("kws")] = [k for k in ss[_k("kws")] if k in nt.YEAR_KEYWORDS]
    with st.container(border=True, key="card_gy_year"):
        st.markdown("### 📅 연도별 빠른 조회")
        st.caption("검색어마다 따로 조회해서 해마다 1~12월 선을 겹쳐 보여 줍니다 (값 = 그 검색어의 기간 중 최대 = 100).")
        today = date.today()
        with st.container(border=True, key="periodbox_gy_year"):
            st.markdown('<div class="period-title">🔎 조회 조건</div>', unsafe_allow_html=True)
            r1 = st.columns([1.7, 2.3, 1.4], gap="small", vertical_alignment="bottom")
            picked = r1[0].pills("검색어", nt.YEAR_KEYWORDS, key=_k("kws"), selection_mode="multi")
            typed = r1[1].text_input("직접 입력 (쉼표로 여러 개)", key=_k("typed"), placeholder="예: 토익, 한국사 시험")
            geo_name = r1[2].selectbox("지역", list(combined.GEOS), key=_k("geo"))
            r2 = st.columns([2.6, 1.15, 1.15, 1.3], gap="small", vertical_alignment="bottom")
            r2[0].pills("빠른 기간", list(nt.YEAR_QUICK), key=_k("quick"), on_change=_on_quick)
            d0 = r2[1].date_input("시작일", key=_k("start"), min_value=GOOGLE_MIN, max_value=today,
                                  format="YYYY-MM-DD", on_change=_on_dates)
            d1 = r2[2].date_input("종료일", key=_k("end"), min_value=GOOGLE_MIN, max_value=today,
                                  format="YYYY-MM-DD", on_change=_on_dates)
            unit = r2[3].segmented_control("단위", UNITS, key=_k("unit"), required=True)
        if d0 > d1:
            d0, d1 = d1, d0
        kws = [k for k in nt.YEAR_KEYWORDS if k in (picked or [])]
        kws += [t.strip() for t in str(typed or "").split(",") if t.strip() and t.strip() not in kws]
        if not kws:
            st.info("검색어 버튼을 고르거나 직접 입력하세요. 여러 개면 검색어마다 차트가 한 줄에 2개씩 나옵니다.")
            return
        geo = combined.GEOS.get(geo_name, "KR")
        for r in range(0, len(kws), nt.YEAR_PER_ROW):
            if r:
                st.divider()
            row = kws[r:r + nt.YEAR_PER_ROW]
            cols = st.columns(len(row), gap="medium")
            for j, k in enumerate(row):
                with cols[j]:
                    _year_one(k, r + j, d0, d1, unit, geo, provider)


def _year_one(k: str, i: int, d0: date, d1: date, unit: str, geo: str, provider: str) -> None:
    st.markdown(f"#### {escape(k)}")
    try:
        with st.spinner(f"'{k}' 불러오는 중…"):
            df = gt.fetch(provider, (k,), (k,), d0, d1, geo)
    except Exception as e:  # noqa: BLE001
        st.error(f"'{k}' 구글 트렌드 조회 실패: {e}")
        return
    pts, used = year_points(df, unit)
    ydf = nt._year_frame(pts, used)
    if ydf.empty:
        st.info(f"'{k}' 결과가 없습니다.")
        return
    note = " · 기간이 5년을 넘어 구글이 월별만 줘서 월간으로 보입니다" if used != unit else ""
    st.caption(f"{d0:%Y.%m.%d} ~ {d1:%Y.%m.%d} · {used} · 이 검색어의 기간 중 최대 = 100 기준 상대값{note}")
    nt._render_year_chart_body(ydf, k, used, i)
    nt.render_year_table(ydf, k)


def render() -> None:
    nt._inject_css()
    provider = gt.provider_name()
    st.markdown("### 🔵 구글 검색 트렌드")
    if provider == "fake":
        st.warning("구글 트렌드는 지금 **가짜 데이터**입니다. SerpApi 키(SERPAPI_KEY)를 넣으면 실제 값으로 바뀝니다.")
    render_year(provider)
    with st.container(border=True, key="card_gy_compare"):        # 연도별 빠른 조회처럼 상자 하나에
        combined.render(("구글",), kp="gg_", title="🔍 검색어 비교", warn=False, inner_card=False)
