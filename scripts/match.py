"""문장 분리 + 질환명/상태 매칭 + 금지/상의 규칙 분류 → data/cache/matches.json

사용법:
    python scripts/match.py

원칙: 놓친 경고가 잘못 보여 주는 것보다 위험하다.
- 질환명은 자동으로 빼지 않고 match_type으로 걸린 방식만 표시한다.
    exact     질환명이 그대로 나옴                → 🔴
    contains  더 긴 단어 안에 포함 (고옥살산뇨증)   → 🟠 "관련 표현이 있어요"
    treatment "OO 치료제" 문맥                    → 🟠 "이 질환 치료제와 관련된 주의예요"
    excluded  "(OO 제외)" 문맥                    → 🟠 "설명서에 언급이 있어요. 원문을 확인하세요"
- 자동 제외는 conditions.json의 exclude(뜻이 완전히 다른 경우)만.
- 질환명은 띄어쓰기(공백 문자 전체)를 무시하고 찾는다. (중증 근무력증 = 중증근무력증)
- 철자 차이는 data/aliases.json(사람이 검수한 것)만 쓴다. 검수 기록: docs/alias_review.md
- 금지/상의는 severity_rules로만 분류. 규칙에 안 걸리면 severity=None (summarize.py에서 AI 분류)
- 원본에서 잘린 문장(괄호가 열린 채 끝남)은 truncated=true, severity="forbid_or_consult"로 고정하고
  AI 분류 대상에서 뺀다. 화면은 금지와 같은 수준으로 강조하고 이지드럭 링크를 보여 준다.
"""

import json
import re
from collections import Counter, defaultdict

from common import (ALIASES_PATH, CONDITIONS_PATH, DISEASES_PATH, ROOT, SECTIONS, is_truncated,
                    load_drugs, load_json, name_forms, split_sentences)

OUT = ROOT / "data" / "cache" / "matches.json"
NEDRUG_URL = "https://nedrug.mfds.go.kr/pbp/CCBBB01/getItemDetail?itemSeq={}"

# 질환명 바로 뒤에 붙어도 "그 질환"을 가리키는 말 (조사·환자 등)
SUFFIX_OK = re.compile(
    r"^(환자|환아|의|은|는|이|가|을|를|에|에서|과|와|으로|로|및|등|이나|나|도|만|인|일|또는|\s|$|[^가-힣A-Za-z0-9])")
TREATMENT = re.compile(r"^\s*(의\s*)?(치료제|치료약|치료\s*약물)")
EXCLUDED_AFTER = re.compile(r"^\s*(은|는|을|를|이|가)?\s*제외")

LEVEL = {"exact": "red", "contains": "orange", "treatment": "orange", "excluded": "orange"}


def enclosing_paren(sent: str, s: int, e: int) -> str | None:
    """[s,e)를 감싸는 괄호 안 내용 (없으면 None)"""
    open_i = sent.rfind("(", 0, s)
    if open_i == -1 or ")" in sent[open_i:s]:
        return None
    close_i = sent.find(")", e)
    if close_i == -1:
        return None
    return sent[open_i + 1:close_i]


def classify_disease_hit(sent: str, s: int, e: int) -> tuple[str, int, int]:
    """(match_type, 강조 시작, 강조 끝). contains는 감싸는 단어 전체를 강조"""
    after = sent[e:]
    paren = enclosing_paren(sent, s, e)
    if (paren and "제외" in paren) or EXCLUDED_AFTER.match(after):
        return "excluded", s, e
    if TREATMENT.match(after):
        return "treatment", s, e
    prefix_attached = s > 0 and re.match(r"[가-힣A-Za-z0-9]", sent[s - 1])
    suffix_attached = not SUFFIX_OK.match(after)
    if prefix_attached or suffix_attached:
        ws, we = s, e
        while ws > 0 and re.match(r"[가-힣A-Za-z0-9]", sent[ws - 1]):
            ws -= 1
        while we < len(sent) and re.match(r"[가-힣A-Za-z0-9]", sent[we]):
            we += 1
        return "contains", ws, we
    return "exact", s, e


def nospace(s: str) -> str:
    return re.sub(r"\s+", "", s)


def build_disease_patterns(diseases: list[dict], aliases: list[dict]) -> dict[str, list[tuple]]:
    """띄어쓰기 뺀 찾을 문자열 → [(disease_id, source, 표시용 term, 강제 match_type, 문구)]
    source: name | alias.  강제 match_type이 있으면 exact 대신 그 값을 쓴다 (예: 루푸스 단독 → contains)
    문구(message)가 있으면 화면에서 match_type 기본 문구 대신 쓴다 (예: 유당 관련 경고)"""
    pats: dict[str, list[tuple]] = defaultdict(list)
    for d in diseases:
        for f in name_forms(d["name_ko"]):
            pats[nospace(f)].append((d["id"], "name", f, None, None))
    for a in aliases:
        for did in a["diseases"]:
            pats[nospace(a["term"])].append((did, "alias", a["term"], a.get("match_type"), a.get("message")))
    return pats


def find_all_nospace(sent: str, term_bare: str):
    """띄어쓰기를 무시하고 찾아서 원문 위치 [s, e)로 돌려준다"""
    idx = [i for i, ch in enumerate(sent) if not ch.isspace()]
    bare = "".join(sent[i] for i in idx)
    for bs, be in find_all(bare, term_bare):
        yield idx[bs], idx[be - 1] + 1


def term_variants(terms: list[str]) -> list[str]:
    """상태 표현 + 띄어 쓴 표현의 붙여 쓴 형태 ('신장 장애' → '신장장애'도 찾는다).
    문장의 띄어쓰기를 통째로 지우지는 않는다: '간질 환자'가 '간질환자'가 되어
    간 질환으로 잘못 걸리고 경련(간질)은 exclude '간질환'에 걸려 빠지기 때문."""
    out = []
    for t in terms:
        for v in (t, t.replace(" ", "")):
            if v not in out:
                out.append(v)
    return out


def find_all(text: str, term: str):
    i = text.find(term)
    while i != -1:
        yield i, i + len(term)
        i = text.find(term, i + 1)


def keep_longest(spans: list[dict]) -> list[dict]:
    """같은 대상에서 겹치는 매치는 긴 것만 (예: '신장 질환'과 '신장질환' 같은 중복)
    길이가 같으면 exact를 남긴다 (예: '지중해빈혈증' = alias exact vs '지중해빈혈' contains)"""
    spans = sorted(spans, key=lambda h: (h["start"], -(h["end"] - h["start"]),
                                         h.get("match_type") != "exact"))
    out = []
    for h in spans:
        if out and h["start"] < out[-1]["end"]:
            continue
        out.append(h)
    return out


def main() -> None:
    diseases = load_json(DISEASES_PATH)["diseases"]
    conds = load_json(CONDITIONS_PATH)
    aliases = (load_json(ALIASES_PATH, {"aliases": []}) or {}).get("aliases", [])
    rules = conds["severity_rules"]
    d_pats = build_disease_patterns(diseases, aliases)

    drugs = load_drugs()
    results = []
    stats = Counter()

    for drug in drugs:
        full = (drug["atpn_warn"] or "") + "\n" + (drug["atpn"] or "")
        has_info = bool(full.strip())
        # 약 전체 글에 없는 패턴은 미리 거른다 (속도)
        full_bare = nospace(full)
        terms_here = [t for t in d_pats if t in full_bare]

        hit_sents = []
        for col, sec_label in SECTIONS:
            for sent in split_sentences(drug[col] or ""):
                # 질환명
                d_hits = []
                for term in terms_here:
                    for s, e in find_all_nospace(sent, term):
                        mtype, hs, he = classify_disease_hit(sent, s, e)
                        for did, source, shown, forced, msg in d_pats[term]:
                            mt = forced if (forced and mtype == "exact") else mtype
                            hit = {"disease_id": did, "term": shown, "source": source,
                                   "match_type": mt, "level": LEVEL[mt], "start": hs, "end": he}
                            if msg and mt == forced:
                                hit["message"] = msg
                            d_hits.append(hit)
                # 같은 질환이 겹치는 위치에서 여러 번 걸리면 긴 것 하나만 (예: 이름과 alias '루푸스')
                by_d = defaultdict(list)
                for h in d_hits:
                    by_d[h["disease_id"]].append(h)
                d_hits = [h for hs_ in by_d.values() for h in keep_longest(hs_)]
                # 상태
                c_hits = []
                for c in conds["conditions"]:
                    ex_spans = [sp for x in c["exclude"] for sp in find_all(sent, x)]
                    found = []
                    for t in term_variants(c["terms"]):
                        for s, e in find_all(sent, t):
                            if any(s < xe and xs < e for xs, xe in ex_spans):
                                stats["cond_auto_excluded"] += 1
                                continue
                            found.append({"cond_id": c["id"], "term": t, "level": "orange",
                                          "start": s, "end": e})
                    c_hits += keep_longest(found)

                truncated = is_truncated(sent)
                if truncated:
                    stats["truncated_all"] += 1
                if not d_hits and not c_hits:
                    continue
                # 띄어쓰기 무시하고 비교 ("복용하지마십시오"도 잡히게)
                bare = sent.replace(" ", "")
                if truncated:
                    # 뒤가 잘려 금지인지 상의인지 알 수 없음 → 규칙·AI 대신 고정값
                    severity = "forbid_or_consult"
                elif any(r.replace(" ", "") in bare for r in rules["forbid"]):
                    severity = "forbid"
                elif any(r.replace(" ", "") in bare for r in rules["consult"]):
                    severity = "consult"
                else:
                    severity = None
                stats[f"severity_{severity}"] += 1
                for h in d_hits:
                    stats[f"disease_{h['match_type']}"] += 1
                sent_rec = {"section": sec_label, "text": sent, "severity": severity,
                            "severity_by": ("truncated" if truncated else "rule") if severity else None,
                            "disease_hits": d_hits, "condition_hits": c_hits}
                if truncated:
                    sent_rec["truncated"] = True
                hit_sents.append(sent_rec)

        results.append({"item_seq": drug["item_seq"], "item_name": drug["item_name"],
                        "entp_name": drug["entp_name"], "has_info": has_info,
                        "detail_url": NEDRUG_URL.format(drug["item_seq"]),
                        "sentences": hit_sents})

    OUT.write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)}: 약 {len(results)}개, 걸린 문장 {sum(len(r['sentences']) for r in results)}개")
    print(f"  정보 없음(❔) 약: {sum(not r['has_info'] for r in results)}개")
    print(f"  aliases 사용: {len(aliases)}개")
    for k in sorted(stats):
        print(f"  {k}: {stats[k]}")


if __name__ == "__main__":
    main()
