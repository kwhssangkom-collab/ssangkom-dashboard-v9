"""APScheduler 기반 자동 수집 스케줄러
매일 오전 6시: CALS → 나라장터 → 건축HUB → 청약홈 순서로 수집
수집 후 dashboard_data.json 자동 갱신
"""
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from datetime import datetime
import traceback
import os

from .config import PUBLIC_DATA_KEY, SCHEDULE_HOUR, SCHEDULE_MINUTE
from .db import init_db
from .cals_client import ingest_companies
from .pipeline import generate_dashboard_json

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT_JSON = os.path.join(BASE_DIR, "dashboard_data.json")


def run_collection():
    """전체 수집 파이프라인 실행"""
    print(f"\n{'='*50}")
    print(f"수집 시작: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*50}")

    errors = []

    # 1. CALS 업체/공사 수집 (Auth-B, 항상 실행)
    try:
        ingest_companies()
    except Exception as e:
        errors.append(f"CALS: {e}")
        print(f"[ERROR] CALS 수집 실패: {e}")

    # 2. Auth-A 필요 API (키 설정 시에만 실행)
    if PUBLIC_DATA_KEY:
        from .arch_hub_client import ingest_arch_permits
        from .narainfor_client import ingest_construction_bids
        from .cheongyak_client import ingest_subscriptions

        try:
            ingest_arch_permits()
        except Exception as e:
            errors.append(f"건축HUB: {e}")
            print(f"[ERROR] 건축HUB 수집 실패: {e}")

        try:
            ingest_construction_bids()
        except Exception as e:
            errors.append(f"나라장터: {e}")
            print(f"[ERROR] 나라장터 수집 실패: {e}")

        try:
            ingest_subscriptions()
        except Exception as e:
            errors.append(f"청약홈: {e}")
            print(f"[ERROR] 청약홈 수집 실패: {e}")
    else:
        print("[SKIP] Auth-A(공공데이터포털) 키 미설정 - config.py의 PUBLIC_DATA_KEY 입력 필요")

    # 3. 대시보드 JSON 생성
    try:
        result = generate_dashboard_json(OUTPUT_JSON)
        print(f"대시보드 갱신 완료: {result['summary']['total']}건")
    except Exception as e:
        errors.append(f"JSON생성: {e}")
        print(f"[ERROR] JSON 생성 실패: {e}")

    if errors:
        print(f"\n경고: {len(errors)}개 오류 발생")
        for err in errors:
            print(f"  - {err}")
    else:
        print("수집 완료: 오류 없음")


def start_scheduler():
    """스케줄러 시작 (blocking)"""
    init_db()

    scheduler = BlockingScheduler(timezone="Asia/Seoul")
    scheduler.add_job(
        run_collection,
        trigger=CronTrigger(hour=SCHEDULE_HOUR, minute=SCHEDULE_MINUTE),
        id="daily_collection",
        name="일일 건설정보 수집",
        misfire_grace_time=3600,
    )

    print(f"스케줄러 시작: 매일 {SCHEDULE_HOUR:02d}:{SCHEDULE_MINUTE:02d} KST 수집")
    print("Ctrl+C로 종료")
    print(f"Auth-A 상태: {'설정됨' if PUBLIC_DATA_KEY else '미설정 (CALS만 수집)'}")

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        print("스케줄러 종료")


if __name__ == "__main__":
    # 즉시 1회 실행 후 스케줄러 시작
    init_db()
    run_collection()
    # start_scheduler()  # 주석 해제 시 스케줄러 모드
