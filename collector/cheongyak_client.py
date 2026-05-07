"""청약홈 주택공급일정 API 클라이언트 - 공공데이터포털 Auth-A 필요
API: 한국부동산원_청약홈 분양정보 조회 서비스
실제 도메인: api.odcloud.kr (apis.data.go.kr 아님)

신청 URL: https://www.data.go.kr/data/15069145/openapi.do
"""
import requests
import json
import time
from datetime import datetime, date
from .config import PUBLIC_DATA_KEY
from .db import upsert_subscription, log_run

# 청약홈은 odcloud.kr 도메인 사용 (공공데이터포털 표준과 다름)
_BASE_URL = "https://api.odcloud.kr/api/ApplyhomeInfoDetailSvc/v1/getAPTLttotPblancDetail"


def _check_key():
    if not PUBLIC_DATA_KEY:
        raise RuntimeError("PUBLIC_DATA_KEY 미설정. collector/config.py 참조.")


def collect_subscriptions() -> list:
    """
    아파트 분양 공고 수집 (전체, 페이지네이션)
    주요 필드: PBLANC_NO, HOUSE_NM, HSSPLY_ADRES, CNSTRCT_ENTRPS_NM,
              RCEPT_BGNDE, RCEPT_ENDDE, MVN_PREARNGE_YM, SUBSCRPT_AREA_CODE_NM,
              TOT_SUPLY_HSHLDCO
    """
    _check_key()
    all_items = []
    page = 1
    per_page = 100

    while True:
        try:
            params = {
                "serviceKey": PUBLIC_DATA_KEY,
                "page": page,
                "perPage": per_page,
                "returnType": "JSON",
            }
            resp = requests.get(_BASE_URL, params=params, timeout=30)
            resp.raise_for_status()
            data = resp.json()

            items = data.get("data", [])
            if not items:
                break
            all_items.extend(items)

            total = data.get("totalCount", 0) or 0
            if len(all_items) >= total:
                break
            page += 1
            time.sleep(0.3)
        except Exception as e:
            print(f"[WARN] 청약홈 페이지 {page} 수집 오류: {e}")
            break

    return all_items


def ingest_subscriptions():
    """청약공고 데이터를 subscriptions 테이블에 저장"""
    start = datetime.now()
    added = 0
    try:
        items = collect_subscriptions()
        for item in items:
            sub_no = item.get("PBLANC_NO", "")
            if not sub_no:
                continue

            # 입주예정월: YYYYMM → YYYY-MM-01
            mvin = str(item.get("MVN_PREARNGE_YM", "") or "")
            move_in = f"{mvin[:4]}-{mvin[4:6]}-01" if len(mvin) >= 6 else None

            sub = {
                "sub_no": str(sub_no),
                "site_id": None,
                "project_name": item.get("HOUSE_NM", ""),
                "region": item.get("SUBSCRPT_AREA_CODE_NM", ""),
                "units": _safe_int(item.get("TOT_SUPLY_HSHLDCO")),
                "sub_start_date": _fmt_date(item.get("RCEPT_BGNDE", "")),
                "sub_end_date": _fmt_date(item.get("RCEPT_ENDDE", "")),
                "move_in_date": move_in,
                "status": _sub_status(item),
                "raw_json": json.dumps(item, ensure_ascii=False),
                "collected_at": start.isoformat(),
            }
            upsert_subscription(sub)
            added += 1

        duration = (datetime.now() - start).total_seconds()
        log_run("cheongyak", added, 0, duration=duration)
        print(f"청약홈 수집 완료: {added}건, {duration:.1f}초")
    except Exception as e:
        log_run("cheongyak", added, 0, error=str(e))
        raise


def _sub_status(item: dict) -> str:
    today = date.today().strftime("%Y%m%d")
    start = str(item.get("RCEPT_BGNDE", "") or "").replace("-", "")
    end = str(item.get("RCEPT_ENDDE", "") or "").replace("-", "")
    if start and end:
        if start <= today <= end:
            return "모집중"
        if start > today:
            return "예정"
    return "완료"


def _fmt_date(d: str) -> str:
    if not d:
        return None
    d = str(d)[:8].replace("-", "").replace(".", "")
    if len(d) < 8:
        return None
    return f"{d[:4]}-{d[4:6]}-{d[6:8]}"


def _safe_int(v) -> int:
    try:
        return int(v) if v else None
    except Exception:
        return None
