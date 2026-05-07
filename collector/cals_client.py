"""CALS LINK API 클라이언트 (Auth-B)
확인된 엔드포인트: selectIoCmProjCorpInfoList (업체+공사명 목록, total=987)
"""
import requests
import json
import time
from datetime import datetime
from .config import CALS_KEY, CALS_BASE
from .db import upsert_site, log_run


def _get(endpoint: str, params: dict) -> dict:
    url = f"{CALS_BASE}/{endpoint}.do"
    params = {"serviceKey": CALS_KEY, "type": "json", **params}
    resp = requests.get(url, params=params, timeout=30)
    resp.raise_for_status()
    return resp.json()["response"]["body"]


def collect_companies(max_pages: int = 10) -> list:
    """
    업체+공사명 목록 수집 (selectIoCmProjCorpInfoList)
    총 987건, pageNo/numOfRows 지원
    반환 필드: cmnm(업체명), brn(사업자번호), rprnNm(대표), cwkNm(공사명)
    """
    all_items = []
    page = 1
    while page <= max_pages:
        body = _get("selectIoCmProjCorpInfoList", {"pageNo": page, "numOfRows": 100})
        items = body.get("items", [])
        if not items:
            break
        all_items.extend(items)
        total = body.get("totalCount", 0)
        if len(all_items) >= total:
            break
        page += 1
        time.sleep(0.3)
    return all_items


def ingest_companies():
    """CALS 업체 데이터를 sites 테이블에 저장"""
    start = datetime.now()
    added = 0
    try:
        items = collect_companies(max_pages=10)
        for item in items:
            site = {
                "id": f"cals_{item['brn']}",
                "source": "cals",
                "site_name": item.get("cwkNm", ""),
                "address": None,
                "sido": None,
                "sigungu": None,
                "contractor": item.get("cmnm", ""),
                "client": None,
                "contract_amt": None,
                "start_date": None,
                "end_date_plan": None,
                "end_date_real": None,
                "status": "UNKNOWN",
                "site_type": _guess_type(item.get("cwkNm", "")),
                "floor_area": None,
                "units": None,
                "raw_json": json.dumps(item, ensure_ascii=False),
                "collected_at": start.isoformat(),
                "updated_at": start.isoformat(),
            }
            upsert_site(site)
            added += 1
        duration = (datetime.now() - start).total_seconds()
        log_run("cals", added, 0, duration=duration)
        print(f"CALS 수집 완료: {added}건, {duration:.1f}초")
    except Exception as e:
        log_run("cals", added, 0, error=str(e))
        raise


def _guess_type(cwk_name: str) -> str:
    name = cwk_name or ""
    if any(k in name for k in ["아파트", "공동주택", "APT", "주상복합"]):
        return "APT"
    if any(k in name for k in ["도로", "교량", "터널", "포장"]):
        return "도로"
    if any(k in name for k in ["공공", "관공서", "청사", "학교", "병원"]):
        return "공공"
    if any(k in name for k in ["상가", "오피스텔", "판매", "근린"]):
        return "상업"
    return "기타"


if __name__ == "__main__":
    from .db import init_db
    init_db()
    ingest_companies()
