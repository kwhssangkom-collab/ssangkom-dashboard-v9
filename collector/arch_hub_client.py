"""건축HUB (세움터) API 클라이언트 - 공공데이터포털 Auth-A 필요
API: 국토교통부_건축HUB_건축인허가정보 서비스 (ArchPmsHubService)
착공일/준공예정일 포함 → ACTIVE 판정 보완용

주의사항:
  - sigunguCd(5자리) + bjdongCd(5자리) 두 파라미터 모두 필수
  - 날짜 필터 미지원 → 클라이언트 측에서 archPmsDay >= CUTOFF_YEAR 필터링
  - 법정동코드 기준: 시도(2)+시군구(3) / 읍면동코드(5)

신청 URL: https://www.data.go.kr/data/15044948/openapi.do
"""
import requests
import json
import time
from datetime import datetime, date, timedelta
from .config import PUBLIC_DATA_KEY, ARCH_HUB_BASE
from .db import upsert_site, log_run

# 최소 허가연도 (이전 데이터 제외)
CUTOFF_YEAR = 2022

# 주요 건설 활동 법정동코드 (sigunguCd, bjdongCd) 목록
# 법정동코드 10자리 = 시도(2)+시군구(3)+읍면동(5): 앞 5자리=sigunguCd, 뒤 5자리=bjdongCd
_TARGET_CODES = [
    # 서울 강남구
    ("11680", "10300"), ("11680", "10400"), ("11680", "10500"), ("11680", "10600"),
    ("11680", "10700"), ("11680", "11000"), ("11680", "11200"),
    # 서울 서초구
    ("11650", "10100"), ("11650", "10200"), ("11650", "10300"), ("11650", "10400"),
    ("11650", "10600"), ("11650", "10700"), ("11650", "10800"),
    # 서울 송파구
    ("11710", "10100"), ("11710", "10200"), ("11710", "10400"), ("11710", "10500"),
    ("11710", "10600"), ("11710", "10900"),
    # 서울 마포구
    ("11140", "10100"), ("11140", "10200"), ("11140", "10300"), ("11140", "10400"),
    # 서울 강서구
    ("11160", "10100"), ("11160", "10200"), ("11160", "10300"),
    # 서울 은평구
    ("11120", "10100"), ("11120", "10300"),
    # 서울 동대문구
    ("11060", "10100"), ("11060", "10200"),
    # 서울 강동구
    ("11740", "10100"), ("11740", "10200"), ("11740", "10300"),
    # 서울 노원구
    ("11110", "10100"), ("11110", "10200"),
    # 경기 수원시
    ("41111", "10100"), ("41111", "10200"),
    ("41113", "10100"), ("41115", "10100"),
    # 경기 성남시
    ("41131", "10100"), ("41133", "10100"), ("41135", "10100"),
    # 경기 고양시
    ("41281", "10100"), ("41285", "10100"),
    # 경기 화성시
    ("41590", "10100"), ("41590", "10200"),
    # 경기 남양주시
    ("41360", "10100"), ("41360", "10200"),
    # 경기 평택시
    ("41220", "10100"),
    # 경기 하남시
    ("41450", "10100"),
    # 인천 연수구
    ("28185", "10100"), ("28185", "10200"),
    # 인천 서구
    ("28260", "10100"), ("28260", "10200"),
    # 부산 해운대구
    ("26350", "10100"), ("26350", "10200"),
    # 대구 수성구
    ("27200", "10100"),
]


def _check_key():
    if not PUBLIC_DATA_KEY:
        raise RuntimeError(
            "공공데이터포털 API 키(PUBLIC_DATA_KEY)가 config.py에 설정되지 않았습니다."
        )


def _get_page(sigungu_cd: str, bjdong_cd: str, page: int) -> dict:
    _check_key()
    url = f"{ARCH_HUB_BASE}/ArchPmsHubService/getApBasisOulnInfo"
    params = {
        "serviceKey": PUBLIC_DATA_KEY,
        "sigunguCd": sigungu_cd,
        "bjdongCd": bjdong_cd,
        "numOfRows": 100,
        "pageNo": page,
        "_type": "json",
    }
    resp = requests.get(url, params=params, timeout=30)
    resp.raise_for_status()
    return resp.json().get("response", {}).get("body", {})


def _is_recent_active(item: dict) -> bool:
    """CUTOFF_YEAR 이후 허가 + 미준공 현장만 포함"""
    arch_day = str(item.get("archPmsDay", "") or "")
    use_apr = str(item.get("useAprDay", "") or "").strip()
    if len(arch_day) < 4:
        return False
    try:
        if int(arch_day[:4]) < CUTOFF_YEAR:
            return False
    except Exception:
        return False
    # 사용승인일이 있으면 준공 완료 → 제외
    if use_apr and len(use_apr) == 8 and use_apr.isdigit():
        today = date.today()
        try:
            apr_d = date(int(use_apr[:4]), int(use_apr[4:6]), int(use_apr[6:8]))
            if apr_d < today:
                return False
        except Exception:
            pass
    return True


def _determine_status(start_date: str, end_date_plan: str, end_date_real: str) -> str:
    today = date.today()

    def parse(d):
        if not d:
            return None
        try:
            return date.fromisoformat(d[:10])
        except Exception:
            return None

    sd = parse(start_date)
    epd = parse(end_date_plan)
    erd = parse(end_date_real)

    if erd:
        return "COMPLETED"
    if epd and epd < today - timedelta(days=30):
        return "COMPLETED"
    if sd:
        return "ACTIVE"
    return "PENDING"


def ingest_arch_permits(target_codes: list = None, max_pages_per_code: int = 3):
    """건축 허가 데이터를 sites 테이블에 저장

    max_pages_per_code: 코드당 최대 페이지 수 (100건/페이지)
                        3 = 최대 300건/동, 전체 ~50코드 × 3페이지 = 150 API 호출
    """
    if not target_codes:
        target_codes = _TARGET_CODES

    start = datetime.now()
    added = 0
    skipped = 0
    try:
        for i, (sg, bj) in enumerate(target_codes):
            for page in range(1, max_pages_per_code + 1):
                try:
                    body = _get_page(sg, bj, page)
                    items = body.get("items", {})
                    if isinstance(items, dict):
                        items = items.get("item", [])
                    if isinstance(items, dict):
                        items = [items]
                    if not items:
                        break

                    for item in items:
                        if not _is_recent_active(item):
                            skipped += 1
                            continue

                        start_date = _fmt_date(
                            item.get("realStcnsDay") or item.get("stcnsSchedDay")
                        )
                        end_plan = _fmt_date(item.get("stcnsSchedDay"))
                        end_real = _fmt_date(item.get("useAprDay"))

                        pk = item.get("mgmPmsrgstPk", f"{sg}{bj}{added}")
                        site = {
                            "id": f"arch_{pk}",
                            "source": "arch_pms",
                            "site_name": (item.get("bldNm") or "").strip()
                                         or item.get("platPlc", ""),
                            "address": item.get("platPlc", ""),
                            "sido": item.get("siNm", ""),
                            "sigungu": item.get("sggNm", ""),
                            "contractor": None,
                            "client": None,
                            "contract_amt": None,
                            "start_date": start_date,
                            "end_date_plan": end_plan,
                            "end_date_real": end_real,
                            "status": _determine_status(start_date, end_plan, end_real),
                            "site_type": _arch_type(item.get("mainPurpsCdNm", "")),
                            "floor_area": _safe_float(item.get("totArea")),
                            "units": _safe_int(item.get("hhldCnt")),
                            "raw_json": json.dumps(item, ensure_ascii=False),
                            "collected_at": start.isoformat(),
                            "updated_at": start.isoformat(),
                        }
                        upsert_site(site)
                        added += 1

                    total = int(body.get("totalCount", 0) or 0)
                    if page * 100 >= total:
                        break
                    time.sleep(0.2)
                except Exception as e:
                    print(f"[WARN] 건축HUB {sg}/{bj} p{page}: {e}")
                    break

            if (i + 1) % 10 == 0:
                print(f"  진행: {i+1}/{len(target_codes)} 지역, {added}건 추가")

        duration = (datetime.now() - start).total_seconds()
        log_run("arch_pms", added, 0, duration=duration)
        print(f"건축HUB 수집 완료: {added}건 추가, {skipped}건 스킵, {duration:.1f}초")
    except Exception as e:
        log_run("arch_pms", added, 0, error=str(e))
        raise


def _fmt_date(d: str) -> str:
    if not d or len(str(d).strip()) < 8:
        return None
    d = str(d).strip().replace("-", "").replace(".", "").replace(" ", "")
    if len(d) < 8 or not d.isdigit():
        return None
    try:
        return f"{d[:4]}-{d[4:6]}-{d[6:8]}"
    except Exception:
        return None


def _safe_float(v) -> float:
    try:
        return float(v) if v else None
    except Exception:
        return None


def _safe_int(v) -> int:
    try:
        return int(v) if v else None
    except Exception:
        return None


def _arch_type(purpose: str) -> str:
    p = purpose or ""
    if "공동주택" in p or "아파트" in p:
        return "APT"
    if "업무" in p or "판매" in p or "근린생활" in p:
        return "상업"
    if "교육" in p or "의료" in p or "문화" in p or "공공" in p:
        return "공공"
    return "기타"
