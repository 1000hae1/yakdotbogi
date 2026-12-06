"""희귀질환 대상질환 목록(xlsx) → data/diseases.json

사용법:
    python scripts/diseases.py

- 원본: data/raw/kdca_rare_diseases_2026.xlsx, 시트 "2026년 대상질환(전체)"
- 시트 아래쪽 "희귀질환 목록 지정에서는 삭제되었으나 의료비는 계속 지원되는 질환" 구간도
  산정특례 대상이므로 포함하고 section="continued"로 표시한다.
- 상병코드 "코드없음"은 빈 목록, "D12.6, M8220/0" 같은 복수 코드는 나눠 담는다.
- 산정특례 기호 "V001,003" 같은 축약은 ["V001", "V003"]으로 펼친다.
"""

import json
import re
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "raw" / "kdca_rare_diseases_2026.xlsx"
OUT = ROOT / "data" / "diseases.json"
SHEET = "2026년 대상질환(전체)"
SOURCE_LABEL = "2026년 목록 기준"

# 시트 열 위치 (0부터, A열은 비어 있음)
C_SEQ, C_KCD, C_KO, C_EN, C_NOTE, C_TYPE, C_VCODE = 1, 2, 3, 4, 6, 12, 13

CONTINUED_MARK = "삭제되었으나"


def clean(v) -> str:
    """셀 값 정리: 줄바꿈·연속 공백을 한 칸으로, 특수 따옴표 정리"""
    if v is None:
        return ""
    s = str(v).replace("´", "'").replace("’", "'")
    return re.sub(r"\s+", " ", s).strip()


def parse_kcd(v) -> list[str]:
    s = clean(v)
    if not s or s == "코드없음":
        return []
    return [c.strip() for c in s.split(",") if c.strip()]


def parse_vcodes(v) -> list[str]:
    """'V001,003' → ['V001', 'V003']"""
    s = clean(v).replace(" ", "")
    out = []
    for part in s.split(","):
        if not part:
            continue
        if re.fullmatch(r"V\d{3}", part):
            out.append(part)
        elif re.fullmatch(r"\d{3}", part) and out:
            out.append("V" + part)
        else:
            raise ValueError(f"알 수 없는 산정특례 기호: {v!r}")
    return out


def main() -> None:
    wb = openpyxl.load_workbook(SRC, read_only=True, data_only=True)
    ws = wb[SHEET]

    diseases = []
    section = "main"
    for row in ws.iter_rows(values_only=True):
        title = clean(row[C_SEQ]) if len(row) > C_SEQ else ""
        if CONTINUED_MARK in title:
            section = "continued"
            continue
        if not isinstance(row[C_SEQ], int):  # 제목·머리글·빈 줄
            continue

        name_ko = clean(row[C_KO])
        vcodes = parse_vcodes(row[C_VCODE])
        if not name_ko or not vcodes:
            raise ValueError(f"필수값 누락: {row}")

        prefix = "m" if section == "main" else "c"
        diseases.append({
            "id": f"{prefix}{row[C_SEQ]:04d}",
            "name_ko": name_ko,
            "name_en": clean(row[C_EN]),
            "kcd": parse_kcd(row[C_KCD]),
            "vcodes": vcodes,
            "type": clean(row[C_TYPE]),      # 희귀 / 극희귀 / 염색체 / 중증난치
            "note": clean(row[C_NOTE]),      # 예: "단, 선천성에 한함"
            "section": section,              # main / continued
        })

    out = {
        "source": SRC.name,
        "source_label": SOURCE_LABEL,
        "count": len(diseases),
        "diseases": diseases,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    n_cont = sum(d["section"] == "continued" for d in diseases)
    print(f"{OUT.relative_to(ROOT)}: {len(diseases)}개 (본 목록 {len(diseases) - n_cont}, 계속 지원 {n_cont})")


if __name__ == "__main__":
    main()
