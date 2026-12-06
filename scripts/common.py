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


# 실제 HTML 태그 이름만 지운다. '청소율 < 10mL/min' 같은 부등호는 태그가 아니므로 남긴다.
# (예전 정규식 <[^>]+> 는 '<' 뒤 문장을 '>'가 나올 때까지 통째로 지울 수 있었다)
_TAG_NAMES = r"p|br|div|span|b|i|u|em|strong|font|sup|sub|li|ul|ol|table|tbody|thead|tr|td|th|h[1-6]"
_BLOCK_TAG = re.compile(rf"</?(?:p|br|div|li|tr|h[1-6])\b[^<>]*>", re.IGNORECASE)
_INLINE_TAG = re.compile(rf"</?(?:{_TAG_NAMES})\b[^<>]*>", re.IGNORECASE)


def strip_html(s: str) -> str:
    """블록 태그(p, br, div …)는 줄바꿈으로, 나머지 태그는 공백으로 바꾼다."""
    s = _BLOCK_TAG.sub("\n", s or "")
    return _INLINE_TAG.sub(" ", s)


def is_truncated(sent: str) -> bool:
    """괄호가 열린 채 마침표 없이 끝난 문장 = 원본에서 잘린 문장.
    예: '신부전 환자(크레아티닌 청소율' (공공데이터 원본에서 '< 10mL/min)…' 이후가 빠짐. docs/data_issues.md)"""
    return sent.count("(") > sent.count(")") and not sent.endswith((".", ")"))


# 문장 끝 꼴(…다. …시오. …요. …것. …니.) 뒤의 마침표에서만 자른다.
# '발열.발진이나 … 상의하십시오.', '영.유아', '심장.순환기계', '지도.감독'처럼 낱말 사이에
# 찍힌 마침표에서 자르면 뒤의 '상의하십시오'가 떨어져 나가 경고를 놓친다.
# '상의할 것.)'처럼 바로 뒤에 닫는 괄호가 오면 자르지 않는다.
_SENT_END = re.compile(r"(?<=[다오요것니음함임됨]\.)(?![)\]])\s*(?=\S)")


# 줄바꿈 하나가 문장 중간에 들어간 원본이 있다: '…유전적인 문제가 있는 환자\n는 이 약을 복용하지 마십시오.'
# 줄바꿈 하나는 앞이 문장 끝 꼴(…다/…오/…요 등, 마침표가 없어도)이면 문장 경계로 두고, 아니면 이어 붙인다.
# 빈 줄(줄바꿈 두 개 이상)은 항상 문장 경계다.
_MID_NEWLINE = re.compile(r"(?<=[^\s다오요것니음함임됨.)\]:])\n(?!\n)")


def join_broken_lines(text: str) -> str:
    text = re.sub(r"[ \t\u00a0]+\n", "\n", text)   # 줄 끝 공백 제거
    return _MID_NEWLINE.sub("", text)


def split_sentences(text: str) -> list[str]:
    """줄바꿈과 문장 끝 꼴 마침표 뒤에서 자른다. (0.5 같은 숫자 마침표는 자르지 않음)"""
    out = []
    for line in join_broken_lines(strip_html(text)).split("\n"):
        for s in _SENT_END.split(line):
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
