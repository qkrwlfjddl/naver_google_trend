"""구글 트렌드 수집기 (Adapter) — 화면 · 잡은 이 파일의 TrendFetcher 만 쓰고 SerpApi 를 직접 부르지 않는다.

수집기 (get_fetcher(name) · 환경변수 GTRENDS_PROVIDER · 비우면 SerpApi 키가 있으면 serpapi, 없으면 fake)
  SerpApiFetcher   : SerpApi Google Trends (유료 · 키 = SERPAPI_KEY)            scale = "per_request"
  FakeFetcher      : 가짜 데이터 (개발 · 시험)                                   scale = "per_request"
  OfficialFetcher  : 공식 Google Trends API (알파 승인 후 fetch 만 채운다)        scale = "consistent"

내부 표준 포맷 (모든 수집기가 같은 모양으로 돌려준다 · DB 에도 이 모양으로 넣는다)
  DataFrame[date(datetime64) · keyword(str) · value(float)]   = STD_COLS
  keyword = 화면 이름 (TrendRequest.names) · 응답 JSON 모양은 수집기 안에서만 다룬다.

스케일 (scale)
  per_request : 요청할 때마다 그 요청 안에서 기간 최대 = 100 으로 다시 맞춘 값 (SerpApi · 구글 트렌드 화면)
                → 같은 요청에 넣은 검색어끼리만 비교된다
  consistent  : 요청이 달라도 같은 기준 (공식 API) → 따로 조회한 검색어끼리도 비교된다
"""
from __future__ import annotations

import math
import os
import zlib
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Protocol

import pandas as pd
import requests
import streamlit as st

MAX_QUERIES = 5                      # 구글 트렌드 한 요청 비교 최대 검색어 수
SERPAPI_URL = "https://serpapi.com/search.json"
GEO_DEFAULT = "KR"
TZ_KST = -540                        # SerpApi tz = UTC 와의 차이(분) · 한국 = -540
STD_COLS = ["date", "keyword", "value"]


@dataclass(frozen=True)
class TrendRequest:
    """한 번의 조회 — queries[i] 를 구글에 보내고 결과는 names[i] 이름으로 돌려받는다."""
    queries: tuple[str, ...]
    names: tuple[str, ...]
    start: date
    end: date
    geo: str = GEO_DEFAULT

    def __post_init__(self):
        if not self.queries:
            raise ValueError("검색어가 없습니다.")
        if len(self.queries) > MAX_QUERIES:
            raise ValueError(f"구글 트렌드는 한 요청에 검색어 {MAX_QUERIES}개까지입니다.")
        if len(self.queries) != len(self.names):
            raise ValueError("queries 와 names 의 개수가 다릅니다.")
        if self.start > self.end:
            raise ValueError("시작일이 종료일보다 늦습니다.")


class TrendFetcher(Protocol):
    name: str                        # 'serpapi' · 'fake' · 'official' (DB source 칸)
    scale: str                       # 'per_request' · 'consistent'

    def fetch(self, req: TrendRequest) -> pd.DataFrame:  # → STD_COLS
        ...


def _secret(section: str, key: str, env: str) -> str:
    try:
        sec = st.secrets
        if section in sec and sec[section].get(key):
            return str(sec[section][key])
        if sec.get(env):
            return str(sec[env])
    except Exception:  # noqa: BLE001 — secrets.toml 이 없으면 환경변수로
        pass
    return os.environ.get(env, "")


def serpapi_key() -> str:
    return _secret("serpapi", "api_key", "SERPAPI_KEY")


def provider_name(env: dict | None = None, has_key: bool | None = None) -> str:
    env = os.environ if env is None else env
    p = str(env.get("GTRENDS_PROVIDER") or "").strip().lower()
    if p:
        return p
    return "serpapi" if (serpapi_key() if has_key is None else has_key) else "fake"


def google_query(name: str, keywords: list[str]) -> str:
    """주제어 하나 → 구글 검색어. 하위 검색어가 여러 개면 'a + b' (구글 트렌드에서 '또는' 으로 합쳐 센다)."""
    kws = [k.strip() for k in keywords if k and k.strip()] or [name.strip()]
    return " + ".join(kws)


def empty() -> pd.DataFrame:
    return pd.DataFrame({"date": pd.Series(dtype="datetime64[ns]"), "keyword": pd.Series(dtype=str),
                         "value": pd.Series(dtype=float)})


# ───────────────────────── SerpApi ─────────────────────────
def serpapi_to_frame(data: dict, names: list[str] | tuple[str, ...]) -> pd.DataFrame:
    """SerpApi 응답(interest_over_time.timeline_data) → 표준 포맷. query_index 로 names 와 맞춘다.
    timestamp = 그 칸 시작 시각(UTC) → 한국 날짜. '<1' 은 extracted_value 0 으로 온다."""
    rows = []
    for p in (data.get("interest_over_time") or {}).get("timeline_data") or []:
        ts = p.get("timestamp")
        if ts is None:
            continue
        d = pd.Timestamp(int(ts), unit="s", tz="UTC").tz_convert("Asia/Seoul").normalize().tz_localize(None)
        for i, v in enumerate(p.get("values") or []):
            idx = v.get("query_index", i)
            nm = names[idx] if isinstance(idx, int) and idx < len(names) else str(v.get("query"))
            val = v.get("extracted_value")
            rows.append({"date": d, "keyword": nm, "value": float(val) if val is not None else 0.0})
    return pd.DataFrame(rows, columns=STD_COLS) if rows else empty()


class SerpApiFetcher:
    name, scale = "serpapi", "per_request"

    def __init__(self, key: str | None = None, session: requests.Session | None = None, timeout: int = 60):
        self.key = key if key is not None else serpapi_key()
        self.http = session or requests
        self.timeout = timeout

    def params(self, req: TrendRequest) -> dict:
        p = {"engine": "google_trends", "q": ",".join(req.queries), "data_type": "TIMESERIES",
             "date": f"{req.start:%Y-%m-%d} {req.end:%Y-%m-%d}", "tz": str(TZ_KST), "hl": "ko"}
        if req.geo:
            p["geo"] = req.geo
        return p

    def fetch(self, req: TrendRequest) -> pd.DataFrame:
        if not self.key:
            raise RuntimeError("SerpApi 키가 없습니다 (SERPAPI_KEY 환경변수 또는 secrets.toml).")
        r = self.http.get(SERPAPI_URL, params={**self.params(req), "api_key": self.key}, timeout=self.timeout)
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code != 200 or data.get("error"):
            msg = str(data.get("error") or r.text[:300]).replace(self.key, "****")
            raise RuntimeError(f"SerpApi 오류 {r.status_code}: {msg}")
        return serpapi_to_frame(data, req.names)


# ───────────────────────── 가짜 데이터 ─────────────────────────
def google_step(start: date, end: date) -> str:
    """구글이 주는 날짜 간격 — 269일 이하 일별 · 5년 이하 주별(일요일 시작) · 그 위 월별."""
    days = (end - start).days + 1
    return "D" if days <= 269 else ("W" if days <= 1826 else "M")


class FakeFetcher:
    name, scale = "fake", "per_request"

    def fetch(self, req: TrendRequest) -> pd.DataFrame:
        step = google_step(req.start, req.end)
        if step == "D":
            dates = pd.date_range(req.start, req.end, freq="D")
        elif step == "W":
            first = req.start - timedelta(days=(req.start.weekday() + 1) % 7)
            dates = pd.date_range(first, req.end, freq="7D")
        else:
            dates = pd.date_range(date(req.start.year, req.start.month, 1), req.end, freq="MS")
        raw = {}
        for q, nm in zip(req.queries, req.names):
            seed = zlib.crc32(f"{q}|{req.geo}".encode())
            base, amp, ph = 20 + seed % 50, 5 + seed % 17, (seed % 360) * math.pi / 180
            raw[nm] = [max(0.0, base + amp * math.sin(t.dayofyear / 365 * 2 * math.pi + ph)
                           + 6 * math.sin(t.dayofyear / 7 * 2 * math.pi + ph) + (seed >> (t.day % 13)) % 7)
                       for t in dates]
        top = max([max(v) for v in raw.values() if v] + [1.0])          # 같은 요청 안 최대 = 100
        rows = [{"date": t, "keyword": nm, "value": float(round(v / top * 100))}
                for nm, vs in raw.items() for t, v in zip(dates, vs)]
        return pd.DataFrame(rows, columns=STD_COLS) if rows else empty()


# ───────────────────────── 공식 API (알파) ─────────────────────────
class OfficialFetcher:
    """공식 Google Trends API — 승인 후 문서를 보고 fetch 만 채운다 (반환 = 표준 포맷)."""
    name, scale = "official", "consistent"

    def fetch(self, req: TrendRequest) -> pd.DataFrame:
        raise NotImplementedError("공식 Google Trends API 는 아직 연결 전입니다 (알파 승인 후 OfficialFetcher.fetch).")


FETCHERS = {"serpapi": SerpApiFetcher, "fake": FakeFetcher, "official": OfficialFetcher}


def get_fetcher(name: str | None = None) -> TrendFetcher:
    n = (name or provider_name()).lower()
    if n not in FETCHERS:
        raise ValueError(f"모르는 수집기: {n} (serpapi · fake · official)")
    return FETCHERS[n]()


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def fetch(provider: str, queries: tuple[str, ...], names: tuple[str, ...], start: date, end: date,
          geo: str = GEO_DEFAULT) -> pd.DataFrame:
    """화면에서 바로 조회 (6시간 캐시 — 같은 조건이면 다시 돈 내고 부르지 않는다)."""
    if not queries:
        return empty()
    return get_fetcher(provider).fetch(TrendRequest(tuple(queries), tuple(names), start, end, geo))
