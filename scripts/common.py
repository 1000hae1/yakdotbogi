"""match.py와 alias_candidates.py가 같이 쓰는 함수"""

import json
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "cache" / "drugs.sqlite"
DISEASES_PATH = ROOT / "data" / "diseases.json"
CONDITIONS_PATH = ROOT / "data" / "conditions.json"
ALIASES_PATH = ROOT / "data" / "aliases.json"

SECTIONS = [("atpn_warn", "경고"), ("atpn", "주의사항")]


def strip_html(s: str) -> str:
    return re.sub(r"<[^>]+>", " ", s or "")


def split_sentences(text: str) -> list[str]:
    """줄바꿈과 '한글 + 마침표' 뒤에서 자른다. (0.5 같은 숫자 마침표는 자르지 않음)"""
    out = []
    for line in strip_html(text).split("\n"):
        for s in re.split(r"(?<=[가-힣]\.)\s*(?=\S)", line):
            s = re.sub(r"\s+", " ", s).strip()
            if s:
                out.append(s)
    return out


def name_forms(name_ko: str) -> list[str]:
    """질환명에서 설명서에 나올 수 있는 형태를 만든다.
    - 끝의 코드 괄호 제거: '전신홍반루푸스에서의 뇌염(G05.8*)' → '전신홍반루푸스에서의 뇌염'
    - ' 또는 '으로 나열된 이름은 각각: '원발성 파킨슨증 또는 파킨슨병' → 둘 다
      단, 양쪽이 모두 질환명 꼴(병/증/군…으로 끝남)일 때만.
      '기관 또는 계통 침범을 동반한 …'의 '기관'처럼 질환명이 아닌 조각은 만들지 않는다.
    - 끝의 ' NOS' 제거
    """
    base = re.sub(r"\s*\([A-Z][0-9][^)]*\)\s*$", "", name_ko).strip()
    base = re.sub(r"\s+NOS$", "", base)
    forms = [base]
    if " 또는 " in base:
        parts = [p.strip() for p in base.split(" 또는 ")]
        if all(re.search(r"(병|증|군|염|종|결핍|장애|이상)$", p) for p in parts):
            forms += parts
    seen, out = set(), []
    for f in forms:
        if len(f.replace(" ", "")) >= 2 and f not in seen:
            seen.add(f)
            out.append(f)
    return out


def load_drugs() -> list[dict]:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute(
        "SELECT item_seq, item_name, entp_name, atpn_warn, atpn FROM drugs ORDER BY item_seq")]
    con.close()
    return rows


def load_json(path: Path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))
