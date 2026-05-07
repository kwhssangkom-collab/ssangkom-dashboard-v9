"""데이터 파이프라인: DB → JSON 변환
착공상태 재판정 + 긴급도 지수 + 제품 추천 스코어링 + unified_list 생성
"""
import json
from datetime import date, datetime, timedelta
from .config import DB_PATH
from .db import get_conn

import os
_PRODUCTS_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "ssangkom_products.json",
)


def _load_products():
    try:
        with open(_PRODUCTS_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


PRODUCTS = _load_products()

# ═══════════════════════════════════════════════════════════════════
# 1. 현장 컨텍스트 태그 추출
# ═══════════════════════════════════════════════════════════════════

_CIVIL_KW      = ["도로","포장","교량","터널","하수","상수","하천","항만","댐","배수","정수장","정수처리","제방","지하철","철도","궤도"]
_WATERPROOF_KW = ["방수","옥상","누수","방수공사","외벽방수","지붕방수"]
_RESIDENTIAL_KW= ["아파트","주택","공동주택","주거","기숙사","오피스텔","빌라","연립"]
_SCHOOL_KW     = ["학교","청사","병원","체육관","문화회관","복지관","도서관","교실","행정복지","주민센터"]
_REMODEL_KW    = ["리모델링","보수","개선","개수","재건축","대수선","리뉴얼","내부수리"]
_TILE_KW       = ["타일","바닥재","인테리어마감","마감공사"]
_FLOOR_KW      = ["바닥","슬래브","바닥마감","바닥재"]
_COMMERCIAL_KW = ["상가","판매시설","근린생활","업무시설","호텔","오피스"]
_EXTERIOR_KW   = ["외벽","외장","외부마감","파사드"]


def _extract_context_tags(name: str, site_type: str) -> set:
    tags = set()
    n = (name or "").replace(" ", "")

    # 현장유형 기본 태그
    base = {
        "APT":  {"interior", "residential", "tile", "grout", "floor"},
        "공공": {"interior", "tile", "grout", "floor"},
        "상업": {"interior", "tile", "floor"},
        "도로": {"civil", "mortar"},
        "기타": set(),
    }
    tags |= base.get(site_type, set())

    # 공고명 키워드 오버라이드
    if any(k in n for k in _CIVIL_KW):
        tags |= {"civil", "mortar"}
        tags -= {"interior", "tile", "residential", "grout"}

    if any(k in n for k in _WATERPROOF_KW):
        tags |= {"waterproof", "exterior"}

    if any(k in n for k in _RESIDENTIAL_KW):
        tags |= {"interior", "residential", "tile"}

    if any(k in n for k in _SCHOOL_KW):
        tags |= {"interior", "tile", "floor"}

    if any(k in n for k in _REMODEL_KW):
        tags |= {"remodel", "tile", "interior", "waterproof"}

    if any(k in n for k in _TILE_KW):
        tags.add("tile")

    if any(k in n for k in _FLOOR_KW):
        tags.add("floor")

    if any(k in n for k in _COMMERCIAL_KW):
        tags |= {"interior", "floor"}

    if any(k in n for k in _EXTERIOR_KW):
        tags |= {"exterior", "waterproof"}

    return tags


# ═══════════════════════════════════════════════════════════════════
# 2. 제품 스코어링 (지시안 §6·7·8 기반)
# ═══════════════════════════════════════════════════════════════════

def _score_product(product: dict, context_tags: set) -> int:
    ncate  = product.get("normalized_cate_name", "")
    nscate = product.get("normalized_scate_name", "")
    usage  = set(product.get("usage_tags", []))

    is_civil       = "civil"       in context_tags
    is_interior    = "interior"    in context_tags
    is_residential = "residential" in context_tags
    is_tile        = "tile"        in context_tags
    is_waterproof  = "waterproof"  in context_tags
    is_exterior    = "exterior"    in context_tags
    is_floor       = "floor"       in context_tags
    is_remodel     = "remodel"     in context_tags
    is_grout       = "grout"       in context_tags

    # usage_tags 겹침 기반 기본 점수 (0~50)
    overlap = len(context_tags & usage)
    base    = min(50, overlap * 15)

    # ── 타일/건축용접착제 (메인 품목) ─────────────────────────────
    if ncate == "타일/건축용접착제":
        if is_civil and not is_remodel:
            return 0                          # 도로/토목 → 억지 금지
        if is_exterior and not is_interior and not is_tile:
            return max(0, base - 20)          # 순수 외벽·방수 현장
        if is_interior or is_residential or is_tile:
            bonus = 30
            if nscate in ("내장타일 접착제", "고성능타일 접착제"):
                bonus += 15
            elif nscate == "에폭시 접착제":
                bonus += 10
            elif nscate == "PVC 바닥타일 접착제" and is_floor:
                bonus += 10
            elif nscate == "스티로폼 본드":
                bonus += 3
            return min(100, base + bonus)
        return min(55, base + 10)             # 애매한 경우: 후순위

    # ── 목공/지물용접착제 ─────────────────────────────────────────
    elif ncate == "목공/지물용접착제":
        if is_civil:
            return 0
        if nscate == "핫멜트 접착제":          # 보조재
            return max(0, base - 10)
        if is_interior:
            return min(80, base + 20)
        return min(60, base)

    # ── 타일/특수시멘트 ───────────────────────────────────────────
    elif ncate == "타일/특수시멘트":
        if is_civil:
            if nscate == "특수몰탈":
                return min(90, base + 35)
            if nscate in ("내장 줄눈용 시멘트", "내장 칼라줄눈 시멘트", "압착용 타일 시멘트"):
                return 0                      # 토목 현장 금지
        if is_interior or is_tile or is_grout:
            if nscate in ("내장 줄눈용 시멘트", "내장 칼라줄눈 시멘트"):
                return min(88, base + 28)
            if nscate == "압착용 타일 시멘트":
                return min(85, base + 25)
        if is_exterior:
            if nscate in ("외장 칼라줄눈 시멘트", "수지미장"):
                return min(85, base + 25)
        return min(60, base + 5)

    # ── 미장/도장/방수제 ──────────────────────────────────────────
    elif ncate == "미장/도장/방수제":
        if is_civil or is_waterproof:
            bonus_map = {
                "방수제/표면강화제": 35, "발수제": 30, "프라이머": 30,
                "몰탈접착강화제": 25, "혼화제": 20, "방동제": 20,
            }
            return min(92, base + bonus_map.get(nscate, 15))
        if is_interior or is_remodel:
            if nscate in ("건축용 퍼티", "프라이머", "몰탈접착강화제"):
                return min(80, base + 22)
            return min(68, base + 12)
        return min(55, base + 5)

    # ── 건축용품 (보조재) ─────────────────────────────────────────
    elif ncate == "건축용품":
        if nscate == "포장/보양/소모품":
            return max(0, base - 20)
        if nscate == "타일클리너" and (is_interior or is_tile):
            return min(55, base + 12)
        if nscate == "실란트" and is_remodel:
            return min(60, base + 15)
        if nscate == "우레탄폼" and (is_interior or is_remodel):
            return min(58, base + 10)
        return min(45, base)

    return max(0, min(100, base))


def _make_reason(product: dict, context_tags: set) -> str:
    ncate  = product.get("normalized_cate_name", "")
    parts  = []
    if "residential" in context_tags or ("interior" in context_tags and "tile" in context_tags):
        parts.append("실내 타일·마감 시공")
    elif "interior" in context_tags:
        parts.append("실내 공사")
    if "civil" in context_tags and ncate in ("타일/특수시멘트", "미장/도장/방수제"):
        parts.append("토목·도로 자재")
    if "waterproof" in context_tags and ncate == "미장/도장/방수제":
        parts.append("방수·외벽 처리")
    if "remodel" in context_tags:
        parts.append("리모델링·보수 현장")
    if not parts:
        parts.append(f"{ncate} 용도 부합")
    return ", ".join(parts) + " 적합"


def _recommend_products(name: str, site_type: str, max_n: int = 5) -> list:
    """현장명 + 유형 기반 제품 추천 (객체 배열 반환)"""
    ctx = _extract_context_tags(name, site_type)
    scored = []
    for p in PRODUCTS:
        s = _score_product(p, ctx)
        if s >= 40:
            scored.append({
                "name":          p["name"],
                "url":           p.get("url", ""),
                "category_path": p.get("category_path", ""),
                "score":         s,
                "reason":        _make_reason(p, ctx),
                "desc":          p.get("desc", ""),
                "category":      p.get("normalized_cate_name", ""),
            })
    scored.sort(key=lambda x: -x["score"])
    return scored[:max_n]


# ═══════════════════════════════════════════════════════════════════
# 3. 긴급도 지수 (Section 5 입찰 테이블 + unified_list 우선순위)
# ═══════════════════════════════════════════════════════════════════

def _urgency_index(site: dict) -> float:
    """0~100 긴급도: D-day촉박도(35) + 적합도티어(30) + 규모(20) + 지역온도(15)"""
    today = date.today()

    # D-day 촉박도 (35점) — 마감 지난 입찰 페널티 적용
    end_plan   = site.get("end_date_plan")
    start_date = site.get("start_date")
    dday_s = 0
    if end_plan:
        try:
            ep   = date.fromisoformat(end_plan)
            left = (ep - today).days
            if   left >  365: dday_s = 5
            elif left >  180: dday_s = 12
            elif left >   90: dday_s = 20
            elif left >   30: dday_s = 27
            elif left >=    0: dday_s = 33
            elif left >=  -14: dday_s = 22   # 2주 이내 마감
            elif left >=  -60: dday_s = 12   # 2개월 이내 마감
            elif left >= -180: dday_s = 6    # 6개월 이내 마감
            else:              dday_s = 2    # 오래된 마감
        except Exception:
            dday_s = 10
    elif start_date:
        try:
            sp  = date.fromisoformat(start_date)
            age = (today - sp).days
            if   age <= 7:  dday_s = 28
            elif age <= 30: dday_s = 22
            elif age <= 90: dday_s = 14
            else:           dday_s = 6
        except Exception:
            dday_s = 8

    # 적합도 티어 (30점)
    status    = site.get("status", "PENDING")
    site_type = site.get("site_type", "기타")
    if   status == "ACTIVE":        tier_s = 28 if site_type == "APT" else 22
    elif status == "LIKELY_ACTIVE": tier_s = 20
    elif status == "PENDING":       tier_s = 12
    else:                           tier_s = 5

    # 규모 (20점) — 세분화
    amt        = float(site.get("contract_amt") or 0)
    floor_area = float(site.get("floor_area")   or 0)
    if   amt >= 200 or floor_area >= 30000: size_s = 20
    elif amt >= 100 or floor_area >= 15000: size_s = 18
    elif amt >=  50 or floor_area >=  8000: size_s = 15
    elif amt >=  30 or floor_area >=  5000: size_s = 13
    elif amt >=  10 or floor_area >=  2000: size_s = 11
    elif amt >=   5 or floor_area >=  1000: size_s = 10
    elif amt >   0  or floor_area >      0: size_s = 8
    else:                                   size_s = 5

    # 지역 온도 (15점)
    sido = site.get("sido") or ""
    if any(h in sido for h in ["서울", "경기", "인천"]):  reg_s = 15
    elif any(h in sido for h in ["부산", "대구", "대전", "광주", "울산"]): reg_s = 11
    else:                                                  reg_s = 7

    return round(dday_s + tier_s + size_s + reg_s, 1)


# ═══════════════════════════════════════════════════════════════════
# 4. unified_list 용 점수 / 적합도
# ═══════════════════════════════════════════════════════════════════

def _site_score(sido: str, amt, units, open_date: str, source: str) -> int:
    """0~100 종합 점수: 규모(40) + 지역(25) + 최신성(20) + 출처(15)"""
    today = date.today()

    # 규모 (40점)
    try:
        if units and int(units) > 0:
            u = int(units)
            if   u >= 2000: size = 40
            elif u >= 1000: size = 32
            elif u >=  500: size = 25
            elif u >=  200: size = 18
            elif u >=  100: size = 12
            else:           size = 7
        elif amt and float(amt) > 0:
            a = float(amt)
            if   a >= 200: size = 40
            elif a >= 100: size = 32
            elif a >=  50: size = 25
            elif a >=  30: size = 20
            elif a >=  10: size = 15
            elif a >=   5: size = 12
            elif a >=   1: size = 8
            else:          size = 5
        else:
            size = 5
    except Exception:
        size = 5

    # 지역 (25점)
    sido = sido or ""
    if   any(h in sido for h in ["서울", "경기", "인천"]):             region = 25
    elif any(h in sido for h in ["부산", "대구", "대전", "광주", "울산"]): region = 18
    else:                                                               region = 10

    # 최신성 (20점)
    recency = 9
    if open_date:
        try:
            age = (today - date.fromisoformat(open_date[:10])).days
            if   age <= 7:  recency = 20
            elif age <= 30: recency = 15
        except Exception:
            pass

    # 출처 (15점)
    src = {"분양": 15, "cals": 12, "입찰": 10}.get(source, 10)

    return size + region + recency + src


def _fit_label(score: int) -> str:
    if score >= 62: return "높음"
    if score >= 40: return "중간"
    return "낮음"


# ═══════════════════════════════════════════════════════════════════
# 5. unified_list 변환 헬퍼
# ═══════════════════════════════════════════════════════════════════

_TYPE_LABEL = {"APT": "APT", "공공": "공공공사", "상업": "상업시설", "도로": "도로공사", "기타": "공사"}

_BID_TYPE_KW = {
    "APT":  ["아파트", "공동주택", "주상복합", "오피스텔"],
    "도로": ["도로", "포장", "교량", "터널", "하수", "상수"],
    "공공": ["학교", "청사", "병원", "체육관", "문화", "복지관", "도서관"],
    "상업": ["상가", "판매", "근린", "업무", "호텔"],
}

def _guess_site_type(name: str) -> str:
    for t, kws in _BID_TYPE_KW.items():
        if any(k in (name or "") for k in kws):
            return t
    return "기타"


def _bid_to_unified(b: dict) -> dict:
    name      = b.get("현장명", "")
    sido      = b.get("시도") or ""
    amt       = b.get("계약금액(억)")
    bid_id    = b.get("id", "")
    site_type = b.get("현장유형") or _guess_site_type(name)
    open_date = b.get("착공일") or ""        # narainfor: open_date
    close_date= b.get("준공예정일") or ""    # narainfor: close_date

    규모 = (f"{round(float(amt)*10)/10}억" if amt else "")
    score = _site_score(sido, amt, None, open_date, "입찰")
    fit   = _fit_label(score)

    # 긴급도 (Python 계산값 → JS에 직접 전달)
    urgency = _urgency_index({
        "end_date_plan": close_date,
        "start_date":    open_date,
        "status":        "LIKELY_ACTIVE",
        "site_type":     site_type,
        "sido":          sido,
        "contract_amt":  amt,
        "floor_area":    None,
    })

    bid_no = bid_id.replace("bid_", "")
    link   = (f"https://www.g2b.go.kr/link/PNPE027_01/single/?bidPbancNo={bid_no}&bidPbancOrd=000"
              if bid_no else "")

    return {
        "현장명":  name,
        "지역":    sido,
        "시도":    sido,
        "유형":    _TYPE_LABEL.get(site_type, "공사"),
        "출처":    "입찰",
        "공고일":  open_date,
        "규모":    규모,
        "적합도":  fit,
        "아이콘":  "🟥" if fit == "높음" else "🟡",
        "점수":    score,
        "긴급도":  urgency,
        "링크":    link,
        "추천품목": _recommend_products(name, site_type),
    }


def _sub_to_unified(s: dict) -> dict:
    name     = s.get("project_name", "")
    region   = s.get("region") or ""
    units    = s.get("units")
    sub_no   = str(s.get("sub_no", ""))
    open_date= s.get("sub_start_date") or ""

    규모 = (f"{int(units):,}세대" if units else "")
    score = _site_score(region, None, units, open_date, "분양")
    fit   = _fit_label(score)

    urgency = _urgency_index({
        "end_date_plan": s.get("move_in_date"),
        "start_date":    open_date,
        "status":        "LIKELY_ACTIVE",
        "site_type":     "APT",
        "sido":          region,
        "contract_amt":  None,
        "floor_area":    None,
    })

    link = (f"https://www.applyhome.co.kr/ai/aia/selectAPTLttotPblancDetail.do"
            f"?houseManageNo={sub_no}&pblancNo={sub_no}" if sub_no else "")

    return {
        "현장명":  name,
        "지역":    region,
        "시도":    region,
        "유형":    "APT",
        "출처":    "분양",
        "공고일":  open_date,
        "규모":    규모,
        "적합도":  fit,
        "아이콘":  "🟥" if fit == "높음" else "🟡",
        "점수":    score,
        "긴급도":  urgency,
        "링크":    link,
        "추천품목": _recommend_products(name, "APT"),
    }


# ═══════════════════════════════════════════════════════════════════
# 6. 메인 파이프라인
# ═══════════════════════════════════════════════════════════════════

def generate_dashboard_json(output_path: str = None) -> dict:
    conn  = get_conn()
    today = date.today()

    # CALS 현장 (COMPLETED 제외, 최신 200건)
    sites = conn.execute("""
        SELECT * FROM sites
        WHERE status NOT IN ('COMPLETED')
        ORDER BY updated_at DESC LIMIT 200
    """).fetchall()

    # 나라장터 입찰 (최근 90일)
    cutoff = (today - timedelta(days=90)).isoformat()
    bids = conn.execute("""
        SELECT * FROM bids WHERE open_date >= ? ORDER BY open_date DESC
    """, (cutoff,)).fetchall()

    # 청약 공고 (모집중+예정)
    subs = conn.execute("""
        SELECT * FROM subscriptions WHERE status IN ('모집중','예정')
        ORDER BY sub_start_date DESC LIMIT 100
    """).fetchall()

    conn.close()

    # ── CALS records (Section 5) ──────────────────────────────────
    records = []
    for s in sites:
        s = dict(s)
        urgency    = _urgency_index(s)
        top_prods  = _recommend_products(s.get("site_name",""), s.get("site_type","기타"))

        end_plan = s.get("end_date_plan")
        ddays    = None
        if end_plan:
            try:
                ddays = (date.fromisoformat(end_plan) - today).days
            except Exception:
                pass

        records.append({
            "현장명":      s["site_name"],
            "주소":        s.get("address") or "",
            "시도":        s.get("sido") or "",
            "시공사":      s.get("contractor") or "",
            "발주처":      s.get("client") or "",
            "계약금액(억)": s.get("contract_amt"),
            "착공일":      s.get("start_date"),
            "준공예정일":  s.get("end_date_plan"),
            "착공상태":    s.get("status") or "UNKNOWN",
            "현장유형":    s.get("site_type") or "기타",
            "연면적":      s.get("floor_area"),
            "세대수":      s.get("units"),
            "D-day":       ddays,
            "긴급도":      urgency,
            "출처":        s.get("source") or "",
            "추천품목":    top_prods,
            "id":          s["id"],
        })

    # ── 나라장터 bid_records (Section 5) ─────────────────────────
    bid_records = []
    for b in bids:
        b = dict(b)
        name      = b.get("bid_name", "")
        site_type = _guess_site_type(name)
        amt       = b.get("bid_amt") or 0
        pseudo    = {
            "status":       "LIKELY_ACTIVE",
            "site_type":    site_type,
            "sido":         b.get("sido") or "",
            "contract_amt": amt,
            "floor_area":   None,
            "end_date_plan":b.get("close_date"),
            "start_date":   b.get("open_date"),
        }
        urgency   = _urgency_index(pseudo)
        top_prods = _recommend_products(name, site_type)

        close_date = b.get("close_date")
        ddays      = None
        if close_date:
            try:
                ddays = (date.fromisoformat(close_date) - today).days
            except Exception:
                pass

        bid_records.append({
            "현장명":      name,
            "주소":        "",
            "시도":        b.get("sido") or "",
            "시공사":      "",
            "발주처":      b.get("client") or "",
            "계약금액(억)": amt if amt else None,
            "착공일":      b.get("open_date"),
            "준공예정일":  b.get("close_date"),
            "착공상태":    "LIKELY_ACTIVE",
            "현장유형":    site_type,
            "연면적":      None,
            "세대수":      None,
            "D-day":       ddays,
            "긴급도":      urgency,
            "출처":        "입찰",
            "추천품목":    top_prods,
            "id":          f"bid_{b.get('bid_no','')}",
        })

    # ── unified_list (Section 1 유망 현장 리스트) ─────────────────
    unified = []

    # 입찰 공고 변환
    for b in bids:
        b   = dict(b)
        amt = b.get("bid_amt") or 0
        entry = _bid_to_unified({
            "현장명":      b.get("bid_name", ""),
            "시도":        b.get("sido") or "",
            "계약금액(억)": amt if amt else None,
            "현장유형":    _guess_site_type(b.get("bid_name","")),
            "착공일":      b.get("open_date"),
            "준공예정일":  b.get("close_date"),
            "id":          f"bid_{b.get('bid_no','')}",
        })
        if entry["적합도"] != "낮음":
            unified.append(entry)

    # 청약 분양 변환
    for s in subs:
        entry = _sub_to_unified(dict(s))
        if entry["적합도"] != "낮음":
            unified.append(entry)

    # 점수 내림차순 정렬, 최대 300건
    unified.sort(key=lambda x: -x["점수"])
    unified = unified[:300]

    # ── 요약 통계 ─────────────────────────────────────────────────
    all_records = records + bid_records
    status_counts = {}
    for r in all_records:
        st = r["착공상태"]
        status_counts[st] = status_counts.get(st, 0) + 1

    def _strip(r):
        r.pop("raw_json", None)
        return r

    dashboard_data = {
        "records":      records,
        "bid_records":  bid_records,
        "subscriptions":[_strip(dict(s)) for s in subs],
        "unified_list": unified,
        "summary": {
            "total":         len(all_records),
            "cals_count":    len(records),
            "bid_count":     len(bid_records),
            "unified_count": len(unified),
            "status_counts": status_counts,
            "generated_at":  datetime.now().isoformat(),
        },
    }

    if output_path:
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(dashboard_data, f, ensure_ascii=False, indent=2)
        print(f"대시보드 데이터 저장: {output_path} ({len(records)}건 + {len(bid_records)}건 입찰 + {len(unified)}건 unified)")

    return dashboard_data


if __name__ == "__main__":
    import os
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "dashboard_data.json")
    generate_dashboard_json(out)
