"""나라장터 입찰공고 API 클라이언트 - 공공데이터포털 Auth-A 필요
API: 조달청_나라장터 입찰공고정보서비스 (1230000/ad/BidPublicInfoService)
확인된 엔드포인트: getBidPblancListInfoCnstwk
필수 파라미터: inqryDiv=1, 날짜 형식 YYYYMMDDHHMM (예: 202604010000)

신청 URL: https://www.data.go.kr/data/15129394/openapi.do
"""
import requests
import json
import time
from datetime import datetime, date, timedelta
from .config import PUBLIC_DATA_KEY, NARAINFOR_BASE
from .db import upsert_bid, log_run

# 확인된 엔드포인트 (2026-04-18 테스트)
_ENDPOINT = "ad/BidPublicInfoService/getBidPblancListInfoCnstwk"


def _check_key():
    if not PUBLIC_DATA_KEY:
        raise RuntimeError("PUBLIC_DATA_KEY 미설정. collector/config.py 참조.")


def _get(endpoint: str, params: dict) -> dict:
    _check_key()
    url = f"{NARAINFOR_BASE}/{endpoint}"
    params = {"serviceKey": PUBLIC_DATA_KEY, "numOfRows": 100, "pageNo": 1,
              "type": "json", **params}
    resp = requests.get(url, params=params, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    # 나라장터 응답 구조: response.body 또는 nkoneps.com.response.ResponseError
    if "nkoneps.com.response.ResponseError" in data:
        err = data["nkoneps.com.response.ResponseError"]["header"]
        raise RuntimeError(f"나라장터 API 에러 {err['resultCode']}: {err['resultMsg']}")
    return data.get("response", {}).get("body", {})


def collect_construction_bids(from_date: str = None, to_date: str = None) -> list:
    """
    건설공사 입찰공고 수집
    from_date/to_date: YYYYMMDDHHMM 형식 (예: 202604010000)
    최대 조회 범위: 약 1개월
    주요 필드: bidNtceNo, bidNtceNm, dminsttNm, presmptPrce, bidNtceDt, bidClseDt
    """
    if not from_date:
        from_date = (date.today() - timedelta(days=30)).strftime("%Y%m%d") + "0000"
    if not to_date:
        to_date = date.today().strftime("%Y%m%d") + "2359"

    all_items = []
    page = 1
    while True:
        try:
            body = _get(
                _ENDPOINT,
                {"inqryDiv": "1", "inqryBgnDt": from_date, "inqryEndDt": to_date, "pageNo": page}
            )
            items = body.get("items", [])
            if isinstance(items, dict):
                items = items.get("item", [])
            if not items:
                break
            all_items.extend(items)
            if len(all_items) >= body.get("totalCount", 0):
                break
            page += 1
            time.sleep(0.3)
        except Exception as e:
            print(f"[WARN] 나라장터 페이지 {page} 수집 오류: {e}")
            break

    return all_items


def ingest_construction_bids():
    """나라장터 건설 입찰공고를 bids 테이블에 저장"""
    start = datetime.now()
    added = 0
    try:
        items = collect_construction_bids()
        for item in items:
            amt_str = item.get("presmptPrce", "0") or "0"
            try:
                amt = float(str(amt_str).replace(",", "")) / 1e8  # 원 → 억원
            except Exception:
                amt = None

            # 시도 추출: cnstrtsiteRgnNm > ntceInsttNm > 공고명 순서로 우선순위
            sido_text = (
                item.get("cnstrtsiteRgnNm", "") or
                item.get("ntceInsttNm", "") or
                item.get("bidNtceNm", "")
            )
            bid = {
                "bid_no": item.get("bidNtceNo", ""),
                "site_id": None,
                "bid_name": item.get("bidNtceNm", ""),
                "client": item.get("dminsttNm", ""),
                "bid_amt": amt,
                "open_date": _fmt_date(item.get("bidNtceDt", "")),
                "close_date": _fmt_date(item.get("bidClseDt", "")),
                "bid_type": "공사",
                "sido": _extract_sido(sido_text),
                "raw_json": json.dumps(item, ensure_ascii=False),
                "collected_at": start.isoformat(),
            }
            if bid["bid_no"]:
                upsert_bid(bid)
                added += 1

        duration = (datetime.now() - start).total_seconds()
        log_run("narainfor", added, 0, duration=duration)
        print(f"나라장터 수집 완료: {added}건, {duration:.1f}초")
    except Exception as e:
        log_run("narainfor", added, 0, error=str(e))
        raise


def _fmt_date(d: str) -> str:
    """다양한 날짜 형식 처리: YYYYMMDDHHMM, YYYY-MM-DD HH:MM:SS, YYYYMMDD"""
    if not d:
        return None
    d = str(d).strip()
    # YYYY-MM-DD 또는 YYYY-MM-DD HH:MM:SS 형식
    if len(d) >= 10 and d[4] == "-":
        d = d[:10].replace("-", "")
    else:
        d = d[:8].replace("-", "").replace(".", "")
    if len(d) < 8 or not d.isdigit():
        return None
    try:
        return f"{d[:4]}-{d[4:6]}-{d[6:8]}"
    except Exception:
        return None


_SIDO_MAP = {
    "서울": "서울", "경기": "경기", "인천": "인천", "부산": "부산",
    "대구": "대구", "대전": "대전", "광주": "광주", "울산": "울산",
    "세종": "세종", "강원": "강원", "충북": "충북", "충남": "충남",
    "전북": "전북", "전남": "전남", "경북": "경북", "경남": "경남", "제주": "제주",
}


def _extract_sido(text: str) -> str:
    for k, v in _SIDO_MAP.items():
        if k in text:
            return v
    return None
