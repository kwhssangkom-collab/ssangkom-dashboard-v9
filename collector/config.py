"""
API 키 및 공통 설정
Auth-B: CALS LINK (www.calspia.go.kr) - 업체/공사 정보
Auth-A: 공공데이터포털 (apis.data.go.kr) - 입찰/건축허가/청약/KISCON

API 키는 프로젝트 루트의 .env 파일에 설정합니다 (.env.example 참고)
"""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

# CALS LINK API (Auth-B)
CALS_KEY = os.environ.get("CALS_KEY", "")
CALS_BASE = "https://www.calspia.go.kr/io/openapi/cm"

# 공공데이터포털 API (Auth-A)
# https://www.data.go.kr 에서 아래 API 신청 후 .env 에 SERVICE_KEY 입력:
#   - 나라장터 입찰공고 정보서비스 (1230000)
#   - 건축행정정보 건축물 인허가 (1613000/ArchPmsService_v2)
#   - 청약홈 주택공급일정 (B552555)
#   - KISCON 건설공사계약현황 (별도 kiscon.net 신청)
PUBLIC_DATA_KEY = os.environ.get("SERVICE_KEY", "")

# 나라장터 OPEN API
NARAINFOR_BASE = "https://apis.data.go.kr/1230000"

# 건축HUB (세움터) API
ARCH_HUB_BASE = "https://apis.data.go.kr/1613000"

# 청약홈 API
CHEONGYAK_BASE = "https://apis.data.go.kr/B552555"

# KISCON API
KISCON_BASE = "https://www.kiscon.net/OPENAPI"

# SQLite DB 경로
import os
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "ssangkom.db")

# 스케줄러 설정
SCHEDULE_HOUR = 6   # 매일 오전 6시 수집
SCHEDULE_MINUTE = 0

# 수집 범위
TARGET_REGIONS = ["서울", "경기", "인천", "부산", "대구", "대전", "광주", "울산",
                  "세종", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"]

# 건설 규모 기준 (억원)
LARGE_THRESHOLD = 100
MID_THRESHOLD = 30
