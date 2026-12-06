"""site/data.json 생성 (화면이 읽는 유일한 데이터)

사용법:
    python scripts/build.py

- 수집이 덜 된 상태(빠진 페이지, 건수 불일치)면 만들지 않고 멈춘다.
- 사용자에게 필요한 필드만 넣는다. API 키·원본 전체 글은 넣지 않는다.
- 같은 문장이 여러 약에 반복되므로 문장 글은 texts 표에 한 번만 넣고 번호로 가리킨다.
- AI 분류가 아직 없는 문장(severity=None)은 "unknown"으로 둔다.
  화면 문구: "설명서에 언급이 있어요. 원문을 확인하세요" (사람 검수 결과가 나오면 교체)
"""

import json
import math
import sys

from common import CONDITIONS_PATH, DISEASES_PATH, ROOT, load_drugs, load_json

PAGE_DIR = ROOT / "data" / "cache" / "pages"
MATCHES = ROOT / "data" / "cache" / "matches.json"
OUT = ROOT / "site" / "data.json"
NUM_OF_ROWS = 100
NEDRUG_URL = "https://nedrug.mfds.go.kr/pbp/CCBBB01/getItemDetail?itemSeq={itemSeq}"
SEVERITIES = {"forbid", "consult", "forbid_or_consult"}


def fail(msg: str) -> None:
    sys.exit(f"[build 중단] {msg}\nsite/data.json을 만들지 않았습니다.")


def check_collection() -> int:
    """페이지가 하나도 빠지지 않았는지 확인. 전체 약 수(totalCount) 반환"""
    first = PAGE_DIR / "page_0001.json"
    if not first.exists():
        fail("data/cache/pages/page_0001.json이 없습니다. collect.py를 먼저 실행하세요.")
    total = int(json.loads(first.read_text(encoding="utf-8"))["body"]["totalCount"])
    pages = math.ceil(total / NUM_OF_ROWS)
    missing, short, n_items = [], [], 0
    for p in range(1, pages + 1):
        f = PAGE_DIR / f"page_{p:04d}.json"
        if not f.exists():
            missing.append(p)
            continue
        items = json.loads(f.read_text(encoding="utf-8"))["body"].get("items") or []
        if isinstance(items, dict):
            items = items.get("item") or []
        expect = NUM_OF_ROWS if p < pages else total - NUM_OF_ROWS * (pages - 1)
        if len(items) != expect:
            short.append(f"{p}({len(items)}/{expect})")
        n_items += len(items)
    if missing:
        fail(f"빠진 페이지: {missing}. collect.py를 다시 실행하세요.")
    if short:
        fail(f"건수가 모자란 페이지: {short}. collect.py --refresh 로 다시 받으세요.")
    if n_items != total:
        fail(f"페이지 합계 {n_items}건 ≠ totalCount {total}건")
    print(f"수집 확인: {pages}페이지, {total}건 (빠진 페이지 없음)")
    return total


def main() -> None:
    check_collection()
    if not MATCHES.exists():
        fail("data/cache/matches.json이 없습니다. match.py를 먼저 실행하세요.")

    drugs_db = {d["item_seq"] for d in load_drugs()}
    matches = json.loads(MATCHES.read_text(encoding="utf-8"))
    if {m["item_seq"] for m in matches} != drugs_db:
        fail("matches.json과 drugs.sqlite의 약 목록이 다릅니다. match.py를 다시 실행하세요.")

    diseases = load_json(DISEASES_PATH)
    conds = load_json(CONDITIONS_PATH)

    texts, text_idx = [], {}
    drugs_out = []
    n_unknown = 0
    for m in matches:
        sents = []
        for s in m["sentences"]:
            t = s["text"]
            if t not in text_idx:
                text_idx[t] = len(texts)
                texts.append(t)
            sv = s["severity"] if s["severity"] in SEVERITIES else "unknown"
            n_unknown += sv == "unknown"
            rec = {
                "t": text_idx[t],
                "sec": s["section"],
                "sv": sv,
                # [질환 id, match_type, 시작, 끝, (문구)]
                "d": [[h["disease_id"], h["match_type"], h["start"], h["end"]]
                      + ([h["message"]] if h.get("message") else [])
                      for h in s["disease_hits"]],
                # [상태 id, 시작, 끝]
                "c": [[h["cond_id"], h["start"], h["end"]] for h in s["condition_hits"]],
            }
            if s.get("truncated"):
                rec["tr"] = 1
            sents.append(rec)
        drugs_out.append({
            "seq": m["item_seq"],
            "name": m["item_name"],
            "entp": m["entp_name"],
            "info": 1 if m["has_info"] else 0,
            "s": sents,
        })

    out = {
        "source_label": diseases["source_label"],
        "detail_url": NEDRUG_URL,   # {itemSeq}를 품목기준코드로 바꿔 쓴다
        "diseases": [{"id": d["id"], "name": d["name_ko"], "v": d["vcodes"], "kcd": d["kcd"],
                      "type": d["type"]} for d in diseases["diseases"]],
        "conditions": [{"id": c["id"], "label": c["label"]} for c in conds["conditions"]],
        "texts": texts,
        "drugs": drugs_out,
    }
    OUT.parent.mkdir(exist_ok=True)
    raw = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    OUT.write_text(raw, encoding="utf-8")

    import gzip
    size = OUT.stat().st_size
    gz = len(gzip.compress(raw.encode("utf-8")))
    print(f"{OUT.relative_to(ROOT)}: {size / 1024 / 1024:.2f} MB (gzip {gz / 1024:.0f} KB)")
    print(f"  약 {len(drugs_out)}개, 문장 {sum(len(d['s']) for d in drugs_out)}개 (서로 다른 글 {len(texts)}개)")
    print(f"  질환 {len(out['diseases'])}개, 상태 {len(out['conditions'])}개, AI 분류 대기(unknown) {n_unknown}문장")


if __name__ == "__main__":
    main()
