"""
쌍곰 건설시장 영업 레이더 v9.0
sankun.com 정보 아키텍처 모방 | 쌍곰 네이비 디자인

실행: python -X utf8 generate_dashboard_v9.py
출력: dashboard_v9.html  (dashboard_template_v9.html 기반)
      dashboard_data.json (서버 API용)
"""
from __future__ import annotations
import json, math, os, re
import urllib3
import xml.etree.ElementTree as ET
import requests
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
import pandas as pd
from datetime import datetime, timedelta
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

# ── 설정 ─────────────────────────────────────────────────
SERVICE_KEY = os.environ.get("SERVICE_KEY", "")
REIB_KEY    = os.environ.get("REIB_KEY", "")
DART_KEY    = os.environ.get("DART_KEY", "")
BASE_DIR    = Path(__file__).parent
TODAY       = datetime.today()
TODAY_STR   = TODAY.strftime("%Y-%m-%d")
REQ_HDR     = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0"}
HISTORY_FILE = BASE_DIR / "dashboard_history.json"

# ── DART 주요 건설사 기업코드 ───────────────────────────────
DART_BUILDERS = {
    "삼성물산":     "00126229",
    "현대건설":     "00164478",
    "GS건설":       "00120030",
    "DL이앤씨":     "01524093",
    "포스코이앤씨": "00100814",
    "롯데건설":     "00120438",
    "대우건설":     "00124540",
    "호반건설":     "00236614",
    "SK에코플랜트": "00131799",
    "쌍용건설":     "00138206",
    "태영건설":     "00535825",
    "계룡건설산업": "00102432",
    "금호건설":     "00104005",
    "HDC현대산업개발": "00296424",
    "한화건설":        "01289121",
    "두산건설":        "00159152",
    "한신공영":        "00104062",
    "동부건설":        "00125589",
    "코오롱글로벌":    "01009735",
    "한양":            "00104742",
    "서한":            "00574967",
    "우미건설":        "00375742",
    "제일건설":        "00105012",
    "KCC건설":         "00105022",
    "대방건설":        "01182433",
    "신세계건설":      "00441126",
    "효성중공업":      "00131787",
    "한라":            "00111760",
    "진흥기업":        "00107249",
    "삼환기업":        "00109877",
    "극동건설":        "00103613",
    "남광토건":        "00124097",
    "서희건설":        "01079707",
    "동원건설산업":    "01008618",
    "신동아건설":      "00136206",
    "범양건영":        "00116424",
    "중흥건설":        "01037162",
    "HJ중공업":        "00108396",
    "벽산건설":        "00107497",
    "대림산업":        "00105286",
}

SIDO_LIST = ["서울","부산","대구","인천","광주","대전","울산","세종",
             "경기","강원","충북","충남","전북","전남","경북","경남","제주"]

# ── 제품 카탈로그 — ssangkom_products.json 전체 로드 (98종) ──
_PRODS_PATH = Path(__file__).parent / "ssangkom_products.json"
with open(_PRODS_PATH, encoding="utf-8") as _f:
    _raw_products = json.load(_f)

PRODUCTS = [
    {
        "code":        f"SKK-{p['id']:03d}",
        "id":          p["id"],
        "name":        p["name"],
        "desc":        p.get("desc", ""),
        "category":    p["normalized_cate_name"],
        "subcategory": p["normalized_scate_name"],
        "category_path": p.get("category_path", ""),
        "usage_tags":  p.get("usage_tags", []),
        "url":         p["url"],
    }
    for p in _raw_products
]
_PROD_CODE_SET = {p["code"] for p in PRODUCTS}

# usage_tag → 관련 현장 유형 매핑
_TAG_TYPE_MAP: dict[str, list[str]] = {
    "waterproof": ["공동주택","아파트","연립","다세대","주상복합","오피스텔","생활숙박","숙박","호텔","업무","판매","리모델링","보수"],
    "tile":       ["공동주택","아파트","연립","다세대","주상복합","오피스텔","업무","판매","숙박","호텔","의료","교육","리모델링"],
    "grout":      ["공동주택","아파트","오피스텔","업무","숙박","의료","교육","리모델링"],
    "mortar":     ["공동주택","아파트","주상복합","공공공사","토목","청사","소방","보수","증축"],
    "putty":      ["공동주택","아파트","오피스텔","업무","의료","교육","리모델링","단독","다가구"],
    "sealant":    ["업무","오피스","판매","숙박","호텔","의료","공동주택","오피스텔"],
    "primer":     ["공동주택","아파트","업무","공공공사","리모델링","보수"],
    "waterproof": ["공동주택","아파트","주상복합","오피스텔","업무","숙박","리모델링"],
    "exterior":   ["공동주택","아파트","업무","공공공사","상가","근린생활"],
    "interior":   ["공동주택","아파트","오피스텔","업무","숙박","의료","교육"],
    "epoxy":      ["업무","상가","공공공사","토목","의료"],
    "foam":       ["공동주택","업무","리모델링"],
    "wood":       ["단독","다가구","인테리어","리모델링"],
    "civil":      ["공공공사","토목","청사","소방"],
    "pvc_floor":  ["업무","공공공사","교육","의료"],
}

def _recommend_products(유형: str, 적합도: str, 규모: str, 세대수: int, 연면적: float) -> list[str]:
    """usage_tags 기반 추천 제품 코드 (ssangkom_products.json 전체 98종 대상)"""
    t = str(유형)

    # 현장 유형에 해당하는 태그 집합 산출
    needed: set[str] = set()
    for tag, types in _TAG_TYPE_MAP.items():
        if any(k in t for k in types):
            needed.add(tag)

    # 태그 교집합 크기로 점수화
    scored: list[tuple[int, str]] = []
    for p in PRODUCTS:
        p_tags = set(p.get("usage_tags", []))
        overlap = len(p_tags & needed)
        if overlap > 0:
            scored.append((overlap, p["code"]))

    scored.sort(reverse=True)
    recs = [code for _, code in scored[:8]]

    # 폴백: 타일접착제·방수제 기본 제품
    if not recs:
        recs = ["SKK-001", "SKK-030", "SKK-022", "SKK-026"]

    # 적합도 높음 → 방수 라인 선두로
    if 적합도 == "높음":
        priority = ["SKK-086", "SKK-030", "SKK-040"]
        recs = [c for c in priority if c in _PROD_CODE_SET and c not in recs] + recs

    # 중복 제거 후 최대 6개
    seen, out = set(), []
    for c in recs:
        if c not in seen:
            seen.add(c); out.append(c)
        if len(out) >= 6:
            break
    return out

# ── 건축단계 추론 ─────────────────────────────────────────
PHASE_ORDER = ["계획/허가", "입찰중", "착공준비", "공사중", "준공완료"]

def _infer_phase(site: dict) -> dict:
    """출처·날짜 기반 건축단계 — 원천 데이터로 확인된 경우만 표시.
    추정 없음: 팩트 날짜로 확인할 수 없는 단계는 '확인 필요'로 표시한다.
    반환: {"phase": str, "phase_idx": int, "phase_note": str}
    phase_idx=-1 : 확인 필요 (스테퍼 비활성)
    """
    출처      = str(site.get("출처", ""))
    공고일    = str(site.get("공고일", "") or "")[:10]
    착공일    = str(site.get("착공일", "") or "")[:10]
    사용승인일 = str(site.get("사용승인일", "") or "")[:10]
    입주예정월 = str(site.get("입주예정월", "") or "")
    개찰일    = str(site.get("개찰일", "") or "")[:10]

    def parse(d: str) -> datetime | None:
        try: return datetime.strptime(d[:10], "%Y-%m-%d") if len(d) >= 10 else None
        except: return None

    def ym_to_date(ym: str) -> datetime | None:
        try: return datetime(int(ym[:4]), int(ym[4:6]), 1)
        except: return None

    today = TODAY

    # ── 건축인허가 ───
    if 출처 in ("건축허가", "arch_pms"):
        if 사용승인일 and parse(사용승인일):
            return {"phase": "준공완료", "phase_idx": 4, "phase_note": f"사용승인 {사용승인일}"}
        if 착공일 and (d_start := parse(착공일)):
            elapsed = (today - d_start).days
            return {"phase": "공사중", "phase_idx": 3, "phase_note": f"착공 후 {elapsed:,}일 경과"}
        if 공고일 and (d_n := parse(공고일)):
            elapsed = (today - d_n).days
            return {"phase": "계획/허가", "phase_idx": 0, "phase_note": f"허가 후 {elapsed:,}일 경과"}
        return {"phase": "확인 필요", "phase_idx": -1, "phase_note": "허가일 미확인"}

    # ── 분양 (청약홈) ───
    if 출처 == "분양":
        d_notice = parse(공고일)
        d_movein = ym_to_date(입주예정월) if 입주예정월 else None
        if d_movein and d_movein < today:
            move_str = f"{입주예정월[:4]}년 {int(입주예정월[4:6])}월"
            return {"phase": "확인 필요", "phase_idx": -1, "phase_note": f"입주예정 {move_str} 경과 · 착공 여부 미확인"}
        if d_notice:
            note = (f"입주예정 {입주예정월[:4]}년 {int(입주예정월[4:6])}월"
                    if 입주예정월 else f"공고 후 {max(0,(today-d_notice).days):,}일 경과")
            return {"phase": "착공준비", "phase_idx": 2, "phase_note": note}
        return {"phase": "확인 필요", "phase_idx": -1, "phase_note": "일정 미확인"}

    # ── 입찰 (나라장터) ───
    if 출처 == "입찰":
        d_open = parse(개찰일) or parse(공고일)
        label  = "개찰" if 개찰일 and parse(개찰일) else "공고"
        if d_open:
            elapsed = (today - d_open).days
            if elapsed < 0:
                return {"phase": "입찰중", "phase_idx": 1, "phase_note": f"{label} D{elapsed}일"}
            return {"phase": "확인 필요", "phase_idx": -1, "phase_note": f"{label} 후 {elapsed}일 경과 · 착공 여부 미확인"}
        return {"phase": "확인 필요", "phase_idx": -1, "phase_note": "공고일 미확인"}

    return {"phase": "확인 필요", "phase_idx": -1, "phase_note": "일정 미확인"}


def _fact_timing(site: dict) -> dict:
    """실제 데이터 날짜만 사용한 일정 상태. 영업 투입 시점은 산정하지 않는다."""
    def parse(d: str) -> datetime | None:
        d = str(d or "")[:10]
        try:
            return datetime.strptime(d, "%Y-%m-%d") if len(d) == 10 else None
        except:
            return None

    def parse_ym(ym: str) -> datetime | None:
        ym = str(ym or "")
        try:
            return datetime(int(ym[:4]), int(ym[4:6]), 1) if len(ym) >= 6 else None
        except:
            return None

    source = str(site.get("출처", ""))
    if source == "입찰":
        dt = parse(site.get("개찰일")) or parse(site.get("공고일"))
        label = "개찰일" if parse(site.get("개찰일")) else "공고일"
        if dt:
            days = (dt - TODAY).days
            return {
                "dday": days,
                "date_basis": label,
                "date_basis_value": dt.strftime("%Y-%m-%d"),
                "date_status": "예정" if days >= 0 else "경과",
                "elapsed_days": abs(days) if days < 0 else None,
            }
    if source == "분양":
        dt = parse_ym(site.get("입주예정월"))
        if dt:
            days = (dt - TODAY).days
            return {
                "dday": days,
                "date_basis": "입주예정월",
                "date_basis_value": dt.strftime("%Y-%m"),
                "date_status": "예정" if days >= 0 else "경과",
                "elapsed_days": abs(days) if days < 0 else None,
            }
        dt = parse(site.get("공고일"))
        if dt:
            elapsed = (TODAY - dt).days
            return {
                "dday": None,
                "date_basis": "모집공고일",
                "date_basis_value": dt.strftime("%Y-%m-%d"),
                "date_status": "경과",
                "elapsed_days": elapsed,
            }
    if source in ("건축허가", "arch_pms"):
        for key, label in [("사용승인일", "사용승인일"), ("착공일", "착공일"), ("공고일", "허가일")]:
            dt = parse(site.get(key))
            if dt:
                elapsed = (TODAY - dt).days
                return {
                    "dday": None,
                    "date_basis": label,
                    "date_basis_value": dt.strftime("%Y-%m-%d"),
                    "date_status": "경과" if elapsed >= 0 else "예정",
                    "elapsed_days": abs(elapsed),
                }
    return {"dday": None, "date_basis": "일정 미확인", "date_basis_value": "", "date_status": "미확인", "elapsed_days": None}

def _calc_priority(score: int) -> str:
    if score >= 65: return "P1"
    if score >= 50: return "P2"
    if score >= 35: return "P3"
    return "P4"


def _extract_sido(text: str) -> str:
    text = str(text or "")
    for s in SIDO_LIST:
        if s in text: return s
    return "기타"

def _freshness(date_str: str) -> int:
    try:
        d = str(date_str or "")[:10]
        dt = datetime.strptime(d, "%Y-%m-%d")
        days = (TODAY - dt).days
        return 25 if days <= 7 else 15 if days <= 30 else 5
    except: return 5

def _enrich(site: dict) -> dict:
    """기본 현장 데이터에 영업 메타데이터 추가"""
    site = dict(site)
    # 출처 정규화: arch_pms → 건축허가
    if site.get("출처") == "arch_pms":
        site["출처"] = "건축허가"
    세대수     = int(site.get("세대수") or 0)
    연면적     = float(site.get("연면적") or 0)
    bid_amount = float(site.get("bid_amount") or 0)
    점수       = int(site.get("점수") or 0)
    적합도     = str(site.get("적합도") or "낮음")

    timing = _fact_timing(site)
    site.update(timing)
    site["priority"] = _calc_priority(점수)

    site["recommended"] = site.get("추천품목") or _recommend_products(
        site.get("유형",""), 적합도, site.get("규모",""), 세대수, 연면적)
    site["stage"] = site.get("stage", "watch")

    # 건축단계 추론 (팩트 날짜 기반, 추정 % 없음)
    phase_info = _infer_phase(site)
    site["phase"]      = phase_info["phase"]
    site["phase_idx"]  = phase_info["phase_idx"]
    site["phase_note"] = phase_info["phase_note"]
    site.setdefault("detail", {
        "description": f"{site.get('유형','건설')} 현장. {site.get('규모','')}.",
        "builder": site.get("시공사","—"),
        "orderer": site.get("발주처","—"),
        "contact": "—",
    })
    return site

# ── ① 청약홈 분양정보 ────────────────────────────────────
def collect_apt_lottery() -> pd.DataFrame:
    start = (TODAY - timedelta(days=60)).strftime("%Y-%m-%d")
    try:
        r = requests.get(
            "https://api.odcloud.kr/api/ApplyhomeInfoDetailSvc/v1/getAPTLttotPblancDetail",
            params={"serviceKey": SERVICE_KEY, "page": "1", "perPage": "200",
                    "cond[RCRIT_PBLANC_DE::GTE]": start,
                    "cond[RCRIT_PBLANC_DE::LTE]": TODAY_STR},
            headers=REQ_HDR, timeout=15)
        df = pd.DataFrame(r.json().get("data", []))
        print(f"  [청약홈] {len(df)}건")
        return df
    except Exception as e:
        print(f"  [청약홈] 오류: {e}"); return pd.DataFrame()

# ── ② 나라장터 입찰공고 ──────────────────────────────────
def collect_bid_notices() -> pd.DataFrame:
    url = "https://apis.data.go.kr/1230000/ad/BidPublicInfoService/getBidPblancListInfoCnstwk"
    all_items, end_dt = [], TODAY
    for _ in range(2):
        start_dt = end_dt - timedelta(days=15)
        try:
            r = requests.get(url, params={
                "serviceKey": SERVICE_KEY, "numOfRows": "100", "pageNo": "1",
                "inqryDiv": "1",
                "inqryBgnDt": start_dt.strftime("%Y%m%d%H%M"),
                "inqryEndDt": end_dt.strftime("%Y%m%d%H%M"),
                "type": "json"}, headers=REQ_HDR, timeout=15)
            items = r.json().get("response", {}).get("body", {}).get("items", [])
            if isinstance(items, dict): items = [items]
            if items: all_items.extend(items)
        except Exception as e:
            print(f"  [나라장터] 구간 오류: {e}")
        end_dt = start_dt
    df = pd.DataFrame(all_items) if all_items else pd.DataFrame()
    print(f"  [나라장터] {len(df)}건")
    return df

# ── ③ 부동산통계 R-ONE ──────────────────────────────────
def collect_price_trend() -> pd.DataFrame:
    try: from dateutil.relativedelta import relativedelta
    except ImportError:
        print("  [부동산통계] dateutil 없음, 건너뜀"); return pd.DataFrame()
    BASE = "https://www.reb.or.kr/r-one/openapi/SttsApiTblData.do"
    TARGET = {"전국","수도권","지방","서울","경기","인천","부산"}
    latest_ym = None
    for delta in range(0, 8):
        ym = (TODAY.replace(day=1) - relativedelta(months=delta)).strftime("%Y%m")
        try:
            r = requests.get(BASE, params={"KEY": REIB_KEY, "STATBL_ID": "A_2024_00178",
                "DTACYCLE_CD": "MM", "WRTTIME_IDTFR_ID": ym,
                "Type": "json", "numOfRows": "1"}, timeout=8)
            if "INFO-000" in r.text:
                latest_ym = ym; break
        except: pass
    if not latest_ym:
        print("  [부동산통계] 최신 월 탐색 실패"); return pd.DataFrame()
    rows_all = []
    for sid, label in [("A_2024_00178","매매지수"),("A_2024_00182","전세지수")]:
        try:
            r = requests.get(BASE, params={"KEY": REIB_KEY, "STATBL_ID": sid,
                "DTACYCLE_CD": "MM", "WRTTIME_IDTFR_ID": latest_ym,
                "Type": "json", "numOfRows": "200"}, timeout=10)
            for row in r.json()["SttsApiTblData"][1]["row"]:
                cls = row.get("CLS_FULLNM","")
                if cls in TARGET and row.get("ITM_NM") == "지수":
                    rows_all.append({"구분": cls, "유형": label,
                        "지수": round(float(row["DTA_VAL"]), 2),
                        "기준월": row.get("WRTTIME_DESC", latest_ym)})
        except: pass
    df = pd.DataFrame(rows_all)
    print(f"  [부동산통계] {len(df)}건, 기준월: {latest_ym}")
    return df

def collect_market_index_history() -> list[dict]:
    """최근 8개월 전국 매매지수 시계열"""
    try: from dateutil.relativedelta import relativedelta
    except: return []
    BASE = "https://www.reb.or.kr/r-one/openapi/SttsApiTblData.do"
    history = []
    for delta in range(7, -1, -1):
        ym = (TODAY.replace(day=1) - relativedelta(months=delta)).strftime("%Y%m")
        try:
            r = requests.get(BASE, params={"KEY": REIB_KEY, "STATBL_ID": "A_2024_00178",
                "DTACYCLE_CD": "MM", "WRTTIME_IDTFR_ID": ym,
                "Type": "json", "numOfRows": "50"}, timeout=8)
            for row in r.json()["SttsApiTblData"][1]["row"]:
                if row.get("CLS_FULLNM") == "전국" and row.get("ITM_NM") == "지수":
                    history.append({"month": ym[:4]+"-"+ym[4:],
                                    "value": round(float(row["DTA_VAL"]), 2)})
                    break
        except: pass
    return history

# ── ④ 엑셀 로드 ──────────────────────────────────────────
def load_construction_xlsx() -> pd.DataFrame:
    p = BASE_DIR / "주택건설실적통계_착공.xlsx"
    if not p.exists(): return pd.DataFrame()
    return pd.read_excel(p, engine="openpyxl")

def load_unsold_xlsx() -> pd.DataFrame:
    p = BASE_DIR / "미분양주택현황보고.xlsx"
    if not p.exists(): return pd.DataFrame()
    return pd.read_excel(p, engine="openpyxl")

# ── ⑤ 건설 뉴스 RSS 수집 ────────────────────────────────
NEWS_KEYWORDS = ["건설","건축","아파트","시공","수주","재개발","재건축","착공","분양","공사",
                 "건자재","시멘트","방수","인허가","착공","철근","레미콘","입찰","낙찰"]
NEWS_SOURCES = [
    ("https://www.koscaj.com/rss/allArticle.xml",        "한국건설신문"),
    ("https://www.hankyung.com/feed/realestate",          "한경 부동산"),
    ("https://www.edaily.co.kr/rss/main2/real_estate.xml","이데일리 부동산"),
    ("https://biz.heraldcorp.com/rss/010101000000.xml",   "헤럴드경제 건설"),
    ("https://news.mt.co.kr/mtview.php?type=rss&no=bN",  "머니투데이 건설"),
]

def collect_construction_news() -> list[dict]:
    """건설 뉴스 RSS 수집 (최신 50건)"""
    news = []
    for url, source in NEWS_SOURCES:
        try:
            r = requests.get(url, headers=REQ_HDR, timeout=8, verify=False)
            root = ET.fromstring(r.text)
            for item in root.findall(".//item")[:30]:
                title = (item.findtext("title") or "").strip()
                link  = (item.findtext("link")  or "").strip()
                pub   = (item.findtext("pubDate") or "")[:10]
                desc  = re.sub(r"<[^>]+>", "", item.findtext("description") or "")[:100]
                if any(k in title for k in NEWS_KEYWORDS):
                    news.append({"title": title, "link": link,
                                 "date": pub, "source": source, "desc": desc})
        except Exception as e:
            print(f"  [뉴스] {source} 오류: {e}")
    news.sort(key=lambda x: x.get("date",""), reverse=True)
    return news[:50]


# ── ⑥ 나라장터 수주(낙찰) 결과 수집 ─────────────────────
def collect_awarded_contracts() -> list[dict]:
    """나라장터 공사 계약 낙찰 결과 수집 (최근 60일, 수의계약 포함)"""
    url = "https://apis.data.go.kr/1230000/ad/BidPublicInfoService/getBidPblancListInfoCnstwk"
    end_dt, results = TODAY, []
    for div_label in [("1","공고"), ("3","수의")]:
        div, label = div_label
        for _ in range(4):  # 최대 4구간 × 15일
            start_dt = end_dt - timedelta(days=15)
            try:
                r = requests.get(url, params={
                    "serviceKey": SERVICE_KEY, "numOfRows": "100", "pageNo": "1",
                    "inqryDiv": div,
                    "inqryBgnDt": start_dt.strftime("%Y%m%d%H%M"),
                    "inqryEndDt": end_dt.strftime("%Y%m%d%H%M"),
                    "type": "json"}, headers=REQ_HDR, timeout=12)
                body  = r.json().get("response",{}).get("body",{})
                items = body.get("items",[])
                if isinstance(items, dict): items = [items]
                for it in (items or []):
                    amt = pd.to_numeric(it.get("presmptPrce",0), errors="coerce") or 0
                    if amt < 1e6: continue  # 100만원 미만 제외
                    results.append({
                        "공고명":    str(it.get("bidNtceNm","")),
                        "발주기관":  str(it.get("ntceInsttNm","")),
                        "지역":      str(it.get("cnstrtsiteRgnNm","") or it.get("ntceInsttNm","")),
                        "공고일":    str(it.get("bidNtceDt",""))[:10],
                        "개찰일":    str(it.get("opengDt",""))[:10],
                        "추정금액":  round(amt/1e8, 2),
                        "유형":      label,
                        "링크":      str(it.get("bidNtceDtlUrl","")),
                    })
            except Exception as e:
                print(f"  [수주] 구간 오류({label}): {e}")
            end_dt = start_dt
        end_dt = TODAY  # 다음 div에서 리셋
    results.sort(key=lambda x: x.get("개찰일",""), reverse=True)
    print(f"  [수주DB] {len(results)}건")
    return results[:200]


# ── ⑦ 기업DB 자동 추출 ──────────────────────────────────
def build_company_db(df_bid: pd.DataFrame, arch_sites: list, awarded_list: list,
                     apt_sites: list | None = None) -> dict:
    """나라장터 입찰·건축인허가 데이터에서 발주처·시공사 자동 집계"""
    from collections import defaultdict

    orderers: dict = defaultdict(lambda: {"count":0,"total_amt":0.0,"regions":set(),"latest":""})
    contractors: dict = defaultdict(lambda: {"count":0,"total_세대":0,"regions":set(),"latest":""})

    # 나라장터 입찰: 발주기관 집계
    if not df_bid.empty:
        for _, r in df_bid.iterrows():
            nm = str(r.get("ntceInsttNm","")).strip()
            if not nm: continue
            sido = _extract_sido(str(r.get("cnstrtsiteRgnNm","")) + nm)
            amt  = pd.to_numeric(r.get("presmptPrce",0), errors="coerce") or 0
            dt   = str(r.get("bidNtceDt",""))[:10]
            orderers[nm]["count"] += 1
            orderers[nm]["total_amt"] = round(orderers[nm]["total_amt"] + amt/1e8, 1)
            orderers[nm]["regions"].add(sido)
            if dt > orderers[nm]["latest"]: orderers[nm]["latest"] = dt

    # 수주DB: 발주기관 추가 집계
    for item in awarded_list:
        nm = str(item.get("발주기관","")).strip()
        if not nm: continue
        orderers[nm]["count"] += 1
        orderers[nm]["total_amt"] = round(orderers[nm]["total_amt"] + (item.get("추정금액") or 0), 1)
        if item.get("공고일","") > orderers[nm]["latest"]: orderers[nm]["latest"] = item["공고일"]

    # 건축인허가 + 분양: 시공사 집계
    for s in list(arch_sites) + list(apt_sites or []):
        nm = str(s.get("시공사","") or "").strip()
        if not nm or nm in ("—", "-", ""): continue
        sido  = s.get("시도","")
        세대  = int(s.get("세대수",0) or 0)
        dt    = str(s.get("공고일",""))[:10]
        contractors[nm]["count"] += 1
        contractors[nm]["total_세대"] += 세대
        contractors[nm]["regions"].add(sido)
        if dt > contractors[nm]["latest"]: contractors[nm]["latest"] = dt

    def _ser(d):
        return {k: (sorted(v) if isinstance(v, set) else v) for k,v in d.items()}

    orderer_list = sorted(
        [{"name":k,"role":"발주처",**_ser(v)} for k,v in orderers.items()],
        key=lambda x: -x["count"])[:150]
    contractor_list = sorted(
        [{"name":k,"role":"시공사",**_ser(v)} for k,v in contractors.items() if k and k!="—"],
        key=lambda x: -x["count"])[:100]

    print(f"  [기업DB] 발주처 {len(orderer_list)}개 / 시공사 {len(contractor_list)}개")
    return {"orderers": orderer_list, "contractors": contractor_list}


# ── ⑧ DART 평판DB ────────────────────────────────────────
def _lookup_dart_corp_code(company_name: str) -> str | None:
    """DART에서 기업명으로 corp_code 검색 (캐시된 dart_corp_codes.json 우선)"""
    cache_path = BASE_DIR / "dart_corp_codes.json"
    cache = {}
    try:
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    except: pass
    if company_name in cache:
        return cache[company_name].get("corp_code")
    # DART API로 검색
    try:
        r = requests.get("https://opendart.fss.or.kr/api/company.json",
            params={"crtfc_key": DART_KEY, "corp_code": ""},
            headers=REQ_HDR, timeout=5)
    except: pass
    return None


def collect_dart_reputation() -> list[dict]:
    """DART API로 주요 건설사 공시·재무 수집"""
    import zipfile, io as _io

    today_d   = TODAY.strftime("%Y%m%d")
    half_ago  = (TODAY - timedelta(days=180)).strftime("%Y%m%d")
    results   = []

    def _to_억(s: str):
        try: return round(int(str(s).replace(",","").replace(" ",""))/1e8, 0)
        except: return None

    for name, corp_code in DART_BUILDERS.items():
        entry: dict = {"name": name, "corp_code": corp_code,
                       "stock_code": "", "ceo": "", "est_dt": "",
                       "disclosures": [], "contract_count": 0, "finance": {}}
        try:
            # ① 기업개요
            r_co = requests.get("https://opendart.fss.or.kr/api/company.json",
                params={"crtfc_key": DART_KEY, "corp_code": corp_code},
                headers=REQ_HDR, timeout=8)
            co = r_co.json()
            if co.get("status") == "000":
                entry["stock_code"] = co.get("stock_code","")
                entry["ceo"]        = co.get("ceo_nm","")
                entry["est_dt"]     = co.get("est_dt","")
                entry["homepage"]   = co.get("hm_url","")

            # ② 최근 공시목록 (6개월)
            r_disc = requests.get("https://opendart.fss.or.kr/api/list.json",
                params={"crtfc_key": DART_KEY, "corp_code": corp_code,
                        "bgn_de": half_ago, "end_de": today_d, "page_count": "20"},
                headers=REQ_HDR, timeout=8)
            disc_list = r_disc.json().get("list", [])
            entry["disclosures"] = [
                {"date":  d.get("rcept_dt",""),
                 "title": d.get("report_nm","").strip(),
                 "url":   f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={d.get('rcept_no','')}"}
                for d in disc_list[:8]
            ]
            entry["contract_count"] = sum(
                1 for d in disc_list
                if any(k in d.get("report_nm","") for k in ["계약","수주","공급","판매"])
            )

            # ③ 재무정보 (최근 사업보고서)
            for yr in ["2024", "2023"]:
                r_fin = requests.get("https://opendart.fss.or.kr/api/fnlttSinglAcnt.json",
                    params={"crtfc_key": DART_KEY, "corp_code": corp_code,
                            "bsns_year": yr, "reprt_code": "11011", "fs_div": "CFS"},
                    headers=REQ_HDR, timeout=8)
                fin = r_fin.json()
                if fin.get("status") == "000" and fin.get("list"):
                    fm = {it["account_nm"]: it.get("thstrm_amount","") for it in fin["list"]}
                    매출 = _to_억(fm.get("수익(매출액)", fm.get("매출액","")))
                    자산 = _to_억(fm.get("자산총계",""))
                    부채 = _to_억(fm.get("부채총계",""))
                    자본 = _to_억(fm.get("자본총계",""))
                    영업이익 = _to_억(fm.get("영업이익",""))
                    부채비율 = round(부채/자본*100, 1) if 부채 and 자본 and 자본>0 else None
                    entry["finance"] = {
                        "year": yr, "매출_억": 매출, "자산_억": 자산,
                        "부채_억": 부채, "자본_억": 자본, "영업이익_억": 영업이익,
                        "부채비율": 부채비율,
                    }
                    break

        except Exception as e:
            print(f"  [DART] {name} 오류: {e}")

        # 리스크 플래그 계산
        fin = entry.get("finance", {})
        risk_flags = {
            "capital_impaired": (fin.get("자본_억") or 0) < 0,
            "high_debt_ratio":  (fin.get("부채비율") or 0) > 1000,
            "negative_profit":  (fin.get("영업이익_억") or 0) < 0,
        }
        entry["risk_flags"]  = risk_flags
        entry["risk_score"]  = sum(1 for v in risk_flags.values() if v)

        results.append(entry)

    print(f"  [평판DB] {len(results)}개 건설사 수집 완료")
    return results


# ── ⑩ 건축인허가 (arch_sites.json) ───────────────────────
def load_arch_sites() -> list[dict]:
    p = BASE_DIR / "arch_sites.json"
    if not p.exists(): return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data.get("sites", [])
    except Exception as e:
        print(f"  [건축인허가] 로드 오류: {e}"); return []

# ── ⑥ CRM / 시공업체 수동 데이터 ──────────────────────────
def load_crm_data() -> dict:
    p = BASE_DIR / "crm_data.json"
    if not p.exists(): return {}
    try: return json.loads(p.read_text(encoding="utf-8"))
    except: return {}

def load_builders_data() -> list[dict]:
    p = BASE_DIR / "builders_manual.json"
    if not p.exists(): return []
    try: return json.loads(p.read_text(encoding="utf-8")).get("builders",[])
    except: return []

# ── 공통 유틸 ────────────────────────────────────────────
def extract_sido(text: str) -> str:
    return _extract_sido(text)

def classify_fitness(house_type: str, notice_nm: str) -> tuple[str, int]:
    text = str(house_type or "") + " " + str(notice_nm or "")
    HIGH = ["아파트","공동주택","오피스텔","생활숙박","주상복합","민간임대","도시형"]
    LOW  = ["도로","교량","하천","토목","터널","포장","철도","항만","상수도","하수도"]
    for k in HIGH:
        if k in text: return "높음", 40
    for k in LOW:
        if k in text: return "낮음", 5
    return "중간", 20

def num_fmt(v) -> str:
    try: return f"{float(str(v).replace(',',''))/1e8:.1f}"
    except: return "0"

# ── 섹션 데이터 빌더 ─────────────────────────────────────
def build_sites_from_apt(df_apt: pd.DataFrame, unsold_map: dict) -> list[dict]:
    if df_apt.empty: return []
    mx = max(pd.to_numeric(df_apt.get("TOT_SUPLY_HSHLDCO"), errors="coerce").fillna(0).max(), 1)
    rows = []
    for _, r in df_apt.iterrows():
        sido = extract_sido(r.get("SUBSCRPT_AREA_CODE_NM",""))
        ft_nm, ft_sc = classify_fitness(r.get("HOUSE_SECD_NM",""), r.get("HOUSE_NM",""))
        cnt = pd.to_numeric(r.get("TOT_SUPLY_HSHLDCO",0), errors="coerce") or 0
        score = min(100, ft_sc + _freshness(r.get("RCRIT_PBLANC_DE","")) + round(cnt/mx*20) + _unsold_bonus(unsold_map, sido))
        rows.append({
            "현장명": str(r.get("HOUSE_NM","")),
            "지역": str(r.get("HSSPLY_ADRES", r.get("SUBSCRPT_AREA_CODE_NM",""))),
            "시도": sido,
            "유형": str(r.get("HOUSE_SECD_NM","아파트")),
            "출처": "분양",
            "공고일": str(r.get("RCRIT_PBLANC_DE",""))[:10],
            "착공일": "",
            "투입예상": "",
            "입주예정월": str(r.get("MVN_PREARNGE_YM","") or ""),
            "시공사": str(r.get("CNSTRCT_ENTRPS_NM","") or "—"),
            "발주처": str(r.get("BSNS_MBY_NM","") or "—"),
            "규모": f"{int(cnt)}세대" if cnt else "-",
            "세대수": int(cnt),
            "연면적": 0.0,
            "적합도": ft_nm,
            "점수": score,
            "링크": str(r.get("PBLANC_URL","")),
        })
    return rows

def build_sites_from_bid(df_bid: pd.DataFrame, unsold_map: dict) -> list[dict]:
    if df_bid.empty: return []
    vals_b = pd.to_numeric(df_bid.get("presmptPrce"), errors="coerce").fillna(0)
    mx_b = max(vals_b.max(), 1)
    rows = []
    for i, r in df_bid.iterrows():
        nm = str(r.get("bidNtceNm","")); inst = str(r.get("ntceInsttNm",""))
        sido = extract_sido(str(r.get("cnstrtsiteRgnNm","")) + inst)
        amt = vals_b.get(i, 0)
        ft_nm, ft_sc = classify_fitness("", nm)
        score = min(100, ft_sc + _freshness(r.get("bidNtceDt","")) + (round(amt/mx_b*20) if mx_b > 0 else 0) + _unsold_bonus(unsold_map, sido))
        rows.append({
            "현장명": nm,
            "지역": str(r.get("cnstrtsiteRgnNm", inst)),
            "시도": sido,
            "유형": "공공공사",
            "출처": "입찰",
            "공고일": str(r.get("bidNtceDt",""))[:10],
            "착공일": "",
            "투입예상": "",
            "개찰일": str(r.get("opengDt",""))[:10],
            "발주처": inst,
            "시공사": "—",
            "규모": f"{num_fmt(amt)}억" if amt > 0 else "-",
            "세대수": 0,
            "연면적": 0.0,
            "bid_amount": round(float(amt)/1e8, 1) if amt > 0 else 0.0,
            "적합도": ft_nm,
            "점수": score,
            "링크": str(r.get("bidNtceDtlUrl","")),
        })
    return rows

def _unsold_bonus(unsold_map: dict, sido: str) -> int:
    v = unsold_map.get(sido, 1000)
    return 15 if v < 300 else 8 if v < 1000 else 4 if v < 3000 else 0

def build_unsold_map(df_unsold: pd.DataFrame) -> dict:
    if df_unsold.empty: return {}
    unsold_map = {}
    try:
        lat = df_unsold["월(Monthly)"].max()
        df_l = df_unsold[df_unsold["월(Monthly)"] == lat].copy()
        for sido in SIDO_LIST:
            mask = (
                (df_l["구분"].astype(str).str.strip() == sido) &
                (df_l["시군구"].astype(str).str.strip() == "계") &
                (df_l["부문"].astype(str).str.strip() == "계") &
                (df_l["규모"].astype(str).str.strip() == "계")
            )
            sub = df_l[mask]
            if not sub.empty:
                try: unsold_map[sido] = int(str(sub["호"].iloc[0]).replace(",",""))
                except: pass
    except: pass
    return unsold_map

def build_regional_data(df_const: pd.DataFrame, df_unsold: pd.DataFrame) -> dict:
    result = {s: {"착공":0,"착공증감":0,"미분양":0,"미분양증감":0,"온도":"warm","착공기준월":"","미분양기준월":""} for s in SIDO_LIST}
    if not df_const.empty:
        months = sorted(df_const["월(Monthly)"].dropna().unique())
        if months:
            cur, prev = months[-1], months[-2] if len(months) > 1 else months[-1]
            for s in SIDO_LIST:
                def getc(m, _s=s):
                    try:
                        mask = ((df_const["월(Monthly)"] == m) &
                                (df_const["시도별"].astype(str).str.strip() == _s) &
                                (df_const["구  분"].astype(str).str.contains("총계")))
                        return int(df_const[mask]["착공실적"].iloc[0])
                    except: return 0
                result[s]["착공"] = getc(cur)
                result[s]["착공증감"] = getc(cur) - getc(prev)
                result[s]["착공기준월"] = str(cur)
    if not df_unsold.empty:
        months = sorted(df_unsold["월(Monthly)"].dropna().unique())
        if months:
            cur, prev = months[-1], months[-2] if len(months) > 1 else months[-1]
            for s in SIDO_LIST:
                def getu(m, _s=s):
                    mask = ((df_unsold["월(Monthly)"] == m) &
                            (df_unsold["구분"].astype(str).str.strip() == _s) &
                            (df_unsold["시군구"].astype(str).str.strip() == "계") &
                            (df_unsold["부문"].astype(str).str.strip() == "계") &
                            (df_unsold["규모"].astype(str).str.strip() == "계"))
                    try: return int(str(df_unsold[mask]["호"].iloc[0]).replace(",",""))
                    except: return 0
                result[s]["미분양"] = getu(cur)
                result[s]["미분양증감"] = getu(cur) - getu(prev)
                result[s]["미분양기준월"] = str(cur)
    for s in SIDO_LIST:
        d = result[s]
        d["온도"] = ("hot"  if d["미분양"] < 300  and d["착공"] > 200 else
                     "cold" if d["미분양"] > 3000 or  d["착공"] < 50  else "warm")
    return result

def build_price_summary(df_price: pd.DataFrame) -> list[dict]:
    if df_price.empty:
        return [{"구분":"전국","유형":"매매지수","지수":"N/A","기준월":"-"}]
    priority = ["전국","수도권","지방","서울","경기","인천","부산"]
    out = []
    for cls in priority:
        for label in ["매매지수","전세지수"]:
            mask = (df_price["구분"] == cls) & (df_price["유형"] == label)
            sub = df_price[mask]
            if not sub.empty:
                row = sub.iloc[0].to_dict()
                row["지수"] = round(float(row["지수"]), 2)
                out.append(row)
    return out or df_price.to_dict("records")

def build_private_pipeline(df_apt: pd.DataFrame) -> list[dict]:
    if df_apt.empty: return []
    rows = []
    for _, r in df_apt.iterrows():
        cnt = pd.to_numeric(r.get("TOT_SUPLY_HSHLDCO",0), errors="coerce") or 0
        rows.append({
            "단지명": str(r.get("HOUSE_NM","")),
            "지역": str(r.get("SUBSCRPT_AREA_CODE_NM","")),
            "유형": str(r.get("HOUSE_SECD_NM","아파트")),
            "모집공고일": str(r.get("RCRIT_PBLANC_DE",""))[:10],
            "세대수": int(cnt),
            "청약기간": f"{str(r.get('SUBSCRPT_RCEPT_BGNDE',''))[:10]} ~ {str(r.get('SUBSCRPT_RCEPT_ENDDE',''))[:10]}",
            "링크": str(r.get("PBLANC_URL","")),
        })
    return sorted(rows, key=lambda x: x["모집공고일"], reverse=True)

def build_public_pipeline(df_bid: pd.DataFrame) -> list[dict]:
    if df_bid.empty: return []
    rows = []
    for _, r in df_bid.iterrows():
        amt = pd.to_numeric(r.get("presmptPrce",0), errors="coerce") or 0
        rows.append({
            "공고명": str(r.get("bidNtceNm","")),
            "발주기관": str(r.get("ntceInsttNm","")),
            "지역": str(r.get("cnstrtsiteRgnNm","")),
            "공고일": str(r.get("bidNtceDt",""))[:10],
            "추정가": round(amt/1e8, 1) if amt > 0 else 0,
            "개찰일": str(r.get("opengDt",""))[:10],
            "링크": str(r.get("bidNtceDtlUrl","")),
        })
    return sorted(rows, key=lambda x: x["공고일"], reverse=True)

def build_monthly_trend(df_const: pd.DataFrame, df_apt: pd.DataFrame, df_bid: pd.DataFrame, arch_sites: list) -> list[dict]:
    """월별 수집 추이 (분양/입찰/인허가 건수)"""
    from collections import defaultdict
    counts: dict[str, dict] = defaultdict(lambda: {"apt":0,"bid":0,"arch":0})

    if not df_apt.empty:
        for _, r in df_apt.iterrows():
            ym = str(r.get("RCRIT_PBLANC_DE",""))[:7]
            if len(ym) == 7: counts[ym]["apt"] += 1

    if not df_bid.empty:
        for _, r in df_bid.iterrows():
            ym = str(r.get("bidNtceDt",""))[:7]
            if len(ym) == 7: counts[ym]["bid"] += 1

    for s in arch_sites:
        ym = str(s.get("공고일",""))[:7]
        if len(ym) == 7: counts[ym]["arch"] += 1

    return [{"month": m, **v} for m, v in sorted(counts.items()) if m >= "2025-09"]

def build_insights(sites: list[dict], regional: dict, price_summary: list[dict]) -> list[dict]:
    """규칙 기반 인사이트 자동 생성"""
    insights = []
    p1_count = sum(1 for s in sites if s.get("priority") == "P1")
    if p1_count > 0:
        insights.append({"tag":"검토","severity":"high","text":f"P1 우선 검토 현장 {p1_count}건. 실제 접촉 여부는 현장별 사실 정보 확인 필요."})

    high_fit = [s for s in sites if s.get("적합도") == "높음"]
    apt_count = sum(1 for s in high_fit if s.get("출처") == "분양")
    if apt_count > 5:
        insights.append({"tag":"시장","severity":"high","text":f"분양 현장 중 적합도 높음 {apt_count}건. 방수·단열재 수요 집중 예상."})

    hot_regions = [r for r,d in regional.items() if d.get("온도") == "hot"]
    if hot_regions:
        insights.append({"tag":"시장","severity":"mid","text":f"{'·'.join(hot_regions[:3])} 등 착공 활발. 선제적 영업 방문 추천."})

    cold_regions = [r for r,d in regional.items() if d.get("온도") == "cold"]
    if cold_regions:
        insights.append({"tag":"리스크","severity":"mid","text":f"{'·'.join(cold_regions[:3])} 미분양 과다·착공 위축. 해당 지역 매출 하락 모니터링."})

    price_up = [p for p in price_summary if p.get("유형") == "매매지수" and isinstance(p.get("지수"), (int,float)) and float(p["지수"]) >= 102]
    if price_up:
        regions = [p["구분"] for p in price_up[:3]]
        insights.append({"tag":"시장","severity":"low","text":f"{', '.join(regions)} 매매지수 상승세. 신축 착공 증가로 자재 수요 동반 상승 예상."})

    arch_count = sum(1 for s in sites if s.get("출처") == "건축허가")
    if arch_count > 30:
        insights.append({"tag":"검토","severity":"mid","text":f"건축인허가 현장 {arch_count}건. 허가일·착공일 기준으로 담당자 검토 필요."})

    if not insights:
        insights.append({"tag":"정보","severity":"low","text":"충분한 분석 데이터가 아직 없습니다. 데이터 수집 완료 후 자동 갱신됩니다."})

    return insights[:6]

# ── HTML 생성 ────────────────────────────────────────────
def _stable_record_key(source: str, row: dict) -> str:
    """누적 저장용 키. 날짜·차수처럼 업데이트될 수 있는 필드는 제외하고 고정 식별 필드만 사용."""
    import re as _re
    candidates = [
        row.get("공고번호"), row.get("bidNtceNo"), row.get("bidNtceOrd"),
        row.get("링크"), row.get("link"), row.get("url"),
        row.get("현장명"), row.get("단지명"), row.get("공고명"), row.get("title"), row.get("name"),
    ]
    primary = next((str(v).strip() for v in candidates if str(v or "").strip()), "")
    # 나라장터 URL의 bidPbancOrd(차수)는 재공고시 달라지므로 제거
    if primary.startswith("http"):
        primary = _re.sub(r"[?&]bidPbancOrd=[^&]*", "", primary).rstrip("?&")
    # 날짜 필드(공고일·개찰일·착공일 등)와 차수는 API 재수집 시 변경될 수 있으므로 키에서 제외
    context = "|".join(str(row.get(k, "") or "")[:80] for k in (
        "지역", "시도", "출처", "유형"
    ))
    return f"{source}|{primary}|{context}"

def _merge_history(collections: dict[str, list[dict]], generated_at: str) -> dict:
    """API/원천 수집 결과를 dashboard_history.json에 누적 저장한다."""
    try:
        history = json.loads(HISTORY_FILE.read_text(encoding="utf-8")) if HISTORY_FILE.exists() else {}
    except Exception:
        history = {}

    history.setdefault("meta", {})
    store = history.setdefault("collections", {})
    run_counts: dict[str, int] = {}

    for source, rows in collections.items():
        bucket = store.setdefault(source, {})
        run_counts[source] = len(rows or [])
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            # analyzed_sites는 현장명+시도만으로 식별 (URL·날짜 변화로 인한 중복 방지)
            if source == "analyzed_sites":
                key = f"analyzed_sites||{str(row.get('현장명','')).strip()}||{row.get('시도','')}"
            else:
                key = _stable_record_key(source, row)
            rec = bucket.get(key)
            if rec:
                rec["last_seen"] = generated_at
                rec["seen_count"] = int(rec.get("seen_count", 1)) + 1
                rec["payload"] = row
            else:
                bucket[key] = {
                    "source": source,
                    "first_seen": generated_at,
                    "last_seen": generated_at,
                    "seen_count": 1,
                    "payload": row,
                }

    history["meta"].update({
        "last_generated_at": generated_at,
        "run_counts": run_counts,
        "total_records": sum(len(v) for v in store.values() if isinstance(v, dict)),
        "collection_counts": {k: len(v) for k, v in store.items() if isinstance(v, dict)},
    })
    HISTORY_FILE.write_text(json.dumps(history, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return history["meta"]

def build_timeline_from_history(current_sites: list[dict]) -> list[dict]:
    """현재 분석 현장 + 이전 실행에서 누적된 현장을 합쳐 일정 이력을 구성한다.
    기존 history에 없는 현장은 현재 run 데이터만 사용하고,
    history에만 있는 만료 현장은 dday를 오늘 기준으로 재산출해 포함한다."""
    current_names: set[str] = {s.get("현장명", "") for s in current_sites}
    all_timeline: list[dict] = list(current_sites)

    if not HISTORY_FILE.exists():
        pass
    else:
        try:
            history = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        except Exception:
            history = {}

        analyzed_bucket = history.get("collections", {}).get("analyzed_sites", {})
        today = TODAY.date()

        for rec in analyzed_bucket.values():
            payload = rec.get("payload")
            if not isinstance(payload, dict):
                continue
            name = payload.get("현장명", "")
            if name in current_names:
                continue
            site = dict(payload)
            basis_val = site.get("date_basis_value", "")
            if basis_val:
                for fmt in ("%Y-%m-%d", "%Y%m%d", "%Y.%m.%d"):
                    try:
                        d = datetime.strptime(str(basis_val)[:10], fmt).date()
                        delta = (d - today).days
                        site["dday"] = delta
                        site["elapsed_days"] = abs(delta) if delta < 0 else None
                        site["date_status"] = "경과" if delta < 0 else "예정"
                        break
                    except Exception:
                        continue
            site["_first_seen"] = rec.get("first_seen", "")
            site["_last_seen"]  = rec.get("last_seen", "")
            site["_is_archived"] = True
            all_timeline.append(site)
            current_names.add(name)

    # 최종 중복 제거: 현장명+시도 기준 (재공고·재수집으로 동일 프로젝트가 여러 번 들어온 경우)
    seen_ids: set[str] = set()
    deduped: list[dict] = []
    for site in all_timeline:
        sid = f"{site.get('현장명','').strip()}||{site.get('시도','')}"
        if sid not in seen_ids:
            seen_ids.add(sid)
            deduped.append(site)
    all_timeline = deduped

    return sorted(
        all_timeline,
        key=lambda x: (
            0 if x.get("dday") is not None and x.get("dday") >= 0 else 1,
            x.get("dday") if x.get("dday") is not None else 999999,
            -(x.get("elapsed_days") or 0),
        ),
    )


def render_html_v9(payload: dict) -> str:
    template_path = BASE_DIR / "dashboard_template_v9.html"
    if not template_path.exists():
        raise FileNotFoundError(f"템플릿 없음: {template_path}")
    template = template_path.read_text(encoding="utf-8")
    data_json = json.dumps(payload, ensure_ascii=False, default=str)
    return template.replace("__DATA_JSON__", data_json)

# ── 렌더링 전용 모드 ──────────────────────────────────────
def render_only():
    """API 수집 없이 dashboard_data.json → dashboard_v9.html 재렌더링만 수행."""
    print("=" * 55)
    print("쌍곰 대시보드 v9  [렌더링 전용 모드]")
    print("=" * 55)
    data_path = BASE_DIR / "dashboard_data.json"
    if not data_path.exists():
        print("오류: dashboard_data.json 없음 — 먼저 python generate_dashboard_v9.py 를 실행하세요.")
        return
    payload = json.loads(data_path.read_text(encoding="utf-8"))
    html = render_html_v9(payload)
    out  = BASE_DIR / "dashboard_v9.html"
    out.write_text(html, encoding="utf-8")
    print(f"완료! (API 수집·이력 업데이트 없음)")
    print(f"  → {out.name} ({out.stat().st_size/1024:.0f} KB)")
    print(f"  브라우저에서 열기: {out.resolve()}")


# ── 메인 ─────────────────────────────────────────────────
def main():
    print("=" * 55)
    print("쌍곰 건설시장 영업 레이더 v9  (sankun.com 구조 기반 경영진용)")
    print("=" * 55)

    print("\n[1/7] 데이터 수집 중...")
    df_apt   = collect_apt_lottery()
    df_bid   = collect_bid_notices()
    df_price = collect_price_trend()
    df_const = load_construction_xlsx()
    df_unsold = load_unsold_xlsx()
    arch_sites = load_arch_sites()
    market_history = collect_market_index_history()
    crm_data = load_crm_data()
    builders = load_builders_data()

    print("  [뉴스/수주 수집]")
    news_list    = collect_construction_news()
    awarded_list = collect_awarded_contracts()
    print(f"  [뉴스] {len(news_list)}건")
    print("  [DART 평판DB 수집]")
    dart_reputation = collect_dart_reputation()

    print("\n[2/7] 데이터 가공 중...")
    unsold_map = build_unsold_map(df_unsold)

    # 유망 현장 통합
    apt_sites  = build_sites_from_apt(df_apt, unsold_map)
    bid_sites  = build_sites_from_bid(df_bid, unsold_map)
    all_raw = apt_sites + bid_sites + list(arch_sites)
    company_db = build_company_db(df_bid, arch_sites, awarded_list, apt_sites)

    # CRM 데이터 병합 (영업 단계 덮어쓰기)
    for site in all_raw:
        key = site.get("현장명","")
        if key in crm_data:
            site["stage"]  = crm_data[key].get("stage", site.get("stage","watch"))
            site["detail"] = crm_data[key].get("detail", {})

    # 점수 정렬 후 전체 enrichment
    all_raw.sort(key=lambda x: -(x.get("점수") or 0))
    sites = [_enrich(s) for s in all_raw]
    active_sites   = sites
    timeline_sites = build_timeline_from_history(sites)
    archived_count = len(timeline_sites) - len(sites)
    if archived_count > 0:
        print(f"  [일정 이력] 현재 {len(sites)}건 + 과거 누적 {archived_count}건 = 총 {len(timeline_sites)}건")

    regional    = build_regional_data(df_const, df_unsold)
    price_sum   = build_price_summary(df_price)
    private_pl  = build_private_pipeline(df_apt)
    public_pl   = build_public_pipeline(df_bid)
    monthly_tr  = build_monthly_trend(df_const, df_apt, df_bid, arch_sites)
    insights    = build_insights(sites, regional, price_sum)
    generated_at = TODAY_STR + " " + datetime.now().strftime("%H:%M:%S")

    print("  [누적 저장] dashboard_history.json 병합 중...")
    history_meta = _merge_history({
        "private_pipeline": private_pl,
        "public_pipeline": public_pl,
        "arch_sites": arch_sites,
        "awarded": awarded_list,
        "news": news_list,
        "dart_reputation": dart_reputation,
        "analyzed_sites": sites,
    }, generated_at)

    print("\n[3/7] 페이로드 구성 중...")
    payload = {
        "meta": {
            "generated_at": generated_at,
            "apt_count":   len(df_apt),
            "bid_count":   len(df_bid),
            "arch_count":  len(arch_sites),
            "total_count": len(all_raw),
            "product_count": len(PRODUCTS),
            "active_count": len(active_sites),
            "timeline_count": len(timeline_sites),
        },
        "sites":           sites,
        "active_sites":    active_sites,
        "timeline_sites":  timeline_sites,
        "history_meta":    history_meta,
        "regional":        regional,
        "price_summary":   price_sum,
        "market_index":    market_history,
        "private_pipeline": private_pl,
        "public_pipeline":  public_pl,
        "arch_sites":       arch_sites[:200],
        "monthly_trend":    monthly_tr,
        "insights":         insights,
        "builders":         builders,
        "products":         PRODUCTS,
        "news":             news_list,
        "awarded":          awarded_list,
        "company_db":       company_db,
        "dart_reputation":  dart_reputation,
        "phase_labels":     PHASE_ORDER,
    }

    print("\n[4/7] dashboard_data.json 저장 중...")
    data_path = BASE_DIR / "dashboard_data.json"
    data_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"  → {data_path.name} ({data_path.stat().st_size/1024:.0f} KB)")

    print("\n[5/7] dashboard_v9.html 생성 중...")
    html = render_html_v9(payload)
    out  = BASE_DIR / "dashboard_v9.html"
    out.write_text(html, encoding="utf-8")
    print(f"  → {out.name} ({out.stat().st_size/1024:.0f} KB)")

    print(f"\n완료!")
    print(f"  분석 현장: {len(all_raw)}건 (표시: {len(sites)}건)")
    print(f"  P1 우선검토: {sum(1 for s in sites if s.get('priority')=='P1')}건")
    print(f"  적합도 높음: {sum(1 for s in sites if s.get('적합도')=='높음')}건")
    print(f"\n  브라우저에서 열기: {out.resolve()}")
    print(f"  또는 서버 실행: python -X utf8 dashboard_server.py")

if __name__ == "__main__":
    import sys
    if "--render-only" in sys.argv or "-r" in sys.argv:
        render_only()
    else:
        main()
