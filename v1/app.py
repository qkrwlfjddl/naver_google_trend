"""검색 트렌드 — 네이버 데이터랩 · 구글 트렌드를 한 사이트에서.

  streamlit run app.py

페이지
  🔀 통합 비교        같은 주제어를 네이버 · 구글 같이 조회 (lib/combined.py)
  🟢 네이버 검색 트렌드 연도별 빠른 조회(lib/naver_trend.py) + 검색어 비교(lib/combined.py · sources=("네이버",))
  🔵 구글 검색 트렌드   네이버 페이지와 같은 구성 — 연도별 빠른 조회 + 검색어 비교 (lib/google_page.py)
키: NAVER_CLIENT_ID · NAVER_CLIENT_SECRET · SERPAPI_KEY (환경변수 또는 .streamlit/secrets.toml) — README.md
"""
from __future__ import annotations

import streamlit as st

from lib import combined, google_page
from lib.naver_trend import render_year_chart

st.set_page_config(page_title="검색 트렌드", page_icon="📈", layout="wide")

# 카드 · 조회 조건 상자 모양 (naver_trend 가 이 클래스 이름을 쓴다)
st.markdown("""<style>
  [data-testid="stAppViewContainer"] { background: #EDF0F5; }
  div[class*="st-key-card"] { background: #FFFFFF !important; border: 1px solid #E1E6EE !important;
    border-top: 3px solid #D73543 !important; border-radius: 14px !important;
    box-shadow: 0 3px 14px rgba(31,45,74,.07) !important; padding: 1.2rem 1.4rem 1.3rem !important;
    margin-bottom: 1.5rem !important; }
  div[class*="st-key-card"] > div, div[class*="st-key-card"] > div > div { background: #FFFFFF !important; }
  [class*="st-key-periodbox"] { background: #EEF3FB !important; border: 1px solid #CBD8EC !important;
    border-left: 5px solid #D73543 !important; border-radius: 12px !important;
    padding: .8rem .95rem !important; margin: .4rem 0 1.1rem !important; }
  .period-title { font-size: .92rem; font-weight: 800; color: #33415A; margin: 0 0 .55rem; }
  /* 카드 안 조회 조건 상자 — 카드의 흰 바탕 규칙(> div > div)이 상자 색 · 빨간 왼쪽 선을 덮지 않게 더 세게 */
  div[class*="st-key-card"] div[class*="st-key-periodbox"] { background: #EEF3FB !important;
    border: 1px solid #CBD8EC !important; border-left: 5px solid #D73543 !important; }
  div[class*="st-key-periodbox"] [data-testid="stForm"] { background: transparent !important; }
  /* 입력 칸 = 흰 바탕 + 테두리 (어디가 입력란인지 보이게) — 연도별 · 검색어 비교 · 통합 모두 같게 */
  div[class*="st-key-periodbox"] [data-testid="stTextInput"] > div > div,
  div[class*="st-key-periodbox"] [data-testid="stDateInput"] > div > div,
  div[class*="st-key-periodbox"] [data-testid="stSelectbox"] > div > div {
    background: #FFFFFF !important; border: 1px solid #C4D2E6 !important; border-radius: 8px !important; }
  div[class*="st-key-periodbox"] [data-testid="stTextInput"] > div > div:focus-within,
  div[class*="st-key-periodbox"] [data-testid="stDateInput"] > div > div:focus-within {
    border-color: #D73543 !important; }
  div[class*="st-key-periodbox"] input { background: #FFFFFF !important; }
  div[class*="st-key-periodbox"] [data-testid="stWidgetLabel"] p {
    font-size: .8rem !important; font-weight: 800 !important; color: #5A6577 !important; }
</style>""", unsafe_allow_html=True)


def page_compare() -> None:
    combined.render(("네이버", "구글"), kp="cb_")


def page_naver() -> None:
    """구글 페이지와 같은 구성 — 📅 연도별 빠른 조회 상자 + 🔍 검색어 비교 상자 (사이드바 조건 없음)."""
    st.markdown("### 🟢 네이버 검색 트렌드")
    render_year_chart()
    with st.container(border=True, key="card_nv_compare"):
        combined.render(("네이버",), kp="nv_", title="🔍 검색어 비교", inner_card=False)


def page_google() -> None:
    google_page.render()


nav = st.navigation([
    st.Page(page_compare, title="통합 비교", icon="🔀", url_path="compare", default=True),
    st.Page(page_naver, title="네이버 검색 트렌드", icon="🟢", url_path="naver"),
    st.Page(page_google, title="구글 검색 트렌드", icon="🔵", url_path="google"),
])
nav.run()
