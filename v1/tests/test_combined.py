"""통합 비교 · 구글 트렌드 받아오기 시험 — 가짜 값만 (실제 API 를 부르지 않는다).
  python -m unittest -v
"""
from __future__ import annotations

import os
import sys
import unittest
from datetime import date

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from lib import combined as cb  # noqa: E402
from lib import google_trend as gt  # noqa: E402


class Calc(unittest.TestCase):
    def test_parse_topics(self):
        t = cb.parse_topics([("중개사", "공인중개사, 중개사 시험"), ("", "x"), ("공무원", ""), ("공무원", "")])
        self.assertEqual(t[0], {"name": "중개사", "query": "중개사", "keywords": ["공인중개사", "중개사 시험"]})
        self.assertEqual(t[1], {"name": "공무원", "query": "공무원", "keywords": ["공무원"]})   # 비우면 검색어 그대로
        self.assertEqual(t[2]["query"], "공무원")                                     # 구글엔 (2) 없이
        self.assertEqual(t[2]["name"], "공무원 (2)")                                   # 이름 겹치면 (2)
        self.assertEqual(len(t), 3)

    def test_google_query(self):
        self.assertEqual(gt.google_query("중개사", ["공인중개사", "중개사 시험"]), "공인중개사 + 중개사 시험")
        self.assertEqual(gt.google_query("중개사", []), "중개사")

    def test_naver_frame_fills_zero(self):
        data = {"results": [{"title": "A", "data": [{"period": "2026-01-01", "ratio": 50},
                                                   {"period": "2026-01-03", "ratio": 100}]}]}
        f = cb.naver_frame(data, date(2026, 1, 1), date(2026, 1, 3))
        self.assertEqual(f["value"].tolist(), [50.0, 0.0, 100.0])

    def test_bucket_week_sunday_and_month(self):
        f = pd.DataFrame({"date": pd.to_datetime(["2026-01-04", "2026-01-05", "2026-01-10", "2026-01-11"]),
                          "keyword": "A", "value": [10.0, 20.0, 30.0, 40.0]})
        w = cb.bucket(f, "주별")                                    # 1/4 = 일요일 → 1/4~1/10 한 주
        self.assertEqual(w["date"].dt.strftime("%m-%d").tolist(), ["01-04", "01-11"])
        self.assertEqual(w["value"].tolist(), [20.0, 40.0])
        m = cb.bucket(f, "월별")
        self.assertEqual(m["value"].tolist(), [25.0])

    def test_wide_table(self):
        n = pd.DataFrame({"date": pd.to_datetime(["2026-01-01", "2026-01-02"]), "keyword": "A", "value": [10.0, 20.0]})
        g = n.assign(value=[50.0, 100.0])
        t = cb.wide_table({"네이버": n, "구글": g}, ["A"])
        self.assertEqual(list(t.columns), [("A", "네이버"), ("A", "구글")])
        self.assertEqual(t.iloc[1].tolist(), [20.0, 100.0])

    def test_step_of(self):
        d = pd.DataFrame({"date": pd.date_range("2026-01-04", periods=4, freq="7D"), "keyword": "A", "value": 1.0})
        self.assertEqual(cb.step_of(d), "주별")


class Google(unittest.TestCase):
    def test_serpapi_to_frame(self):
        data = {"interest_over_time": {"timeline_data": [
            {"date": "Jan 4 – 10, 2026", "timestamp": "1767452400",           # 2026-01-04 00:00 KST
             "values": [{"query": "a + b", "query_index": 0, "value": "40", "extracted_value": 40},
                        {"query": "c", "query_index": 1, "value": "<1", "extracted_value": 0}]}]}}
        f = gt.serpapi_to_frame(data, ["중개사", "공무원"])
        self.assertEqual(f["keyword"].tolist(), ["중개사", "공무원"])
        self.assertEqual(f["value"].tolist(), [40.0, 0.0])
        self.assertEqual(f["date"].iloc[0], pd.Timestamp("2026-01-04"))

    def test_fake_like_google(self):
        fk = gt.FakeFetcher()
        f = fk.fetch(gt.TrendRequest(("a", "b"), ("A", "B"), date(2025, 1, 1), date(2025, 12, 31)))
        self.assertEqual(cb.step_of(f), "주별")                         # 1년 = 주별 (구글처럼)
        self.assertEqual(f["value"].max(), 100.0)                       # 같이 조회한 것 중 최대 = 100
        self.assertEqual(list(f.columns), gt.STD_COLS)                  # 내부 표준 포맷
        short = fk.fetch(gt.TrendRequest(("a",), ("A",), date(2025, 1, 1), date(2025, 3, 31)))
        self.assertEqual(cb.step_of(short), "일별")

    def test_request_rules(self):
        with self.assertRaises(ValueError):
            gt.TrendRequest(tuple("abcdef"), tuple("ABCDEF"), date(2025, 1, 1), date(2025, 1, 2))   # 6개
        with self.assertRaises(ValueError):
            gt.TrendRequest(("a",), ("A", "B"), date(2025, 1, 1), date(2025, 1, 2))

    def test_serpapi_fetcher_with_fake_http(self):
        """SerpApiFetcher — HTTP 는 가짜. 보낸 값 · 오류 때 키를 가리는지."""
        class Resp:
            def __init__(self, code, data):
                self.status_code, self._d, self.text = code, data, str(data)
            def json(self):
                return self._d
        class Http:
            def __init__(self, resp):
                self.resp, self.sent = resp, None
            def get(self, url, params, timeout):
                self.sent = params
                return self.resp
        ok = {"interest_over_time": {"timeline_data": [
            {"timestamp": "1767452400", "values": [{"query_index": 0, "extracted_value": 7}]}]}}
        h = Http(Resp(200, ok))
        f = gt.SerpApiFetcher("KEY123", h).fetch(gt.TrendRequest(("a + b",), ("A",), date(2026, 1, 1), date(2026, 1, 31)))
        self.assertEqual(h.sent["q"], "a + b")
        self.assertEqual(h.sent["date"], "2026-01-01 2026-01-31")
        self.assertEqual(h.sent["geo"], "KR")
        self.assertEqual(f["value"].tolist(), [7.0])
        bad = Http(Resp(401, {"error": "Invalid API key KEY123"}))
        with self.assertRaises(RuntimeError) as cm:
            gt.SerpApiFetcher("KEY123", bad).fetch(gt.TrendRequest(("a",), ("A",), date(2026, 1, 1), date(2026, 1, 2)))
        self.assertNotIn("KEY123", str(cm.exception))                   # 오류 글에 키가 안 남는다

    def test_provider_name(self):
        self.assertEqual(gt.provider_name({}, has_key=False), "fake")
        self.assertEqual(gt.provider_name({}, has_key=True), "serpapi")
        self.assertEqual(gt.provider_name({"GTRENDS_PROVIDER": "official"}, has_key=True), "official")

    def test_official_not_ready(self):
        f = gt.get_fetcher("official")
        self.assertEqual(f.scale, "consistent")
        with self.assertRaises(NotImplementedError):
            f.fetch(gt.TrendRequest(("a",), ("A",), date(2025, 1, 1), date(2025, 1, 31)))
        self.assertEqual(gt.get_fetcher("serpapi").scale, "per_request")


class Render(unittest.TestCase):
    """화면을 가짜 자료로 그려 본다 — 네이버 API 는 가짜 함수로 바꾸고, 구글은 fake 공급자."""

    def _app(self, sources: str):
        from streamlit.testing.v1 import AppTest
        script = f"""
import sys
sys.path.insert(0, {ROOT!r})
import os
os.environ["GTRENDS_PROVIDER"] = "fake"
os.environ["NAVER_CLIENT_ID"] = "x"
os.environ["NAVER_CLIENT_SECRET"] = "y"
import pandas as pd
from lib import combined as cb, naver_trend as nt

def fake_naver(body_json, cid, csec):
    import json
    b = json.loads(body_json)
    days = pd.date_range(b["startDate"], b["endDate"], freq="D")
    return 200, {{"results": [{{"title": g["groupName"], "data": [{{"period": f"{{d:%Y-%m-%d}}", "ratio": (d.day * (i + 1)) % 100}}
                                                                 for d in days]}} for i, g in enumerate(b["keywordGroups"])]}}
nt._fetch_naver_trend = fake_naver
from lib import google_trend as gt
_orig = gt.FakeFetcher.fetch
def _spy(self, req):
    import streamlit as st
    st.session_state.setdefault("_sent", []).append(req.queries)
    return _orig(self, req)
gt.FakeFetcher.fetch = _spy
cb.render({sources})
"""
        return AppTest.from_string(script).run(timeout=60)

    def test_compare_renders(self):
        KP = "cb_"
        at = self._app('("네이버", "구글")')
        self.assertFalse(at.exception, [e.value for e in at.exception])
        at.text_input(key="cb_t0").set_value("중개사")
        at.text_input(key="cb_k0").set_value("공인중개사,중개사 시험")
        at.text_input(key="cb_t1").set_value("공무원")
        at.button(key=KP + "go").click().run(timeout=60)
        self.assertFalse(at.exception, [e.value for e in at.exception])
        SENT = list(at.session_state["_sent"])
        md = "\n".join(m.value for m in at.markdown)
        self.assertIn("가짜 데이터", "\n".join(w.value for w in at.warning))
        self.assertIn("<table", md)                                     # 표가 나온다
        self.assertIn(">네이버 값</th>", md)                              # 검색어마다 네이버 · 구글 (값 · 전기비)
        self.assertIn(">구글 직전 기간 대비</th>", md)
        self.assertNotIn("대비 차이</th>", md)                              # 네이버 · 구글끼리 빼지 않는다
        self.assertEqual(at.get("toggle"), [])                              # 100 다시 맞추기 없음
        self.assertEqual(len(at.get("plotly_chart")), 2)                # 검색어별 = 주제어 2개 → 그래프 2개
        self.assertEqual(set(SENT), {("중개사", "공무원")})                  # 구글엔 검색어 그대로 (하위 검색어 안 씀)
        at.segmented_control(key="cb_view").set_value("출처별 (검색어끼리)").run(timeout=60)
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertEqual(len(at.get("plotly_chart")), 2)                # 출처별 = 네이버 · 구글 2개
        for u in ("월별", "일별"):
            at.segmented_control(key="cb_unit").set_value(u)
            at.button(key=KP + "go").click().run(timeout=60)
            self.assertFalse(at.exception, [e.value for e in at.exception])

    def test_google_only_renders(self):
        KP = "gg_"
        at = self._app('("구글",), kp="gg_"')
        at.text_input(key="gg_t0").set_value("중개사")
        at.button(key=KP + "go").click().run(timeout=60)
        self.assertFalse(at.exception, [e.value for e in at.exception])
        md = "\n".join(m.value for m in at.markdown)
        self.assertNotIn("네이버 값", md)
        self.assertIn('class="rt"', md)
        self.assertEqual([w.key for w in at.text_input], ["gg_t0", "gg_t1"])   # 구글만 = 검색어 칸만 (하위 검색어 없음)


class Tables(unittest.TestCase):
    def test_table_html(self):
        from lib import report_table as rt
        h = rt.table_html(["1월", "2월"], {"A": [50.0, 100.0], "B": [40.0, 30.0]},
                          rt.compare_cols(["A", "B"], ["#111", "#222"]))
        self.assertIn('<tr class="summary"><td>평균</td>', h)
        self.assertIn("▲100.0%", h)                                      # A 2월 vs 1월
        self.assertIn("▼25.0%", h)                                       # B 2월 vs 1월
        self.assertIn(">A 대비 차이</th>", h)
        self.assertLess(h.index("<td>2월</td>"), h.index("<td>1월</td>"))     # 최근 기간이 위
        self.assertNotIn("전기비", h)
        long = rt.table_html([str(i) for i in range(200)], {"A": [1.0] * 200}, rt.compare_cols(["A"], ["#111"]))
        self.assertIn(f"height:{rt.BOX_H}px", long)                      # 줄이 많으면 처음 높이를 줄이고 끌어서 본다
        self.assertIn("-70.0", h)                                         # B − A (2월)
        self.assertEqual(h.count("<tr"), 2 + 1 + 2)

    def test_year_table_html(self):
        from lib import naver_trend as nt
        from lib import report_table as rt
        pts = [{"period": f"{y}-{m:02d}-01", "ratio": r} for y, rs in ((2025, (10, 20)), (2026, (20,)))
               for m, r in zip((1, 2), rs)]
        h = rt.year_table_html(nt._year_frame(pts, "월간"))
        self.assertIn(">2025년</th>", h)
        self.assertIn(">2026년</th>", h)
        self.assertIn("▲100.0%", h)                                      # 1월 20 vs 10 · 평균도 (1월끼리)
        self.assertEqual(h.count("▲100.0%"), 2)
        self.assertIn("<td>2월</td>", h)
        self.assertLess(h.index(">2026년</th>"), h.index(">2025년</th>"))   # 최근 해부터
        self.assertIn(">2025년 대비</th>", h)

    def test_year_points(self):
        from lib import google_page as gp
        f = pd.DataFrame({"date": pd.to_datetime(["2026-01-04", "2026-01-11", "2026-02-01"]), "keyword": "A",
                          "value": [10.0, 30.0, 50.0]})
        pts, u = gp.year_points(f, "월간")
        self.assertEqual(u, "월간")
        self.assertEqual(pts, [{"period": "2026-01-01", "ratio": 20.0}, {"period": "2026-02-01", "ratio": 50.0}])
        m = pd.DataFrame({"date": pd.date_range("2020-01-01", periods=3, freq="MS"), "keyword": "A", "value": 1.0})
        self.assertEqual(gp.year_points(m, "주간")[1], "월간")                # 구글이 월별만 주면 월간으로


class Pages(unittest.TestCase):
    def test_google_page_year_and_compare(self):
        from streamlit.testing.v1 import AppTest
        at = AppTest.from_string(f"""
import sys, os
sys.path.insert(0, {ROOT!r})
os.environ["GTRENDS_PROVIDER"] = "fake"
from lib import google_page
google_page.render()
""").run(timeout=60)
        self.assertFalse(at.exception, [e.value for e in at.exception])
        at.text_input(key="gy_typed").set_value("토익, 한국사").run(timeout=60)
        self.assertFalse(at.exception, [e.value for e in at.exception])
        md = "\n".join(m.value for m in at.markdown)
        self.assertIn("토익 · 연도별 표", md)
        self.assertEqual(len(at.expander), 0)                                # 표는 접지 않는다
        self.assertIn("년 대비</th>", md)
        at.segmented_control(key="gy_unit").set_value("주간").run(timeout=60)
        self.assertFalse(at.exception, [e.value for e in at.exception])
        at.text_input(key="gg_t0").set_value("토익")                          # 아래 검색어 비교
        at.text_input(key="gg_t1").set_value("토플")
        at.button(key="gg_go").click().run(timeout=60)
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertIn(">토익 대비 차이</th>", "\n".join(m.value for m in at.markdown))

    def test_naver_year_table(self):
        from streamlit.testing.v1 import AppTest
        from lib.naver_trend import YEAR_KEYWORDS
        nt_kw = YEAR_KEYWORDS[0]
        at = AppTest.from_string(f"""
import sys, os
sys.path.insert(0, {ROOT!r})
os.environ["NAVER_CLIENT_ID"] = "x"
os.environ["NAVER_CLIENT_SECRET"] = "y"
import pandas as pd
from lib import naver_trend as nt
nt._get_naver_keys = lambda: ("x", "y")
def fake(body_json, cid, csec):
    import json
    b = json.loads(body_json)
    days = pd.date_range(b["startDate"], b["endDate"], freq="MS")
    return 200, {{"results": [{{"title": g["groupName"], "data": [{{"period": f"{{d:%Y-%m-%d}}", "ratio": float(d.month * 5)}}
                                                                 for d in days]}} for g in b["keywordGroups"]]}}
nt._fetch_naver_trend = fake
nt.render_year_chart()
""").run(timeout=60)
        self.assertFalse(at.exception, [e.value for e in at.exception])
        at.button_group(key="nt_y_kws").set_value([nt_kw]).run(timeout=60)
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertIn("연도별 표", "\n".join(m.value for m in at.markdown))
        self.assertIn('class="rt"', "\n".join(m.value for m in at.markdown))


class NaverPage(unittest.TestCase):
    def test_naver_page_two_boxes_no_sidebar(self):
        """네이버 페이지 — 사이드바 조건 · 차트 이름 없이 연도별 상자 + 검색어 비교 상자."""
        from streamlit.testing.v1 import AppTest
        at = AppTest.from_string(f"""
import sys
sys.path.insert(0, {ROOT!r})
import json
import pandas as pd
import streamlit as st
from lib import naver_trend as nt, combined
nt._get_naver_keys = lambda: ("x", "y")
def fake(body_json, cid, csec):
    b = json.loads(body_json)
    days = pd.date_range(b["startDate"], b["endDate"], freq="D")
    return 200, {{"results": [{{"title": g["groupName"], "data": [{{"period": f"{{d:%Y-%m-%d}}", "ratio": float(d.day)}}
                                                                 for d in days]}} for g in b["keywordGroups"]]}}
nt._fetch_naver_trend = fake
nt.render_year_chart()
with st.container(border=True, key="card_nv_compare"):
    combined.render(("네이버",), kp="nv_", title="🔍 검색어 비교", inner_card=False)
""").run(timeout=60)
        self.assertFalse(at.exception, [e.value for e in at.exception])
        self.assertEqual(len(at.sidebar.text_input), 0)                       # 사이드바 조건 없음
        self.assertNotIn("차트 이름", "\n".join(w.label for w in at.text_input))
        self.assertEqual(at.get("selectbox"), [])                             # 네이버만 = 지역 칸 없음
        at.text_input(key="nv_t0").set_value("중개사")
        at.text_input(key="nv_k0").set_value("공인중개사,중개사 시험")
        at.text_input(key="nv_t1").set_value("공무원")
        at.button(key="nv_go").click().run(timeout=60)
        self.assertFalse(at.exception, [e.value for e in at.exception])
        md = "\n".join(m.value for m in at.markdown)
        self.assertIn(">중개사 대비 차이</th>", md)
        self.assertIn("🔍 검색어 비교", md)
        self.assertNotIn("구글", "\n".join(w.label for w in at.text_input))


class AppPages(unittest.TestCase):
    def test_app_and_naver_page_render(self):
        """app.py 첫 화면(통합 비교) · 네이버 페이지가 키 없이도 오류 없이 뜬다 (네이버는 키 안내)."""
        from streamlit.testing.v1 import AppTest
        os.environ["GTRENDS_PROVIDER"] = "fake"
        for k in ("NAVER_CLIENT_ID", "NAVER_CLIENT_SECRET"):
            os.environ.pop(k, None)
        at = AppTest.from_file(os.path.join(ROOT, "app.py")).run(timeout=60)
        self.assertFalse(at.exception, [e.value for e in at.exception])
        nv = AppTest.from_string(f"""
import sys
sys.path.insert(0, {ROOT!r})
from lib.naver_trend import render_naver_trend
render_naver_trend()
""").run(timeout=60)
        self.assertFalse(nv.exception, [e.value for e in nv.exception])   # 키 유무와 상관없이 (검색어 없음 = API 안 부름)


if __name__ == "__main__":
    unittest.main()
