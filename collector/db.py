"""SQLite 스키마 초기화 및 CRUD 헬퍼"""
import sqlite3
import os
from .config import DB_PATH


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    c = conn.cursor()

    # 공사현장 (CALS + 건축HUB 통합)
    c.execute("""
    CREATE TABLE IF NOT EXISTS sites (
        id             TEXT PRIMARY KEY,   -- 고유키: 출처_원본ID
        source         TEXT NOT NULL,      -- cals | arch_pms | narainfor | kiscon
        site_name      TEXT NOT NULL,
        address        TEXT,
        sido           TEXT,
        sigungu        TEXT,
        contractor     TEXT,               -- 시공사
        client         TEXT,               -- 발주처
        contract_amt   REAL,               -- 계약금액 (억원)
        start_date     TEXT,               -- 착공일 YYYY-MM-DD
        end_date_plan  TEXT,               -- 준공예정일 YYYY-MM-DD
        end_date_real  TEXT,               -- 실준공일
        status         TEXT,               -- ACTIVE | LIKELY_ACTIVE | COMPLETED | PENDING
        site_type      TEXT,               -- APT | 공공 | 상업 | 도로 | 기타
        floor_area     REAL,               -- 연면적(㎡)
        units          INTEGER,            -- 세대수 (APT 전용)
        raw_json       TEXT,               -- 원본 JSON
        collected_at   TEXT NOT NULL,
        updated_at     TEXT NOT NULL
    )""")

    # 입찰공고 (나라장터)
    c.execute("""
    CREATE TABLE IF NOT EXISTS bids (
        bid_no         TEXT PRIMARY KEY,
        site_id        TEXT REFERENCES sites(id),
        bid_name       TEXT NOT NULL,
        client         TEXT,
        bid_amt        REAL,               -- 추정가격 (억원)
        open_date      TEXT,               -- 입찰공고일
        close_date     TEXT,               -- 마감일
        bid_type       TEXT,               -- 공사 | 용역 | 물품
        sido           TEXT,
        raw_json       TEXT,
        collected_at   TEXT NOT NULL
    )""")

    # 청약공고 (청약홈)
    c.execute("""
    CREATE TABLE IF NOT EXISTS subscriptions (
        sub_no         TEXT PRIMARY KEY,
        site_id        TEXT REFERENCES sites(id),
        project_name   TEXT NOT NULL,
        region         TEXT,
        units          INTEGER,
        sub_start_date TEXT,
        sub_end_date   TEXT,
        move_in_date   TEXT,               -- 입주예정월
        status         TEXT,               -- 모집중 | 예정 | 완료
        raw_json       TEXT,
        collected_at   TEXT NOT NULL
    )""")

    # 업체 정보 (CALS)
    c.execute("""
    CREATE TABLE IF NOT EXISTS companies (
        brn            TEXT PRIMARY KEY,   -- 사업자번호
        company_name   TEXT NOT NULL,
        rep_name       TEXT,
        recent_cwk     TEXT,               -- 최근 공사명
        collected_at   TEXT NOT NULL
    )""")

    # 수집 로그
    c.execute("""
    CREATE TABLE IF NOT EXISTS collect_log (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        source         TEXT NOT NULL,
        run_at         TEXT NOT NULL,
        records_added  INTEGER DEFAULT 0,
        records_updated INTEGER DEFAULT 0,
        error_msg      TEXT,
        duration_sec   REAL
    )""")

    conn.commit()
    conn.close()
    print(f"DB 초기화 완료: {DB_PATH}")


def upsert_site(site: dict):
    conn = get_conn()
    c = conn.cursor()
    c.execute("""
    INSERT INTO sites (id,source,site_name,address,sido,sigungu,contractor,client,
                       contract_amt,start_date,end_date_plan,end_date_real,status,
                       site_type,floor_area,units,raw_json,collected_at,updated_at)
    VALUES (:id,:source,:site_name,:address,:sido,:sigungu,:contractor,:client,
            :contract_amt,:start_date,:end_date_plan,:end_date_real,:status,
            :site_type,:floor_area,:units,:raw_json,:collected_at,:updated_at)
    ON CONFLICT(id) DO UPDATE SET
        status       = excluded.status,
        contractor   = excluded.contractor,
        end_date_plan = excluded.end_date_plan,
        end_date_real = excluded.end_date_real,
        raw_json     = excluded.raw_json,
        updated_at   = excluded.updated_at
    """, site)
    conn.commit()
    conn.close()


def upsert_bid(bid: dict):
    conn = get_conn()
    c = conn.cursor()
    c.execute("""
    INSERT INTO bids (bid_no,site_id,bid_name,client,bid_amt,open_date,close_date,
                      bid_type,sido,raw_json,collected_at)
    VALUES (:bid_no,:site_id,:bid_name,:client,:bid_amt,:open_date,:close_date,
            :bid_type,:sido,:raw_json,:collected_at)
    ON CONFLICT(bid_no) DO UPDATE SET
        site_id    = excluded.site_id,
        bid_amt    = excluded.bid_amt,
        close_date = excluded.close_date
    """, bid)
    conn.commit()
    conn.close()


def upsert_subscription(sub: dict):
    conn = get_conn()
    c = conn.cursor()
    c.execute("""
    INSERT INTO subscriptions (sub_no,site_id,project_name,region,units,sub_start_date,
                                sub_end_date,move_in_date,status,raw_json,collected_at)
    VALUES (:sub_no,:site_id,:project_name,:region,:units,:sub_start_date,
            :sub_end_date,:move_in_date,:status,:raw_json,:collected_at)
    ON CONFLICT(sub_no) DO UPDATE SET
        status         = excluded.status,
        sub_end_date   = excluded.sub_end_date,
        move_in_date   = excluded.move_in_date
    """, sub)
    conn.commit()
    conn.close()


def log_run(source: str, added: int, updated: int, error: str = None, duration: float = 0):
    from datetime import datetime
    conn = get_conn()
    conn.execute("""
    INSERT INTO collect_log (source,run_at,records_added,records_updated,error_msg,duration_sec)
    VALUES (?,?,?,?,?,?)
    """, (source, datetime.now().isoformat(), added, updated, error, duration))
    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_db()
