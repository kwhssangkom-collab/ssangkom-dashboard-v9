# 쌍곰 건설시장 영업 레이더 v9

건설자재 영업팀을 위한 실시간 건설시장 인텔리전스 대시보드.
청약홈(분양) · 나라장터(입찰) · 건축인허가 · 부동산통계 · DART 기업공시 · 건설뉴스를 한 화면에서 통합 조회합니다.

---

## 주요 기능

| 탭 | 설명 |
|---|---|
| 영업 레이더 홈 | P1/P2 우선 접촉 권장 현장, Top5 현장, 시장 인사이트 |
| 현장 탐색 | 민간분양 · 공공입찰 · 건축인허가 현장 통합 리스트 + 드릴다운 상세 |
| 시장/뉴스 | 부동산 매매·전세지수, 지역별 착공/미분양 현황, 건설뉴스, 수주·낙찰 DB |
| 기업 DB | 발주처·시공사 자동 집계, DART 재무정보·공시·리스크 |
| 제품 DB | 쌍곰 98종 제품 카탈로그, 현장 유형별 추천 제품 |

---

## 빠른 시작

### 1. 저장소 클론

```bash
git clone https://github.com/<your-org>/ssangkom-dashboard-v9.git
cd ssangkom-dashboard-v9
```

### 2. 패키지 설치

```bash
pip install -r requirements.txt
pip install pandas python-dateutil  # 추가 의존성
```

### 3. API 키 설정

`.env.example`을 복사해서 `.env`로 저장 후 실제 키를 입력합니다.

```bash
cp .env.example .env
# .env 파일을 편집해서 API 키 입력
```

필요한 API 키:
- **SERVICE_KEY**: [공공데이터포털](https://www.data.go.kr) — 청약홈, 나라장터, 건축인허가
- **REIB_KEY**: [한국부동산원 R-ONE](https://www.reb.or.kr/r-one) — 매매/전세지수
- **DART_KEY**: [DART 전자공시](https://opendart.fss.or.kr) — 기업재무/공시

### 4. 대시보드 실행

**방법 A — 더블클릭 (권장):**
`run_dashboard.bat` 파일을 더블클릭합니다.
서버가 자동 실행되고 브라우저에서 대시보드가 열립니다.

**방법 B — 명령줄:**
```bash
# 데이터 수집 + HTML 생성
python -X utf8 generate_dashboard_v9.py

# 서버 실행
python -X utf8 dashboard_server.py
# 브라우저에서 http://127.0.0.1:8765/ 접속
```

**방법 C — 렌더링만 재생성 (API 호출 없음):**
```bash
python -X utf8 generate_dashboard_v9.py --render-only
```

---

## 파일 구조

```
ssangkom-dashboard-v9/
├── generate_dashboard_v9.py      # 메인 데이터 수집 + HTML 생성 스크립트
├── dashboard_template_v9.html    # React 기반 대시보드 HTML 템플릿
├── dashboard_server.py           # 로컬 HTTP 서버 (포트 8765)
├── run_dashboard.bat             # Windows 원클릭 실행 배치파일
├── collect_archpms.py            # 건축인허가(세움터) 단독 수집기
├── run_collector.py              # 수집 파이프라인 실행 진입점
├── ssangkom_products.json        # 쌍곰 제품 카탈로그 (98종)
├── requirements.txt              # Python 패키지 의존성
├── .env.example                  # 환경변수 템플릿 (API 키 설정)
└── collector/                    # 데이터 수집 모듈
    ├── arch_hub_client.py        # 건축HUB API 클라이언트
    ├── cals_client.py            # 건설CALS 클라이언트
    ├── cheongyak_client.py       # 청약홈 API 클라이언트
    ├── narainfor_client.py       # 나라장터 API 클라이언트
    ├── pipeline.py               # 수집 파이프라인 통합
    ├── scheduler.py              # 자동 스케줄러
    ├── db.py                     # SQLite DB 관리
    └── config.py                 # 수집기 설정
```

**실행 시 자동 생성되는 파일 (Git 제외):**
```
dashboard_v9.html          # 생성된 대시보드 HTML (데이터 임베드)
dashboard_data.json        # 생성된 데이터 JSON (서버 API용)
arch_sites.json            # 건축인허가 수집 결과
dashboard_history.json     # 현장 누적 이력
crm_data.json              # 영업 CRM 데이터 (로컬 저장)
ssangkom.db                # SQLite 데이터베이스
```

---

## 서버 API 엔드포인트

서버 실행 후 (`python -X utf8 dashboard_server.py`) 사용 가능:

| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/` | 대시보드 HTML |
| GET | `/api/status` | 서버 상태 및 마지막 수집 시각 |
| GET | `/api/dashboard-data` | 전체 데이터 JSON |
| POST | `/api/refresh` | 데이터 재수집 + HTML 재생성 |
| POST | `/api/save-crm` | CRM 영업 단계 저장 |

---

## 점수 산정 기준

현장 점수(0~100)는 아래 항목의 합산으로 자동 계산됩니다:

| 항목 | 배점 |
|---|---|
| 쌍곰 제품 적합도 (높음/중간/낮음) | 40 / 20 / 5 |
| 데이터 신선도 (7일/30일/30일+) | 25 / 15 / 5 |
| 규모 (세대수 or 추정금액 비율) | ~20 |
| 미분양 지수 보정 | 0~15 |

**우선순위:** P1(65점+) → P2(50점+) → P3(35점+) → P4

---

## 주의사항

- `.env` 파일에는 실제 API 키가 포함되므로 **절대 Git에 커밋하지 마세요**
- `dashboard_history.json`은 실행할수록 커지므로 주기적으로 정리하세요
- API 키 없이도 실행 가능하지만, 실시간 데이터 수집이 되지 않습니다
- Python 3.10+ 권장, Windows 10/11 환경 테스트 완료
