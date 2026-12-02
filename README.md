# naver_google_trend

네이버 트렌드 · 구글 트렌드를 **한 화면에서 같이 조회**하는 웹사이트 (Streamlit).
API 키만 넣으면 바로 실행된다.

```mermaid
flowchart LR
    U(["👤 사용자"]) --> APP["📈 검색 트렌드 사이트"]
    APP --> NV["🟢 네이버 데이터랩"]
    APP --> GG["🔵 구글 트렌드"]
    APP --> OUT["📊 그래프 · 표 · CSV"]
```

## 화면

| 메뉴 | 하는 일 |
|---|---|
| 🔀 통합 비교 | 같은 검색어를 네이버 · 구글에 같이 조회해서 한 그래프로 비교 |
| 🟢 네이버 검색 트렌드 | 연도별 빠른 조회 · 검색어 비교 (최대 5개) |
| 🔵 구글 검색 트렌드 | 연도별 빠른 조회 · 검색어 비교 (최대 5개) |


### 1단계. API 키 발급

| 키 | 받는 곳 |
|---|---|
| 네이버 Client ID · Secret | [네이버 개발자센터](https://developers.naver.com) → 애플리케이션 등록 → 사용 API **데이터랩(검색어트렌드)** |
| SerpApi 키 (구글용) | [serpapi.com](https://serpapi.com) 가입 → API key |

SerpApi 키가 없으면 구글 화면은 가짜 데이터로 나온다 (화면에 경고가 뜬다).

### 2단계. 키 파일 만들기

`v1/.streamlit/secrets.toml.example` 을 복사해서 `secrets.toml` 로 이름을 바꾸고 키를 넣는다.

```toml
NAVER_CLIENT_ID = "발급받은 값"
NAVER_CLIENT_SECRET = "발급받은 값"
SERPAPI_KEY = "발급받은 값"
```

> `secrets.toml` 은 git 에 올라가지 않는다 (`.gitignore`). 키는 절대 코드에 직접 쓰지 않는다.

### 3단계. 실행

Python 3.12 기준.

```powershell
git clone https://github.com/qkrwlfjddl/naver_google_trend.git
cd naver_google_trend/v1
pip install -r requirements.txt
streamlit run app.py
```

브라우저에서 `http://localhost:8501` 이 열린다.

---

## 버전

| 버전 | 구글 트렌드를 받는 곳 | 상태 |
|---|---|---|
| **v1** | SerpApi (유료 · 무료 요금제는 월 조회 수 제한) | ✅ 지금 버전 |
| v2 | 공식 Google Trends API | ⏳ 알파 승인 후 올림 |

v2 는 화면은 그대로 두고 구글 값을 받는 부분만 바꾼다 (`lib/google_trend.py` 의 `OfficialFetcher`).

---

## 폴더

```
v1/
├─ app.py                      화면 3개
├─ lib/naver_trend.py          네이버
├─ lib/google_trend.py         구글 (SerpApi · 가짜 데이터 · 공식 API 자리)
├─ lib/combined.py             통합 비교 · 검색어 비교
├─ lib/google_page.py          구글 화면
├─ lib/report_table.py         그래프 밑 표
├─ tests/                      시험 (python -m unittest · API 를 부르지 않음)
├─ .streamlit/secrets.toml.example   키 파일 틀
└─ Dockerfile · deploy.ps1     배포
```

## 라이선스

[MIT](LICENSE). 자유롭게 쓰고 고치고 배포해도 된다. 저작권 표시만 남겨 둔다.
