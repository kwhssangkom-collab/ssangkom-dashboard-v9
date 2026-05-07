"""
쌍곰 건설영업 정보수집 실행 진입점

사용법:
  python run_collector.py           # 1회 즉시 수집 후 종료
  python run_collector.py --schedule  # 매일 06:00 자동 수집 (스케줄러 모드)
  python run_collector.py --init      # DB 초기화만 수행
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from collector.db import init_db
from collector.scheduler import run_collection, start_scheduler


if __name__ == "__main__":
    args = sys.argv[1:]
    init_db()

    if "--init" in args:
        print("DB 초기화 완료")
    elif "--schedule" in args:
        run_collection()   # 시작 시 1회 즉시 실행
        start_scheduler()  # 이후 스케줄러 모드
    else:
        run_collection()
