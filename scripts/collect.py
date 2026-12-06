"""e약은요(의약품개요정보) 전체 수집 → data/cache/drugs.sqlite

사용법:
    python scripts/collect.py              # 전체 페이지 수집
    python scripts/collect.py --pages 1    # 1페이지만 (테스트)
    python scripts/collect.py --refresh    # 캐시 무시하고 다시 받기

- 페이지별 원본 응답은 data/cache/pages/page_0001.json 으로 저장하고,
  재실행 시 있으면 API를 다시 부르지 않는다.
- 사용 필드: itemSeq, itemName, entpName, atpnWarnQesitm, atpnQesitm
"""

import argparse
import json
import math
import os
import sqlite3
import sys
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / "data" / "cache"
PAGE_DIR = CACHE_DIR / "pages"
DB_PATH = CACHE_DIR / "drugs.sqlite"

API_URL = "http://apis.data.go.kr/1471000/DrbEasyDrugInfoService/getDrbEasyDrugList"
NUM_OF_ROWS = 100
SLEEP_SEC = 0.3
MAX_RETRY = 4
TIMEOUT = 20

FIELDS = ["itemSeq", "itemName", "entpName", "atpnWarnQesitm", "atpnQesitm"]


class PageFailed(Exception):
    pass


def get_key() -> str:
    load_dotenv(ROOT / ".env")
    key = os.getenv("DATA_GO_KR_KEY", "").strip()
    if not key:
        sys.exit("DATA_GO_KR_KEY가 .env에 없습니다.")
    return key


def fetch_page(key: str, page_no: int) -> dict:
    """API 1페이지 호출. 실패 시 지수 백오프로 재시도. 키는 로그에 남기지 않는다."""
    params = {
        "serviceKey": key,  # Decoding 키 → requests가 인코딩
        "pageNo": page_no,
        "numOfRows": NUM_OF_ROWS,
        "type": "json",
    }
    last_err = None
    for attempt in range(1, MAX_RETRY + 1):
        try:
            r = requests.get(API_URL, params=params, timeout=TIMEOUT)
            r.raise_for_status()
            try:
                data = r.json()
            except ValueError:
                # 키 오류 등은 XML로 돌아오는 경우가 있음
                raise RuntimeError(f"JSON 아님: {r.text[:200]!r}")
            code = data.get("header", {}).get("resultCode")
            if code != "00":
                raise RuntimeError(f"resultCode={code} {data.get('header', {}).get('resultMsg')}")
            return data
        except (requests.RequestException, RuntimeError) as e:
            # 예외 메시지에 URL(=키)이 섞일 수 있어 가린다
            last_err = str(e).replace(key, "***")
            wait = 2 ** attempt
            print(f"  page {page_no} 실패 ({attempt}/{MAX_RETRY}): {last_err[:150]} → {wait}s 후 재시도")
            time.sleep(wait)
    raise PageFailed(f"page {page_no} 수집 실패: {last_err}")


def load_page(key: str, page_no: int, refresh: bool) -> tuple[dict, bool]:
    """캐시가 있으면 캐시, 없으면 API. (data, from_cache) 반환"""
    path = PAGE_DIR / f"page_{page_no:04d}.json"
    if path.exists() and not refresh:
        return json.loads(path.read_text(encoding="utf-8")), True
    data = fetch_page(key, page_no)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    time.sleep(SLEEP_SEC)
    return data, False


def extract_items(data: dict) -> list[dict]:
    items = data.get("body", {}).get("items") or []
    if isinstance(items, dict):  # 간혹 {"item": [...]} 형태
        items = items.get("item") or []
    if isinstance(items, dict):
        items = [items]
    return items


def init_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS drugs (
            item_seq   TEXT PRIMARY KEY,
            item_name  TEXT,
            entp_name  TEXT,
            atpn_warn  TEXT,   -- atpnWarnQesitm (경고)
            atpn       TEXT    -- atpnQesitm (주의사항)
        )
        """
    )


def save_items(conn: sqlite3.Connection, items: list[dict]) -> None:
    rows = [tuple((it.get(f) or "").strip() if isinstance(it.get(f), str) else (it.get(f) or "")
                  for f in FIELDS) for it in items]
    conn.executemany(
        "INSERT OR REPLACE INTO drugs (item_seq, item_name, entp_name, atpn_warn, atpn) "
        "VALUES (?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=None, help="이만큼만 수집 (기본: 전체)")
    ap.add_argument("--refresh", action="store_true", help="캐시 무시하고 다시 받기")
    args = ap.parse_args()

    PAGE_DIR.mkdir(parents=True, exist_ok=True)
    key = get_key()
    conn = sqlite3.connect(DB_PATH)
    init_db(conn)

    first, cached = load_page(key, 1, args.refresh)
    total = int(first.get("body", {}).get("totalCount", 0))
    total_pages = max(1, math.ceil(total / NUM_OF_ROWS))
    last_page = min(total_pages, args.pages) if args.pages else total_pages
    print(f"전체 {total}건 / {total_pages}페이지 → {last_page}페이지까지 수집")

    items = extract_items(first)
    save_items(conn, items)
    print(f"  page 1: {len(items)}건 {'(캐시)' if cached else ''}")

    failed = []
    for p in range(2, last_page + 1):
        try:
            data, cached = load_page(key, p, args.refresh)
        except PageFailed as e:
            print(f"  {e}")
            failed.append(p)
            continue
        items = extract_items(data)
        save_items(conn, items)
        print(f"  page {p}: {len(items)}건 {'(캐시)' if cached else ''}")

    n = conn.execute("SELECT COUNT(*) FROM drugs").fetchone()[0]
    conn.close()
    print(f"완료: {DB_PATH.relative_to(ROOT)} 에 {n}건")
    if failed:
        print(f"실패한 페이지: {failed} (다시 실행하면 이 페이지만 새로 받음)")
        sys.exit(1)
    print("실패한 페이지: 없음")


if __name__ == "__main__":
    main()
