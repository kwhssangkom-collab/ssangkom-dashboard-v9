# -*- coding: utf-8 -*-
"""
세움터 건축인허가 수집기 (건축HUB API)
API: 국토교통부_건축HUB_건축인허가정보 서비스
키: data.go.kr 발급 일반 인증키

수집 대상: 최근 N개월 이내 착공(realStcnsDay) 또는 허가(archPmsDay) 현장
           연면적 500㎡ 이상 / 관련 용도 한정

출력: arch_sites.json  (대시보드 unified_list 통합용)
"""

import requests, json, time, logging, os
from datetime import datetime, timedelta
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

# ───────────────────────────────────────────────
# 설정
# ───────────────────────────────────────────────
API_KEY   = os.environ.get("SERVICE_KEY", "")
BASE_URL  = "https://apis.data.go.kr/1613000/ArchPmsHubService/getApBasisOulnInfo"
OUT_FILE  = Path(__file__).parent / "arch_sites.json"

MONTHS_BACK  = 9      # 허가일 기준 최근 N개월
MIN_AREA     = 500    # 최소 연면적 ㎡ (소규모 제외)
MAX_ROWS     = 100    # 1회 요청 레코드 수 (최대 100)
SLEEP_SEC    = 0.35   # API 호출 간격 (초)

# ───────────────────────────────────────────────
# 수집 대상 건물 용도 코드 (쌍곰 제품 관련)
# ───────────────────────────────────────────────
TARGET_PURPOSE = {
    "01000": "단독주택",
    "01100": "단독주택",
    "01200": "다중주택",
    "01300": "다가구주택",
    "02000": "공동주택",
    "02001": "아파트",
    "02002": "연립주택",
    "02003": "다세대주택",
    "03000": "제1종근린생활시설",
    "04000": "제2종근린생활시설",
    "05000": "문화및집회시설",
    "06000": "판매시설",
    "07000": "운수시설",
    "08000": "의료시설",
    "09000": "교육연구시설",
    "10000": "노유자시설",
    "12000": "수련시설",
    "13000": "운동시설",
    "14000": "업무시설",
    "15000": "숙박시설",
    "16000": "위락시설",
    "18000": "창고시설",
    "20000": "공장",
    "26000": "복합건축물",
    "27000": "아파트형공장",
}

# ───────────────────────────────────────────────
# 전국 주요 건설 활성 지역 (시군구코드 + 법정동코드)
# 法定洞 코드: 시군구코드(5자리) + 법정동코드(5자리) = 전체 10자리
# ───────────────────────────────────────────────
REGIONS = [
    # 서울 ──────────────────────────────────────
    ("서울", "강남구 역삼·대치",  "11680", ["10600","10700","10800","10900"]),
    ("서울", "강남구 압구정·청담","11680", ["10100","10200","10300","10400"]),
    ("서울", "강동구",            "11740", ["10100","10200","10300","10400","10500"]),
    ("서울", "송파구",            "11710", ["10100","10200","10300","10400","10500","10600"]),
    ("서울", "서초구",            "11650", ["10100","10200","10300","10400","10500","10600"]),
    ("서울", "마포구",            "11440", ["10100","10200","10300","10400","10500","10600"]),
    ("서울", "영등포구",          "11560", ["10100","10200","10300","10400","10500"]),
    ("서울", "양천구",            "11470", ["10100","10200","10300","10400"]),
    ("서울", "강서구",            "11500", ["10100","10200","10300","10400","10500"]),
    ("서울", "구로·금천구",       "11530", ["10100","10200","10300","10400"]),
    ("서울", "동작구",            "11590", ["10100","10200","10300","10400"]),
    ("서울", "관악구",            "11620", ["10100","10200","10300","10400"]),
    ("서울", "성동구",            "11200", ["10100","10200","10300","10400"]),
    ("서울", "광진구",            "11215", ["10100","10200","10300","10400"]),
    ("서울", "중랑구",            "11260", ["10100","10200","10300","10400"]),
    ("서울", "노원구",            "11350", ["10100","10200","10300","10400","10500"]),
    ("서울", "도봉구",            "11320", ["10100","10200","10300","10400"]),
    ("서울", "성북구",            "11290", ["10100","10200","10300","10400"]),
    ("서울", "은평구",            "11380", ["10100","10200","10300","10400"]),
    # 경기 ──────────────────────────────────────
    ("경기", "화성시",            "41590", ["25000","26000","27000","28000","29000"]),
    ("경기", "수원 영통·팔달",    "41115", ["10100","10200","10300","10400"]),
    ("경기", "성남 분당구",       "41135", ["11800","12200","12300","12400","12500"]),
    ("경기", "성남 수정·중원",    "41131", ["10100","10200","10300","10400"]),
    ("경기", "용인 수지·기흥",    "41461", ["10100","10200","10300","10400"]),
    ("경기", "남양주시",          "41360", ["25000","26000","27000","28000"]),
    ("경기", "광주시",            "41610", ["25000","26000","27000","28000"]),
    ("경기", "하남시",            "41450", ["10100","10200","10300","10400"]),
    ("경기", "고양 덕양구",       "41281", ["10100","10200","10300","10400"]),
    ("경기", "고양 일산동·서",    "41285", ["10100","10200","10300","10400"]),
    ("경기", "김포시",            "41570", ["25000","26000","27000","28000"]),
    ("경기", "파주시",            "41480", ["25000","26000","27000"]),
    ("경기", "안양 동안구",       "41173", ["10100","10200","10300","10400"]),
    ("경기", "부천시",            "41190", ["10100","10200","10300","10400"]),
    ("경기", "의왕·군포",         "41430", ["10100","10200","10300"]),
    ("경기", "평택시",            "41220", ["25000","26000","27000","28000"]),
    ("경기", "시흥시",            "41390", ["25000","26000","27000","28000"]),
    ("경기", "안산 단원구",       "41273", ["10100","10200","10300","10400"]),
    ("경기", "오산·동탄",         "41370", ["10100","10200","10300","10400"]),
    # 인천 ──────────────────────────────────────
    ("인천", "연수구 송도",       "28185", ["13000","13100","13200","13300"]),
    ("인천", "서구",              "28260", ["10100","10200","10300","10400","10500"]),
    ("인천", "남동구",            "28200", ["10100","10200","10300","10400"]),
    ("인천", "부평구",            "28237", ["10100","10200","10300","10400"]),
    # 부산 ──────────────────────────────────────
    ("부산", "해운대구",          "26350", ["10100","10200","10300","10400","10500"]),
    ("부산", "수영·남구",         "26410", ["10100","10200","10300","10400"]),
    ("부산", "사하구",            "26380", ["10100","10200","10300","10400"]),
    ("부산", "강서구",            "26440", ["25000","26000","27000","28000"]),
    ("부산", "기장군",            "26710", ["25000","26000","27000","28000"]),
    # 대구 ──────────────────────────────────────
    ("대구", "수성구",            "27260", ["10100","10200","10300","10400"]),
    ("대구", "달서구",            "27290", ["10100","10200","10300","10400"]),
    ("대구", "달성군",            "27710", ["25000","26000","27000","28000"]),
    # 광주 ──────────────────────────────────────
    ("광주", "광산구",            "29200", ["10100","10200","10300","10400"]),
    ("광주", "서구",              "29140", ["10100","10200","10300","10400"]),
    # 대전 ──────────────────────────────────────
    ("대전", "유성구",            "30200", ["10100","10200","10300","10400"]),
    ("대전", "서구",              "30140", ["10100","10200","10300","10400"]),
    # 충청 ──────────────────────────────────────
    ("충남", "천안 동남·서북구",  "44131", ["10100","10200","10300","10400"]),
    ("충북", "청주 흥덕구",       "43113", ["10100","10200","10300","10400"]),
    # 경상 ──────────────────────────────────────
    ("경남", "창원 성산구",       "48125", ["10100","10200","10300","10400"]),
    ("경북", "포항 남구",         "47111", ["10100","10200","10300","10400"]),
    # 전라 ──────────────────────────────────────
    ("전북", "전주 완산구",       "52111", ["10100","10200","10300","10400"]),
    ("전남", "순천시",            "46150", ["25000","26000","27000","28000"]),
]

# ───────────────────────────────────────────────
# 지역 → 시도 매핑
# ───────────────────────────────────────────────
SIDO_MAP = {"서울":"서울","경기":"경기","인천":"인천","부산":"부산",
            "대구":"대구","광주":"광주","대전":"대전","충남":"충남",
            "충북":"충북","경남":"경남","경북":"경북","전북":"전북","전남":"전남"}

# ───────────────────────────────────────────────
# 유틸
# ───────────────────────────────────────────────
def fetch_page(sigungu_cd, bjdong_cd, page=1):
    params = {
        "serviceKey": API_KEY,
        "sigunguCd":  sigungu_cd,
        "bjdongCd":   bjdong_cd,
        "numOfRows":  str(MAX_ROWS),
        "pageNo":     str(page),
        "_type":      "json",
    }
    r = requests.get(BASE_URL, params=params, timeout=20)
    r.raise_for_status()
    body = r.json()["response"]["body"]
    total = int(body["totalCount"])
    items_raw = body.get("items", "")
    if not items_raw or items_raw == "":
        return total, []
    raw = items_raw["item"]
    return total, (raw if isinstance(raw, list) else [raw])


def is_recent(date_str, cutoff_str):
    """YYYYMMDD 형식 비교"""
    d = (date_str or "").strip()
    return len(d) == 8 and d >= cutoff_str


def is_target_purpose(code):
    prefix = (code or "").strip()
    if not prefix:
        return True  # 코드 없으면 포함
    # 2자리 prefix 매칭 (01=주거, 02=공동, 03~=근생 등)
    return any(prefix.startswith(k[:2]) for k in TARGET_PURPOSE)


def normalize(item, sido, region_name):
    """API 레코드 → 대시보드 unified_list 포맷"""
    addr = (item.get("platPlc") or "").strip()
    bldnm = (item.get("bldNm") or "").strip()
    purpose_cd   = (item.get("mainPurpsCd") or "").strip()
    purpose_name = (item.get("mainPurpsCdNm") or TARGET_PURPOSE.get(purpose_cd, "기타")).strip()
    total_area   = float(item.get("totArea") or 0)
    hhld         = int(item.get("hhldCnt") or 0)
    pms_day      = (item.get("archPmsDay") or "").strip()   # 허가일 YYYYMMDD
    stcns_day    = (item.get("realStcnsDay") or "").strip() # 착공일 YYYYMMDD
    use_apr_day  = (item.get("useAprDay") or "").strip()    # 사용승인일

    # 착공일/허가일 → ISO 날짜
    def to_iso(d):
        if len(d) == 8:
            return f"{d[:4]}-{d[4:6]}-{d[6:]}"
        return ""

    # 규모 문자열
    if hhld > 0:
        scale = f"{hhld:,}세대"
    elif total_area > 0:
        scale = f"{total_area/3.3:.0f}평 ({total_area:.0f}㎡)"
    else:
        scale = "규모미상"

    # 현장명
    site_name = bldnm or addr.split()[-1] if addr else "건축허가현장"

    # 점수 (연면적·세대수·용도 기반 단순 추정)
    score = 40
    if total_area >= 10000: score += 15
    elif total_area >= 3000: score += 10
    elif total_area >= 1000: score += 5
    if hhld >= 300: score += 12
    elif hhld >= 100: score += 8
    elif hhld >= 30: score += 4
    if purpose_cd.startswith("02"): score += 8   # 공동주택 우대
    if purpose_cd.startswith("14"): score += 5   # 업무시설
    score = min(score, 72)

    # 적합도
    if score >= 60: fit = "높음"
    elif score >= 45: fit = "중간"
    else: fit = "낮음"

    # D-day: 착공일 기준 투입 예상 (착공 후 2개월)
    invest_date = ""
    if stcns_day and len(stcns_day) == 8:
        try:
            sd = datetime(int(stcns_day[:4]), int(stcns_day[4:6]), int(stcns_day[6:]))
            invest_date = (sd + timedelta(days=60)).strftime("%Y-%m-%d")
        except:
            pass
    elif pms_day and len(pms_day) == 8:
        try:
            pd_ = datetime(int(pms_day[:4]), int(pms_day[4:6]), int(pms_day[6:]))
            invest_date = (pd_ + timedelta(days=120)).strftime("%Y-%m-%d")
        except:
            pass

    return {
        "현장명":     site_name,
        "지역":       addr or region_name,
        "시도":       sido,
        "유형":       purpose_name,
        "출처":       "건축허가",
        "공고일":     to_iso(pms_day),
        "착공일":     to_iso(stcns_day),
        "사용승인일": to_iso(use_apr_day),
        "투입예상":   invest_date,
        "규모":       scale,
        "연면적":     total_area,
        "세대수":     hhld,
        "적합도":     fit,
        "점수":       score,
        "추천품목":   [],
        "_source":    "arch_pms",
    }


# ───────────────────────────────────────────────
# 메인 수집 루프
# ───────────────────────────────────────────────
def collect():
    cutoff = (datetime.now() - timedelta(days=MONTHS_BACK * 30)).strftime("%Y%m%d")
    log.info(f"수집 시작 — 기준일: {cutoff} 이후 허가 또는 착공")

    results = []
    seen_pk  = set()  # 중복 제거용

    for sido_key, region_name, sigungu_cd, bjdong_list in REGIONS:
        sido = SIDO_MAP.get(sido_key, sido_key)
        for bjdong_cd in bjdong_list:
            try:
                total, items = fetch_page(sigungu_cd, bjdong_cd, page=1)
            except Exception as e:
                log.warning(f"  [{region_name}/{bjdong_cd}] 오류: {e}")
                time.sleep(SLEEP_SEC)
                continue

            if total == 0:
                time.sleep(SLEEP_SEC * 0.5)
                continue

            # 페이지가 100건 초과시 추가 페이지 수집 (최대 5페이지)
            all_items = list(items)
            pages = min(5, (total + MAX_ROWS - 1) // MAX_ROWS)
            for pg in range(2, pages + 1):
                try:
                    _, more = fetch_page(sigungu_cd, bjdong_cd, page=pg)
                    all_items.extend(more)
                    time.sleep(SLEEP_SEC)
                except:
                    break

            # 필터링
            kept = 0
            for it in all_items:
                pk = it.get("mgmPmsrgstPk")
                if pk in seen_pk:
                    continue
                seen_pk.add(pk)

                pms_day   = (it.get("archPmsDay") or "").strip()
                stcns_day = (it.get("realStcnsDay") or "").strip()
                use_day   = (it.get("useAprDay") or "").strip()
                area      = float(it.get("totArea") or 0)
                purp_cd   = (it.get("mainPurpsCd") or "").strip()

                # 이미 사용승인(준공) 된 것 제외
                if use_day and use_day < datetime.now().strftime("%Y%m%d"):
                    continue
                # 면적 필터
                if area < MIN_AREA:
                    continue
                # 날짜 필터: 최근 허가 또는 착공
                recent_pms   = is_recent(pms_day, cutoff)
                recent_stcns = is_recent(stcns_day, cutoff)
                if not (recent_pms or recent_stcns):
                    continue
                # 용도 필터
                if not is_target_purpose(purp_cd):
                    continue

                results.append(normalize(it, sido, region_name))
                kept += 1

            if kept > 0 or total > 0:
                log.info(f"  [{sido}/{region_name}/{bjdong_cd}] total={total} → kept={kept}")
            time.sleep(SLEEP_SEC)

    # 점수 내림차순 정렬
    results.sort(key=lambda r: -r["점수"])
    log.info(f"\n수집 완료: {len(results)}건")

    OUT_FILE.write_text(
        json.dumps({"generated_at": datetime.now().isoformat(),
                    "count": len(results),
                    "sites": results},
                   ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    log.info(f"저장 완료: {OUT_FILE}")
    return results


if __name__ == "__main__":
    sites = collect()
    # 요약 출력
    if sites:
        print(f"\n=== 수집 결과 요약 ({len(sites)}건) ===")
        from collections import Counter
        sido_cnt = Counter(s["시도"] for s in sites)
        fit_cnt  = Counter(s["적합도"] for s in sites)
        type_cnt = Counter(s["유형"] for s in sites)
        print("시도별:", dict(sido_cnt.most_common(10)))
        print("적합도:", dict(fit_cnt))
        print("용도 TOP5:", dict(type_cnt.most_common(5)))
        print("\n샘플 3건:")
        for s in sites[:3]:
            print(f"  {s['시도']} | {s['현장명'][:25]} | {s['유형']} | {s['규모']} | 허가:{s['공고일']} | 착공:{s['착공일']} | {s['적합도']} {s['점수']}점")
