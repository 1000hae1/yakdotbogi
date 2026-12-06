"""질환명과 비슷한 설명서 표현 찾기 → data/cache/alias_candidates.json (검수용)

사용법:
    python scripts/alias_candidates.py

자동으로 aliases에 넣지 않는다. 사람이 보고 맞는 것만 data/aliases.json에 옮긴다.

후보 종류
  spacing  띄어쓰기만 다름          (만성콩팥병 ↔ 만성 콩팥병)
  similar  글자 한두 개가 다름       (홍반루프스 ↔ 홍반루푸스)
  partial  질환명의 일부만 나옴      (루푸스 ↔ 전신홍반루푸스)
"""

import json
import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher

from common import (CONDITIONS_PATH, DISEASES_PATH, ROOT, load_drugs, load_json, name_forms,
                    split_sentences)

OUT = ROOT / "data" / "cache" / "alias_candidates.json"
PARTICLE = re.compile(r"(환자|환아|에서|으로|이나|또는|의|은|는|이|가|을|를|에|과|와|로|및|등|도)$")
MIN_SIMILAR = 0.8
# 질환명 조각으로 쓸 낱말: 질환명 꼴로 끝나는 것만 (수식어 '동반한', '전신성의' 등은 뺌)
DISEASE_LIKE = re.compile(r"(병|증|군|염|종|루푸스|빈혈|결핍)$")
# 혼자서는 질환을 가리키지 않는 일반어
STOP = {"증후군", "결핍증", "결핍", "질환", "장애", "빈혈", "피부염", "신생물", "합병증", "감염증", "관절염"}


def tokens(sent: str) -> list[str]:
    out = []
    for t in re.findall(r"[가-힣]+", sent):
        t = PARTICLE.sub("", t)
        if len(t) >= 3:
            out.append(t)
    return out


def best_window_ratio(token: str, frag: str) -> float:
    """frag 안에서 token과 길이가 비슷한 구간 중 가장 비슷한 정도"""
    best = 0.0
    for L in {len(token), len(token) + 1}:
        if L < 2 or L > len(frag):
            continue
        for i in range(len(frag) - L + 1):
            best = max(best, SequenceMatcher(None, token, frag[i:i + L]).ratio())
    return best


def strip_common_tail(a: str, b: str) -> tuple[str, str]:
    i = 0
    while i < min(len(a), len(b)) and a[-1 - i] == b[-1 - i]:
        i += 1
    return a[:len(a) - i], b[:len(b) - i]


def main() -> None:
    diseases = load_json(DISEASES_PATH)["diseases"]
    drugs = load_drugs()

    # 설명서 문장·낱말 모으기
    sents = []                       # (item_seq, sentence)
    tok_drugs = defaultdict(set)     # 낱말 → 약 item_seq
    tok_example = {}
    for d in drugs:
        for col in ("atpn_warn", "atpn"):
            for s in split_sentences(d[col] or ""):
                sents.append((d["item_seq"], s))
                for t in tokens(s):
                    tok_drugs[t].add(d["item_seq"])
                    tok_example.setdefault(t, s)
    print(f"문장 {len(sents)}개, 서로 다른 낱말 {len(tok_drugs)}개")

    # 상태 terms는 이미 🟠으로 잡히므로 후보에서 뺀다
    cond_terms = {t for c in load_json(CONDITIONS_PATH)["conditions"] for t in c["terms"]}

    # 질환 쪽 조각: 이름 형태 + 질환명 꼴 낱말(3자 이상)
    frags = defaultdict(set)
    for d in diseases:
        for f in name_forms(d["name_ko"]):
            frags[f].add(d["id"])
            for w in f.split():
                w = re.sub(r"[^가-힣A-Za-z0-9]", "", w)
                if len(w) >= 3 and DISEASE_LIKE.search(w) and w not in STOP:
                    frags[w].add(d["id"])
    print(f"질환 조각 {len(frags)}개")

    name_by_id = {d["id"]: d["name_ko"] for d in diseases}
    cands: dict[tuple[str, str], dict] = {}

    def add(kind, text_form, frag, n_drugs, example):
        key = (text_form, frag)
        if key in cands or text_form.replace(" ", "") in STOP or text_form in cond_terms:
            return
        ids = sorted(frags[frag])
        cands[key] = {"kind": kind, "text_form": text_form, "disease_form": frag,
                      "drug_count": n_drugs, "example": example,
                      "diseases": ids, "disease_names": [name_by_id[i] for i in ids][:5]}

    # 1) 띄어쓰기만 다른 것
    for frag in frags:
        bare = frag.replace(" ", "")
        if len(bare) < 4 or not DISEASE_LIKE.search(bare):
            continue
        pat = re.compile(r"\s*".join(map(re.escape, bare)))
        found = Counter()
        ex = {}
        for seq, s in sents:
            for m in pat.finditer(s):
                if m.group() != frag:
                    found[m.group()] += 1
                    ex.setdefault(m.group(), (s, set()))
                    ex[m.group()][1].add(seq)
        for form in found:
            add("spacing", form, frag, len(ex[form][1]), ex[form][0])

    # 2) 비슷한 철자 / 3) 일부만 나옴 — 2글자 묶음 색인으로 먼저 거른다
    def bigrams(s):
        return {s[i:i + 2] for i in range(len(s) - 1)}
    index = defaultdict(set)
    for t in tok_drugs:
        for b in bigrams(t):
            index[b].add(t)

    for frag in frags:
        if " " in frag:
            continue
        fb = bigrams(frag)
        pool = Counter()
        for b in fb:
            for t in index.get(b, ()):
                pool[t] += 1
        for t, shared in pool.items():
            if t == frag or frag in t:      # 같거나 더 긴 단어 안에 포함 → match.py의 exact/contains가 잡음
                continue
            if shared < max(1, len(bigrams(t)) // 2):
                continue
            if t in frag:
                # 질환명의 끝부분만 나온 경우만 (루푸스 ↔ 전신홍반루푸스). 앞부분(포도당 ↔ 포도당신합성)은 잡음
                if frag.endswith(t) and len(frag) - len(t) <= 4:
                    add("partial", t, frag, len(tok_drugs[t]), tok_example[t])
                continue
            if len(t) < 4:
                continue
            # '레이증후군 ↔ 레트증후군'처럼 공통 꼬리(증후군 등)만 같은 경우를 거르려고, 꼬리를 떼고도 비슷해야 함
            #   공통 꼬리가 짧으면(증후군·병 등 일반 꼬리) 앞부분이 거의 같아야 하고,
            #   길면(…판감소증) 앞부분 한 글자 차이(혈수판 ↔ 혈소판)도 후보로 둔다
            t_stem, f_stem = strip_common_tail(t, frag)
            tail_len = len(t) - len(t_stem)
            need = 0.75 if tail_len <= 3 else 0.5
            if len(t_stem) < 2 or SequenceMatcher(None, t_stem, f_stem[-len(t_stem) - 1:]).ratio() < need:
                continue
            r = best_window_ratio(t, frag)
            if r >= MIN_SIMILAR:
                add("similar", t, frag, len(tok_drugs[t]), tok_example[t])

    out = sorted(cands.values(), key=lambda c: (-c["drug_count"], c["kind"]))
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)}: 후보 {len(out)}개 " +
          str(Counter(c["kind"] for c in out)))


if __name__ == "__main__":
    main()
