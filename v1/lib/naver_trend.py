"""
네이버 검색 트렌드 (네이버 데이터랩 검색어 트렌드 API)
=============================================================================
외부 의존 없는 파일 하나. 다른 Streamlit 앱에 넣고 import 해서 써도 된다.

[필요 패키지]  streamlit>=1.45, pandas, plotly, requests

[API 키 설정]  .streamlit/secrets.toml (또는 환경변수 NAVER_CLIENT_ID / NAVER_CLIENT_SECRET)
    [naver]
    client_id = "..."
    client_secret = "..."

[사용법 1] 단독 페이지/탭 — 조건(사이드바) + 본문을 한 번에  (app.py '네이버 검색 트렌드' 메뉴가 이 방식)
    from lib.naver_trend import render_naver_trend
    render_naver_trend()

[사용법 2] 여러 탭 중 하나로 쓸 때 (다른 탭에 갔다 와도 조건 유지)
    from lib.naver_trend import render_trend_conditions, render_trend_tab
    active = (현재 선택된 탭 == "네이버 검색 트렌드")
    render_trend_conditions(active)     # ← 매 실행마다 '항상' 호출 (비활성이면 숨김 렌더)
    ...
    with 네이버 검색 트렌드 탭:
        render_trend_tab()

[조건 저장/복원이 필요하면]  collect_trend_json() / restore_trend_json(s)

* 세션/위젯 key 는 모두 "nt_" 접두사를 쓴다 (다른 앱에 넣어도 key 가 겹치지 않게).
* CSS 클래스도 "nt-" 접두사로 분리했다 (다른 앱에 넣어도 스타일이 겹치지 않게).
=============================================================================
"""
from __future__ import annotations

import json
import os
from contextlib import contextmanager
from datetime import date, timedelta
from html import escape

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

# =============================================================================
# 설정
# =============================================================================
TAB_TITLE = "네이버 검색 트렌드"
ALLOW_ADD_CHART = False      # '➕ 차트 추가' 버튼 — 잘못 눌리지 않게 일단 비활성 (True 로 바꾸면 다시 켜진다)
MAX_TOPICS = 5               # 네이버 데이터랩 API 제한: 요청당 주제어 최대 5개
KEY_PREFIX = "nt_"           # 세션/위젯 key 접두사
CHARTS_KEY = f"{KEY_PREFIX}charts"
DEFAULT_START = date(2025, 1, 1)
UNITS = ["월간", "주간", "일간"]
UNIT_MAP = {"월간": "month", "주간": "week", "일간": "date"}
# ── 연도별 비교 차트 (본문 위쪽 · 사이드바 안 씀) ──
# 위에 버튼으로 띄워 둘 검색어. 여기에 추가하면 버튼이 늘어난다. (하위 검색어 없이 검색어 그대로 조회)
YEAR_KEYWORDS = ["공인중개사 시험", "공무원 시험"]
YEAR_PER_ROW = 2                                    # 차트를 한 줄에 몇 개씩 나란히 둘지
YEAR_QUICK = {"올해": 1, "최근 2년": 2, "최근 3년": 3, "최근 5년": 5}   # 이름 → 몇 해 (1월 1일부터 · 끝 = 오늘)
YEAR_DEFAULT_QUICK = "최근 3년"
DATALAB_MIN = date(2016, 1, 1)                      # 네이버 데이터랩 검색어 트렌드가 주는 가장 이른 날짜
# 해마다 다른 색 — 오래된 해부터. 가장 최근 해는 빨강 굵은 선 (YEAR_LATEST_COLOR)
YEAR_COLORS = ["#2673D9", "#2F8B57", "#F1A22B", "#7556C8", "#00A3A3", "#C86BB0", "#8C9BAE",
               "#E0658A", "#6B8E23", "#A0522D"]
YEAR_LATEST_COLOR = "#D73543"
# 빠른 기간 (끝 = 오늘): 이름 → (며칠 전부터, 같이 바꿀 단위)
QUICK_RANGES = {"1개월": (30, "일간"), "3개월": (90, "일간"), "1년": (365, "주간")}
# 입력칸 예시 문구 (주제어, 하위 검색어) — 주제어1, 주제어2 순. 그 뒤 칸은 비워 둔다.
TOPIC_EXAMPLES = [
    ("중개사", "공인중개사,공인중개사 시험"),
    ("주택사", "주택관리사,주택관리사 시험"),
]

LINE_COLORS = [
    "#D73543", "#2673D9", "#2F8B57", "#F1A22B", "#7556C8",
    "#2673D9", "#00A3A3", "#C86BB0", "#8C9BAE", "#E0658A",
]
EXAMPLE_IMG_URL = ""         # 빈 화면에 흐리게 깔 예시 이미지 주소 (비우면 안 깐다)

# 위젯 key 종류 (차트 추가/삭제 시 일괄 정리 대상)
_WIDGET_KINDS = ("cname", "t", "k", "start", "end", "unit", "quick")


def _k(*parts) -> str:
    return KEY_PREFIX + "_".join(str(p) for p in parts)


def _get_naver_keys() -> tuple[str, str]:
    """secrets.toml([naver] client_id/client_secret 또는 NAVER_CLIENT_ID/SECRET) → 환경변수 순으로 찾는다."""
    cid, csec = "", ""
    try:
        sec = st.secrets
        if "naver" in sec:
            cid = str(sec["naver"].get("client_id", "") or "")
            csec = str(sec["naver"].get("client_secret", "") or "")
        cid = cid or str(sec.get("NAVER_CLIENT_ID", "") or "")
        csec = csec or str(sec.get("NAVER_CLIENT_SECRET", "") or "")
    except Exception:
        pass  # secrets.toml 이 없으면 예외 → 환경변수로
    cid = cid or os.environ.get("NAVER_CLIENT_ID", "")
    csec = csec or os.environ.get("NAVER_CLIENT_SECRET", "")
    return cid, csec


# =============================================================================
# CSS (nt- 접두사 — 한 번만 주입)
# =============================================================================
_CSS = """
<style>
[class*="st-key-nt_keepalive_"] { display: none !important; }
/* ── 사이드바 조건 카드 ── */
section[data-testid="stSidebar"] .st-key-nt_side { background: #FFFFFF; border: 1px solid #DCE3EE;
    border-top: 3px solid #D73543; border-radius: 12px; padding: .85rem .9rem 1rem; gap: 1.15rem; }
.st-key-nt_side [data-testid="stWidgetLabel"] p, .st-key-nt_side label p {
    font-size: .9rem !important; font-weight: 800 !important; color: #33415A !important; margin: 0; }
.st-key-nt_side [data-testid="stWidgetLabel"] { min-height: 0; margin-bottom: .3rem; }
/* 2칸 줄(주제어 · 하위 검색어 / 시작 · 끝)은 위 제목에 붙이고, 칸 제목은 작은 회색 */
.st-key-nt_side [data-testid="stHorizontalBlock"] { margin-top: -.6rem; }
.st-key-nt_side [data-testid="stHorizontalBlock"] [data-testid="stWidgetLabel"] p {
    font-size: .78rem !important; font-weight: 700 !important; color: #7C8798 !important; }
.st-key-nt_side [data-testid="stCaptionContainer"] p { font-size: .78rem; color: #7C8798; margin: 0; }
section[data-testid="stSidebar"] .st-key-nt_side [data-testid="stButtonGroup"] button {
    padding: .18rem .6rem !important; margin: 0 .25rem .25rem 0 !important; min-height: 1.75rem;
    border-radius: 8px !important; }
section[data-testid="stSidebar"] .st-key-nt_side [data-testid="stButtonGroup"] button * {
    font-size: .86rem !important; }
.st-key-nt_side [data-testid="stDateInput"] input, .st-key-nt_side [data-testid="stTextInput"] input {
    font-size: .88rem !important; padding: .4rem .55rem !important; }
.st-key-nt_side [data-testid="stDateInput"] > div > div, .st-key-nt_side [data-testid="stTextInput"] > div > div {
    border-radius: 8px !important; border-color: #C9D2DE !important; }
.st-key-nt_side hr { margin: .15rem 0 !important; }
.nts-h { display: flex; justify-content: space-between; align-items: center; font-weight: 850;
         font-size: 1.05rem; color: #141B27; padding-bottom: .55rem; border-bottom: 1px solid #EEF1F6; }
.nts-h span { font-size: .78rem; font-weight: 800; color: #FFFFFF; background: #D73543;
              border-radius: 999px; padding: .05rem .5rem; }
.nts-h span.off { background: #E4E9F1; color: #68748A; }
.nts-l { font-size: .9rem; font-weight: 800; color: #33415A; margin: 0; }
/* ── 연도별 빠른 조회 조건 상자 (파란 상자 자체는 app.py 의 periodbox CSS) — 칸이 입력칸으로 보이게 흰 바탕 · 테두리 ── */
.st-key-periodbox_nt_year [data-testid="stWidgetLabel"] p {
    font-size: .8rem !important; font-weight: 800 !important; color: #5A6577 !important; }
.st-key-periodbox_nt_year [data-testid="stDateInput"] > div > div {
    background: #FFFFFF !important; border: 1px solid #C4D2E6 !important; border-radius: 8px !important; }
.st-key-periodbox_nt_year [data-testid="stDateInput"] input {
    background: #FFFFFF !important; font-size: .86rem !important; padding: .42rem .6rem !important; }
.st-key-periodbox_nt_year [data-testid="stButtonGroup"] button {
    background: #FFFFFF; border-color: #C4D2E6; }
.nt-filter-strip {
    align-items: flex-start; background: #FFFFFF; border: 1px solid #E4E9F1;
    border-radius: 10px; display: flex; flex-direction: column; gap: .5rem;
    margin-bottom: .7rem; padding: .5rem .7rem;
}
.nt-filter-row { display: flex; flex-wrap: wrap; gap: .45rem; align-items: center; }
.nt-filter-label { color: #354158; font-size: .90rem; font-weight: 800; margin-right: .2rem; }
.nt-filter-chip {
    background: #F5F7FA; border: 1px solid #DCE3EC; border-radius: 999px; color: #354158;
    font-size: .90rem; font-weight: 700; padding: .25rem .55rem; line-height: 1.35;
}
.nt-filter-chip strong { color: #C42E3B; font-size: .90rem; }
.nt-section {
    background: #FFFFFF; border: 1px solid #E4E9F1; border-radius: 14px;
    box-shadow: 0 3px 12px rgba(31,45,74,.03); margin: 0 0 .8rem; padding: .9rem 1rem .7rem;
}
.nt-section h2 { color: #172033; font-size: 1.06rem; letter-spacing: -.025em; margin: 0 0 .18rem; }
.nt-section p { color: #7A8699; font-size: .90rem; margin: 0 0 .85rem; }
.nt-scroll {
    border: 1px solid #E1E6EE; overflow: auto; height: 500px; min-height: 200px;
    resize: vertical; border-bottom: 3px solid #C0C8D4;
}
table.nt-table { border-collapse: separate; border-spacing: 0; font-size: .85rem; width: 100%; }
.nt-table th, .nt-table td {
    border-bottom: 1px solid #E8ECF2; border-right: 1px solid #EDF0F4; color: #172033;
    padding: .42rem .6rem; text-align: right; white-space: nowrap;
}
.nt-table th:last-child, .nt-table td:last-child { border-right: 0; }
.nt-table thead th {
    position: sticky; top: 0; z-index: 3; color: #FFFFFF !important;
    font-weight: 850; padding: .62rem; text-align: center;
}
.nt-table tbody td:first-child {
    background: #FFFFFF; font-weight: 800; left: 0; position: sticky; z-index: 2;
}
.nt-table tbody tr:hover td { background: #F8FAFD; }
.nt-growth { font-size: .95rem; font-weight: 850; }
.nt-growth.up { color: #D43B49; }
.nt-growth.down { color: #2E76D0; }
.nt-growth.flat { color: #68748A; }
</style>
"""


def _inject_css() -> None:
    # Streamlit 은 매 실행마다 화면을 새로 그리므로 매번 주입해야 한다.
    st.markdown(_CSS, unsafe_allow_html=True)


# =============================================================================
# 사이드바 조건 패널 — 비활성 탭에서도 숨긴 채 렌더해서 값이 초기화되지 않게 한다
#   Streamlit 은 이번 실행에서 그려지지 않은 위젯의 session_state 를 지운다.
#   그래서 조건 위젯을 활성 탭에서만 그리면 다른 탭에 갔다 오면 값이 날아간다.
# =============================================================================
@contextmanager
def _sidebar_cond_panel(active: bool):
    # 활성 = 흰 카드(.st-key-nt_side), 비활성 = 숨김 컨테이너
    box = st.sidebar.container(key=f"{KEY_PREFIX}side" if active else f"{KEY_PREFIX}keepalive_trend")
    with box:
        yield


# =============================================================================
# 차트 블록 상태 관리
#   charts = [
#     {"name": "차트 1", "topics": [{"name": "중개사", "keywords": "a,b"}, ...],
#      "start": "YYYY-MM-DD", "end": "YYYY-MM-DD", "unit": "일간"},
#   ]
# =============================================================================
def _new_chart(name: str = "") -> dict:
    # 기본 단위 '일간': 월간이면 각 달 1일 값만, 주간이면 마지막 주 시작일까지만 나와
    # 설정 기간 뒷부분이 그래프에서 잘려 보인다. (네이버 데이터랩 기본값과 동일)
    return {
        "name": name,
        "topics": [{"name": "", "keywords": ""}],
        "start": DEFAULT_START.isoformat(),
        "end": date.today().isoformat(),
        "unit": "일간",
    }


def _get_charts() -> list[dict]:
    charts = st.session_state.get(CHARTS_KEY)
    if isinstance(charts, list) and charts:
        return charts
    st.session_state[CHARTS_KEY] = [_new_chart("차트 1")]
    return st.session_state[CHARTS_KEY]


def _set_charts(charts: list[dict]) -> None:
    st.session_state[CHARTS_KEY] = charts


def _purge_widget_keys() -> None:
    """차트/주제어 추가·삭제로 인덱스가 밀릴 때 옛 위젯 값이 엉뚱한 칸에 남지 않게 지운다."""
    prefixes = tuple(f"{KEY_PREFIX}{kind}_" for kind in _WIDGET_KINDS)
    for wk in [k for k in list(st.session_state.keys())
               if isinstance(k, str) and k.startswith(prefixes)]:
        st.session_state.pop(wk, None)


def _parse_date(v, default: date) -> date:
    try:
        return date.fromisoformat(str(v)[:10]) if v else default
    except Exception:
        return default


def _sync_charts_from_widgets(charts: list[dict]) -> None:
    """현재 위젯 값을 charts 리스트에 확정 반영한다."""
    for ci, chart in enumerate(charts):
        cn = st.session_state.get(_k("cname", ci))
        if cn is not None:
            chart["name"] = cn
        topics = chart.get("topics") or [{"name": "", "keywords": ""}]
        for ti, t in enumerate(topics):
            tn = st.session_state.get(_k("t", ci, ti))
            tk = st.session_state.get(_k("k", ci, ti))
            if tn is not None:
                t["name"] = tn
            if tk is not None:
                t["keywords"] = tk
        chart["topics"] = topics
        sv = st.session_state.get(_k("start", ci))
        ev = st.session_state.get(_k("end", ci))
        if sv is not None:
            chart["start"] = sv.isoformat() if hasattr(sv, "isoformat") else str(sv)
        if ev is not None:
            chart["end"] = ev.isoformat() if hasattr(ev, "isoformat") else str(ev)
        u = st.session_state.get(_k("unit", ci))
        if u in UNITS:
            chart["unit"] = u


def _chart_to_query(chart: dict) -> dict:
    """차트 블록 → API 조회용 dict. 반환: {topics:[{groupName, keywords[]}], start, end, unit}"""
    topics: list[dict] = []
    for t in (chart.get("topics") or []):
        nm = str(t.get("name", "") or "").strip()
        kw = str(t.get("keywords", "") or "").strip()
        # 하위 검색어가 없으면 주제어 이름 자체를 키워드로 쓴다.
        kws = [x.strip() for x in kw.split(",") if x.strip()]
        if not kws and nm:
            kws = [nm]
        if nm and kws:
            topics.append({"groupName": nm, "keywords": kws})

    # 같은 주제어 이름이 겹치면 그래프/표에서 한 줄로 합쳐지므로 접미사로 구분한다.
    seen: dict[str, int] = {}
    for t in topics:
        base = t["groupName"]
        if base in seen:
            seen[base] += 1
            t["groupName"] = f"{base} ({seen[base]})"
        else:
            seen[base] = 1

    return {
        "topics": topics,
        "start": _parse_date(chart.get("start"), DEFAULT_START),
        "end": _parse_date(chart.get("end"), date.today()),
        "unit": chart.get("unit", "일간"),
    }


# =============================================================================
# 조건 저장/복원 (프리셋 기능에 연결할 때 사용)
# =============================================================================
def collect_trend_json() -> str:
    try:
        return json.dumps({"charts": _get_charts()}, ensure_ascii=False)
    except Exception:
        return ""


def restore_trend_json(s: str) -> None:
    if not s:
        return
    try:
        data = json.loads(s)
    except Exception:
        return
    if not (isinstance(data, dict) and isinstance(data.get("charts"), list) and data["charts"]):
        return
    _purge_widget_keys()  # 남은 위젯 값이 새 charts 를 덮어쓰지 않게
    _set_charts([
        {
            "name": c.get("name", ""),
            "topics": c.get("topics") or [{"name": "", "keywords": ""}],
            "start": c.get("start", DEFAULT_START.isoformat()),
            "end": c.get("end", date.today().isoformat()),
            "unit": c.get("unit", "일간") if c.get("unit") in UNITS else "일간",
        }
        for c in data["charts"]
    ])


# =============================================================================
# 사이드바 조회 조건
# =============================================================================
def _on_quick(ci: int) -> None:
    """빠른 기간 알약 → 시작 · 끝 날짜 칸 + 단위. 알약은 다시 비워 둔다."""
    name = st.session_state.get(_k("quick", ci))
    if name in QUICK_RANGES:
        days, unit = QUICK_RANGES[name]
        today = date.today()
        st.session_state[_k("start", ci)] = today - timedelta(days=days)
        st.session_state[_k("end", ci)] = today
        st.session_state[_k("unit", ci)] = unit
    st.session_state[_k("quick", ci)] = None


def render_trend_conditions(active: bool = True) -> None:
    """조회 조건 위젯. 여러 탭 구조라면 비활성 탭일 때도 active=False 로 '항상' 호출한다."""
    cid, csec = _get_naver_keys()
    if not (cid and csec):
        return

    _inject_css()  # 숨김 컨테이너용 CSS — 본문 탭이 안 그려지는 실행에서도 필요
    with _sidebar_cond_panel(active):
        head = st.empty()                          # 제목 줄 — 주제어 개수를 세고 나서 맨 끝에 채운다
        charts = _get_charts()

        # seed-then-read: 위젯을 그리기 전에 charts 값을 세션 key 에 '없을 때만' 심는다.
        # 위젯은 value= 없이 key 만으로 그리고, 복원/추가 후엔 key 를 지워 새 값이 심기게 한다.
        for ci, chart in enumerate(charts):
            st.session_state.setdefault(_k("cname", ci), chart.get("name", f"차트 {ci + 1}"))
            for ti, t in enumerate(chart.get("topics") or [{"name": "", "keywords": ""}]):
                st.session_state.setdefault(_k("t", ci, ti), t.get("name", ""))
                st.session_state.setdefault(_k("k", ci, ti), t.get("keywords", ""))
            st.session_state.setdefault(_k("start", ci), _parse_date(chart.get("start"), DEFAULT_START))
            st.session_state.setdefault(_k("end", ci), _parse_date(chart.get("end"), date.today()))
            u = chart.get("unit", "일간")
            st.session_state.setdefault(_k("unit", ci), u if u in UNITS else "일간")

        for ci, chart in enumerate(charts):
            if ci:
                st.divider()
            if len(charts) > 1:
                h1, h2 = st.columns([6, 1], vertical_alignment="bottom")
                h1.text_input("① 차트 이름", key=_k("cname", ci), placeholder="예: NCS / 한국사")
                if h2.button("🗑", key=_k("btn_cdel", ci), width="stretch", help="이 차트 삭제"):
                    _sync_charts_from_widgets(charts)
                    charts.pop(ci)
                    _set_charts(charts)
                    _purge_widget_keys()
                    st.rerun()
            else:
                st.text_input("① 차트 이름", key=_k("cname", ci), placeholder="예: NCS / 한국사")

            # ② 주제어 · 하위 검색어 — 한 줄에 한 쌍 (칸 제목은 작은 회색: 2칸 줄 CSS)
            st.markdown('<div class="nts-l">② 주제어 · 하위 검색어</div>', unsafe_allow_html=True)
            topics = chart.get("topics") or [{"name": "", "keywords": ""}]
            for ti in range(len(topics)):
                ex_topic, ex_kw = TOPIC_EXAMPLES[ti] if ti < len(TOPIC_EXAMPLES) else ("", "")
                c1, c2 = st.columns(2, gap="small")
                c1.text_input(f"주제어{ti + 1}", key=_k("t", ci, ti),
                              placeholder=f"예: {ex_topic}" if ex_topic else "")
                c2.text_input(f"하위 검색어{ti + 1}", key=_k("k", ci, ti),
                              placeholder=f"예: {ex_kw}" if ex_kw else "")

            b1, b2 = st.columns(2, gap="small")
            if len(topics) < MAX_TOPICS and b1.button("＋ 주제어", key=_k("btn_tadd", ci), width="stretch"):
                _sync_charts_from_widgets(charts)
                charts[ci]["topics"].append({"name": "", "keywords": ""})
                _set_charts(charts)
                _purge_widget_keys()
                st.rerun()
            if len(topics) > 1 and b2.button("－ 주제어", key=_k("btn_trm", ci), width="stretch"):
                _sync_charts_from_widgets(charts)
                charts[ci]["topics"].pop()
                _set_charts(charts)
                _purge_widget_keys()
                st.rerun()
            st.caption(f"하위 검색어는 쉼표로 여러 개 · 비우면 주제어로 검색 · 주제어 최대 {MAX_TOPICS}개 · "
                       "표는 주제어1 기준 비교")

            # ③ 기간 — 빠른 기간 알약 → 시작 · 끝 날짜 칸
            st.pills("③ 기간", list(QUICK_RANGES), key=_k("quick", ci), on_change=_on_quick, args=(ci,))
            d0, d1 = st.columns(2, gap="small")
            d0.date_input("시작", key=_k("start", ci), format="YYYY-MM-DD")
            d1.date_input("끝", key=_k("end", ci), format="YYYY-MM-DD")

            st.segmented_control("④ 단위", UNITS, key=_k("unit", ci), required=True)

        # 위젯 최신값 → charts 확정 (조회/저장이 이 값을 읽는다)
        _sync_charts_from_widgets(charts)
        _set_charts(charts)

        n_on = sum(bool(str(t.get("name", "")).strip()) for c in charts for t in (c.get("topics") or []))
        head.markdown(f'<div class="nts-h">� 검색어 비교 조건'
                      f'<span class="{"" if n_on else "off"}">주제어 {n_on}개</span></div>',
                      unsafe_allow_html=True)

        # 조회 버튼 — 글자칸은 Enter 나 칸 밖을 눌러야 값이 들어간다. 버튼을 누르면 그 순간 입력 중인 칸이
        #   확정되고 화면이 다시 그려져 바로 조회된다 (따로 할 일이 없어 눌림 처리는 비워 둔다)
        st.button("🔍 조회", key=_k("btn_search"), type="primary", width="stretch")
        st.caption("입력 후 Enter 를 누르거나 조회 버튼을 누르면 반영됩니다.")

        if st.button("➕ 차트 추가", key=_k("btn_add_chart"), width="stretch",
                     disabled=not ALLOW_ADD_CHART,
                     help=None if ALLOW_ADD_CHART else "지금은 차트 추가를 막아 두었습니다."):
            _sync_charts_from_widgets(charts)
            charts.append(_new_chart(f"차트 {len(charts) + 1}"))
            _set_charts(charts)
            _purge_widget_keys()
            st.rerun()


# =============================================================================
# 네이버 데이터랩 API
# =============================================================================
@st.cache_data(ttl=1800, show_spinner=False)
def _fetch_naver_trend(body_json: str, client_id: str, client_secret: str) -> tuple[int, dict]:
    """body_json 은 캐시 키로 쓰기 위해 정렬된 JSON 문자열로 받는다. (30분 캐시)"""
    resp = requests.post(
        "https://openapi.naver.com/v1/datalab/search",
        headers={
            "X-Naver-Client-Id": client_id,
            "X-Naver-Client-Secret": client_secret,
            "Content-Type": "application/json",
        },
        data=body_json.encode("utf-8"),
        timeout=15,
    )
    if resp.status_code != 200:
        return resp.status_code, {"error": resp.text}
    return 200, resp.json()


# =============================================================================
# 본문 렌더링
# =============================================================================
def _render_empty_example() -> None:
    img = (f'<img src="{escape(EXAMPLE_IMG_URL)}" style="width:100%;opacity:0.45;display:block;" />'
           if EXAMPLE_IMG_URL else '<div style="height:220px;background:#F5F7FA;"></div>')
    st.markdown(
        f"""
        <div style="text-align:center;padding:2rem 1rem;">
            <p style="color:#172033;font-size:1.1rem;font-weight:800;margin-bottom:.3rem;">📋 예시 화면</p>
            <p style="color:#68748A;font-size:.92rem;margin-bottom:1.2rem;">
                왼쪽 사이드바에서 주제어와 하위 검색어를 입력하면<br>
                아래와 같이 네이버 검색 트렌드 비교 결과가 표시됩니다.
            </p>
            <div style="position:relative;border:1px solid #E4E9F1;border-radius:10px;overflow:hidden;">
                {img}
                <div style="position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);
                            background:rgba(255,255,255,.85);border-radius:8px;padding:.6rem 1.4rem;
                            font-size:1rem;font-weight:800;color:#354158;box-shadow:0 2px 8px rgba(0,0,0,.08);">
                    예시 화면입니다
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_chart_and_table(df: pd.DataFrame, key_suffix: str) -> None:
    if df.empty:
        return

    keywords = list(df["keyword"].unique())

    # ── 라인 차트 ──
    fig = go.Figure()
    for i, kw in enumerate(keywords):
        kw_df = df[df["keyword"] == kw].sort_values("period")
        fig.add_trace(go.Scatter(
            x=kw_df["period"], y=kw_df["ratio"], name=kw, mode="lines+markers",
            line={"color": LINE_COLORS[i % len(LINE_COLORS)], "width": 2.4},
            marker={"size": 4},
            hovertemplate=f"{escape(kw)}<br>%{{x}}<br>검색량 %{{y}}<extra></extra>",
        ))
    fig.update_layout(
        height=380, margin={"l": 20, "r": 20, "t": 20, "b": 20},
        paper_bgcolor="#FFFFFF", plot_bgcolor="#FFFFFF", hovermode="x unified",
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.0, "x": 0},
        font={"family": "Pretendard, Malgun Gothic, sans-serif", "color": "#4C586D", "size": 11},
        dragmode=False,  # 드래그 줌/팬 끔 (그래프 잡아 끌면 화면 튀는 문제 방지)
    )
    fig.update_yaxes(tickformat=".0f", gridcolor="#E8ECF2", zeroline=False, title_text="검색량 (상대)")
    fig.update_xaxes(showgrid=False)
    st.plotly_chart(fig, use_container_width=True,
                    config={"displayModeBar": False, "scrollZoom": False},
                    key=_k("line_chart", key_suffix))

    # ── 표: 보고서 모양 — 기간(최근부터) × 주제어 (값 · 직전 기간 대비 · 주제어1 대비 차이) ──
    from lib import report_table as rt
    pivot = df.pivot_table(index="period", columns="keyword", values="ratio", aggfunc="first").fillna(0)
    kw_list = [kw for kw in keywords if kw in pivot.columns]
    st.markdown("##### 📋 검색량 추이 표")
    rt.inject()
    st.markdown(rt.table_html([str(p_) for p_ in pivot.index], {k: list(pivot[k]) for k in kw_list},
                              rt.compare_cols(kw_list, LINE_COLORS)), unsafe_allow_html=True)
    st.caption("값 = 조회기간 내 최대 검색량 = 100 기준 상대값 · 최근 기간이 맨 위 · 직전 기간 대비 = 바로 앞 기간"
               "(바로 아래 줄)과의 증감률 · 주제어1 대비 차이 = 그 주제어 값 − 주제어1 값")


def _render_one_chart(chart: dict, idx: int, client_id: str, client_secret: str) -> pd.DataFrame:
    query = _chart_to_query(chart)
    topics = query["topics"]
    chart_name = str(chart.get("name") or f"차트 {idx + 1}").strip()

    st.markdown(
        f'<h3 style="margin:1.2rem 0 .5rem;color:#172033;font-size:1.15rem;font-weight:800;">'
        f'📊 {escape(chart_name)}</h3>',
        unsafe_allow_html=True,
    )
    if not topics:
        st.caption("이 차트에 입력된 주제어가 없습니다. 사이드바에서 주제어와 하위 검색어를 입력하세요.")
        return pd.DataFrame()

    body = {
        "startDate": query["start"].strftime("%Y-%m-%d"),
        "endDate": query["end"].strftime("%Y-%m-%d"),
        "timeUnit": UNIT_MAP.get(query["unit"], "date"),
        "keywordGroups": topics,
    }

    try:
        status, data = _fetch_naver_trend(
            json.dumps(body, sort_keys=True, ensure_ascii=False), client_id, client_secret
        )
    except Exception as e:
        st.error("API 호출 실패")
        with st.expander("오류 상세"):
            st.exception(e)
        return pd.DataFrame()

    if status != 200:
        st.error(f"API 오류: {status} - {data}")
        return pd.DataFrame()

    # 네이버 API 는 기간 내 검색량이 전부 0인 주제어의 data 를 빈 배열로 준다.
    # → 값이 있는 주제어들의 period 로 '전체 기간 축'을 만들고, 없는 칸은 0 으로 채운다.
    results = data.get("results", [])
    all_periods = sorted({p["period"] for r in results for p in r.get("data", [])})

    rows = []
    for r in results:
        pt = {p["period"]: p["ratio"] for p in r.get("data", [])}
        for period in all_periods:
            rows.append({"keyword": r["title"], "period": period, "ratio": pt.get(period, 0)})

    if not rows:
        st.info("검색 트렌드 결과가 없습니다. (조회 기간 동안 모든 주제어의 검색량이 0입니다.)")
        with st.expander("디버그: API 요청/응답"):
            st.json({"request_body": body, "response": data})
        return pd.DataFrame()

    # 조회 조건 요약 칩
    kw_names = " vs ".join(t["groupName"] for t in topics)
    period_str = (f'{query["start"].strftime("%Y.%m.%d")} ~ {query["end"].strftime("%Y.%m.%d")} '
                  f'({query["unit"]})')
    sub_chips = "".join(
        f'<span class="nt-filter-chip"><strong>{escape(t["groupName"])}</strong>: '
        f'{escape(", ".join(t["keywords"]))}</span>'
        for t in topics if t.get("keywords")
    )
    st.markdown(
        '<div class="nt-filter-strip">'
        '<div class="nt-filter-row">'
        f'<span class="nt-filter-label">검색어</span>'
        f'<span class="nt-filter-chip"><strong>{escape(kw_names)}</strong></span>'
        f'<span class="nt-filter-label" style="margin-left:.6rem;">기간</span>'
        f'<span class="nt-filter-chip"><strong>{escape(period_str)}</strong></span>'
        '</div>'
        + (f'<div class="nt-filter-row"><span class="nt-filter-label">하위검색어</span>{sub_chips}</div>'
           if sub_chips else "")
        + '</div>',
        unsafe_allow_html=True,
    )

    df = pd.DataFrame(rows)
    _render_chart_and_table(df, key_suffix=str(idx))
    return df


# =============================================================================
# 연도별 빠른 조회 — 본문 위쪽. 검색어 버튼 → 기간 · 시작 · 끝 · 단위 → 해마다 1~12월 선을 겹쳐 그린다
#   검색어마다 따로 API 를 부른다 (검색어끼리 기준이 섞이지 않게). 한 검색어 안에서는 전체 기간을 한 번에
#   받으므로 그 기간 최대 = 100 기준 → 해끼리는 비교된다.
# =============================================================================
def _y_quick_range(name: str) -> tuple[date, date]:
    today = date.today()
    n = YEAR_QUICK.get(name, 3)
    return max(DATALAB_MIN, date(today.year - n + 1, 1, 1)), today


def _on_year_quick() -> None:
    """빠른 기간 → 시작 · 종료일. 고른 버튼은 눌린 채(색) 둔다.
    같은 버튼을 다시 눌러 꺼지면 — 날짜는 그대로라 그 기간이 여전히 적용 중이니 다시 켜 둔다."""
    ss = st.session_state
    name = ss.get(_k("y", "quick"))
    if name in YEAR_QUICK:
        ss[_k("y", "start")], ss[_k("y", "end")] = _y_quick_range(name)
        ss[_k("y", "quick_last")] = name
        return
    last = ss.get(_k("y", "quick_last"))
    if last in YEAR_QUICK and (ss.get(_k("y", "start")), ss.get(_k("y", "end"))) == _y_quick_range(last):
        ss[_k("y", "quick")] = last


def _on_year_dates() -> None:
    """시작 · 종료일을 직접 바꾸면 빠른 기간 버튼은 아무것도 안 눌린 상태로."""
    st.session_state[_k("y", "quick")] = None
    st.session_state[_k("y", "quick_last")] = None


def _year_frame(points: list[dict], unit: str = "월간") -> pd.DataFrame:
    """API data → year · x · label · ratio.
    월간: x = 1~12.  주간 · 일간: 한 달을 1~4주차 4칸으로 나눠 x = 월 + (주차-1)/4 + 그 주 안 위치/4
      (1주차 1~7일 · 2주차 8~14일 · 3주차 15~21일 · 4주차 22일~말일) → x축의 주차 눈금과 칸이 맞는다."""
    df = pd.DataFrame(points)
    if df.empty:
        return df
    d = pd.to_datetime(df["period"])
    df["year"] = d.dt.year
    df["ratio"] = pd.to_numeric(df["ratio"], errors="coerce").fillna(0.0)
    if unit == "월간":
        df["x"] = d.dt.month.astype(float)
        df["label"] = d.dt.month.astype(str) + "월"
        return df
    day, dim = d.dt.day, d.dt.days_in_month
    wk = ((day - 1) // 7 + 1).clip(upper=4)
    wk_start = (wk - 1) * 7 + 1
    wk_len = (dim - 21).where(wk == 4, 7)
    df["x"] = d.dt.month + (wk - 1) / 4 + (day - wk_start) / wk_len / 4
    df["label"] = d.dt.month.astype(str) + "월 " + wk.astype(str) + "주차"
    return df


def _render_year_chart_body(df: pd.DataFrame, keyword: str, unit: str, idx: int) -> None:
    """검색어 하나 = 차트 하나 (그 검색어 혼자 조회한 값)."""
    years = sorted(df["year"].unique())
    latest = years[-1]
    fig = go.Figure()
    for i, y in enumerate(years):
        yd = df[df["year"] == y].sort_values("x")
        is_latest = y == latest
        fig.add_trace(go.Scatter(
            x=yd["x"], y=yd["ratio"], name=f"{y}년", customdata=yd[["period", "label"]].to_numpy(),
            mode="lines+markers" if unit == "월간" else "lines",
            line={"color": YEAR_LATEST_COLOR if is_latest else YEAR_COLORS[i % len(YEAR_COLORS)],
                  "width": 3.2 if is_latest else 2.0},
            marker={"size": 6 if is_latest else 5},
            hovertemplate=f"{y}년 %{{customdata[1]}} (%{{customdata[0]}})<br>검색량 %{{y:.1f}}<extra></extra>",
        ))
    weekly = unit != "월간"
    fig.update_layout(
        height=340, margin={"l": 10, "r": 10, "t": 20, "b": 52 if weekly else 20},
        paper_bgcolor="#FFFFFF", plot_bgcolor="#FFFFFF",
        hovermode="closest" if weekly else "x unified",
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.0, "x": 0},
        font={"family": "Pretendard, Malgun Gothic, sans-serif", "color": "#4C586D", "size": 11},
        dragmode=False,
    )
    if not weekly:
        fig.update_xaxes(tickvals=list(range(1, 13)), ticktext=[f"{m}월" for m in range(1, 13)],
                         range=[0.6, 12.4], showgrid=False)
    else:
        # 두 줄 눈금 — 윗줄 = 주차(1~4, 칸 가운데), 아랫줄 = 월(그 달 4칸의 가운데).
        #   달 경계는 진한 세로선, 주차 경계는 옅은 점선
        fig.update_xaxes(
            tickvals=[m + (w - 1) / 4 + 1 / 8 for m in range(1, 13) for w in range(1, 5)],
            ticktext=[str(w) for _ in range(1, 13) for w in range(1, 5)],
            tickfont={"size": 9, "color": "#8C96A6"}, tickangle=0, range=[1, 13], showgrid=False,
            minor={"tickvals": [m + w / 4 for m in range(1, 13) for w in range(1, 4)],
                   "showgrid": True, "gridcolor": "#EEF1F5", "griddash": "dot"},
        )
        for m in range(2, 13):
            fig.add_vline(x=m, line_width=1, line_color="#D5DCE6", layer="below")
        for m in range(1, 13):
            fig.add_annotation(x=m + 0.5, y=0, xref="x", yref="paper", yshift=-34, showarrow=False,
                               text=f"<b>{m}월</b>", font={"size": 11, "color": "#4C586D"})
    fig.update_yaxes(tickformat=".0f", gridcolor="#E8ECF2", zeroline=False, title_text="검색량 (상대)",
                     rangemode="tozero")
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False, "scrollZoom": False},
                    key=_k("y", "chart", idx))


@st.fragment
def render_year_chart() -> None:
    """본문 위쪽 연도별 비교 차트. 검색어 · 기간을 모두 본문에서 고른다 (사이드바 안 씀)."""
    cid, csec = _get_naver_keys()
    if not (cid and csec):
        return                                     # 키 안내는 아래 render_trend_tab 이 한 번만 띄운다
    _inject_css()
    ss = st.session_state
    if not (isinstance(ss.get(_k("y", "start")), date) and isinstance(ss.get(_k("y", "end")), date)):
        ss[_k("y", "start")], ss[_k("y", "end")] = _y_quick_range(YEAR_DEFAULT_QUICK)
        ss[_k("y", "quick")] = ss[_k("y", "quick_last")] = YEAR_DEFAULT_QUICK   # 처음 기간 = 그 버튼 눌린 상태
    # 검색어 목록을 바꿨을 때 예전 검색어가 선택에 남아 있으면 뺀다 (없는 선택지면 위젯이 오류)
    if isinstance(ss.get(_k("y", "kws")), list):
        ss[_k("y", "kws")] = [k for k in ss[_k("y", "kws")] if k in YEAR_KEYWORDS]
    if ss.get(_k("y", "unit")) not in UNITS:
        ss[_k("y", "unit")] = "월간"

    with st.container(border=True, key="card_nt_year"):
        st.markdown("### 📅 연도별 빠른 조회")
        st.caption("검색어를 고르면 검색어마다 따로 조회해서 해마다 1~12월 선을 겹쳐 보여 줍니다. "
                   "왼쪽 사이드바 조건과는 상관없습니다.")

        # 조건 상자 (app.py 의 [class*="st-key-periodbox"] CSS)
        today = date.today()
        with st.container(border=True, key="periodbox_nt_year"):
            st.markdown('<div class="period-title">🔎 조회 조건</div>', unsafe_allow_html=True)
            c_kw, c_q, c_d0, c_d1, c_u = st.columns([1.7, 2.6, 1.15, 1.15, 1.6], gap="small",
                                                    vertical_alignment="bottom")
            picked = c_kw.pills("검색어", YEAR_KEYWORDS, key=_k("y", "kws"), selection_mode="multi")
            c_q.pills("빠른 기간", list(YEAR_QUICK), key=_k("y", "quick"), on_change=_on_year_quick)
            d0 = c_d0.date_input("시작일", key=_k("y", "start"), min_value=DATALAB_MIN, max_value=today,
                                 format="YYYY-MM-DD", on_change=_on_year_dates)
            d1 = c_d1.date_input("종료일", key=_k("y", "end"), min_value=DATALAB_MIN, max_value=today,
                                 format="YYYY-MM-DD", on_change=_on_year_dates)
            unit = c_u.segmented_control("단위", UNITS, key=_k("y", "unit"), required=True)
        if d0 > d1:
            d0, d1 = d1, d0

        kws = [k for k in YEAR_KEYWORDS if k in (picked or [])]     # 버튼 순서대로 (왼쪽 → 오른쪽, 위 → 아래)
        if not kws:
            st.info("검색어를 하나 이상 고르세요. 여러 개 고르면 검색어마다 차트가 한 줄에 2개씩 나옵니다.")
            return

        # 검색어마다 따로 요청 → 각 차트는 그 검색어 혼자의 기준(그 기간 최대 = 100). 서로 영향을 안 받는다.
        # 한 줄에 YEAR_PER_ROW 개씩 나란히. 그 줄에 남은 차트 수만큼만 칸을 나눠서
        #   1개만 고르거나 마지막 줄에 하나 남으면 전체 폭으로 그린다 (옆 칸이 비지 않게)
        for r in range(0, len(kws), YEAR_PER_ROW):
            if r:
                st.divider()
            row = kws[r:r + YEAR_PER_ROW]
            cols = st.columns(len(row), gap="medium")
            for j, k in enumerate(row):
                with cols[j]:
                    _render_year_one(k, r + j, d0, d1, unit, cid, csec)


def _render_year_one(k: str, i: int, d0: date, d1: date, unit: str, cid: str, csec: str) -> None:
    """검색어 하나 조회 → 제목 · 조회 범위 · 차트."""
    st.markdown(f"#### {escape(k)}")
    body = {
        "startDate": d0.strftime("%Y-%m-%d"),
        "endDate": d1.strftime("%Y-%m-%d"),
        "timeUnit": UNIT_MAP.get(unit, "month"),
        "keywordGroups": [{"groupName": k, "keywords": [k]}],
    }
    try:
        with st.spinner(f"'{k}' 불러오는 중…"):
            status, data = _fetch_naver_trend(json.dumps(body, sort_keys=True, ensure_ascii=False), cid, csec)
    except Exception as e:  # noqa: BLE001
        st.error(f"'{k}' API 호출 실패")
        with st.expander("오류 상세"):
            st.exception(e)
        return
    if status != 200:
        st.error(f"'{k}' API 오류: {status} - {data}")
        return
    results = data.get("results") or [{}]
    df = _year_frame(results[0].get("data") or [], unit)
    if df.empty:
        st.info(f"'{k}' 검색 결과가 없습니다. (조회 기간 동안 검색량이 0입니다.)")
        return
    st.caption(f"{d0:%Y.%m.%d} ~ {d1:%Y.%m.%d} · {unit} · 이 검색어의 기간 중 최대 = 100 기준 상대값")
    _render_year_chart_body(df, k, unit, i)
    render_year_table(df, k)


def render_year_table(df: pd.DataFrame, k: str) -> None:
    """연도별 차트 밑 표 — 월(주차) × 연도 (최근 해부터 · 값 · 바로 전 해 대비). 구글 연도별 화면도 이 함수를 쓴다."""
    from lib import report_table as rt
    st.markdown(f"##### 📋 {escape(k)} · 연도별 표")
    rt.inject()
    st.markdown(rt.year_table_html(df), unsafe_allow_html=True)
    st.caption("최근 해부터 · 'YYYY년 대비' = 바로 전 해 같은 기간과의 증감률 · 평균 줄은 두 해 모두 값이 있는 "
               "기간끼리만 비교 (올해가 덜 찬 경우)")


@st.fragment
def render_trend_tab() -> None:
    """탭 본문. 조건은 render_trend_conditions() 가 먼저 렌더돼 있어야 한다.
    차트 블록마다 독립 API 호출 → 독립 차트/표. 첫 차트 결과는 session_state['nt_trend_data'] 에 남긴다."""
    _inject_css()
    cid, csec = _get_naver_keys()
    if not (cid and csec):
        st.warning(
            "네이버 API 키가 설정되지 않았습니다. `.streamlit/secrets.toml` 에 아래처럼 넣어주세요.\n\n"
            "```toml\n[naver]\nclient_id = \"...\"\nclient_secret = \"...\"\n```\n\n"
            "**발급 방법:** [developers.naver.com](https://developers.naver.com/apps) → "
            "애플리케이션 등록 → 데이터랩(검색어트렌드) 체크 → Client ID/Secret 복사"
        )
        return

    # 위 '연도별 빠른 조회'와 헷갈리지 않게 — 여기부터는 사이드바 조건으로 그리는 구역
    st.markdown("### 🔍 검색어 비교")
    st.caption("왼쪽 사이드바 '검색어 비교 조건'에서 주제어 · 하위 검색어 · 기간을 넣으면 여기에 그려집니다.")

    charts = _get_charts()
    has_any = any(str(t.get("name", "")).strip() for c in charts for t in (c.get("topics") or []))
    if not has_any:
        _render_empty_example()
        return

    first_df, first_query = None, None
    for idx, chart in enumerate(charts):
        df = _render_one_chart(chart, idx, cid, csec)
        if first_df is None and not df.empty:
            first_df, first_query = df, _chart_to_query(chart)

    # (선택) AI 요약 등 다른 기능에서 쓰라고 첫 차트 결과를 남겨둔다.
    if first_df is not None:
        st.session_state[f"{KEY_PREFIX}trend_data"] = first_df
        st.session_state[f"{KEY_PREFIX}trend_data_meta"] = {
            "start": str(first_query["start"]),
            "end": str(first_query["end"]),
            "unit": str(first_query["unit"]),
        }


def render_naver_trend() -> None:
    """단독 페이지/탭용: 사이드바 조건 + 본문을 한 번에 그린다."""
    render_trend_conditions(active=True)
    render_year_chart()                            # 위: 연도별 비교 (본문에서 검색어 고르기)
    render_trend_tab()                             # 아래: 사이드바 조건 차트


# 단독 실행 테스트:  streamlit run lib/naver_trend.py
if __name__ == "__main__":
    st.set_page_config(page_title=TAB_TITLE, layout="wide")
    st.title(f"🔍 {TAB_TITLE}")
    render_naver_trend()
