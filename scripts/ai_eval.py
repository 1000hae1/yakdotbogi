"""AI 분류 정확도 평가: 규칙에 안 걸린 문장 50개로 모델 비교

사용법:
    python scripts/ai_eval.py make                          # docs/ai_eval_blind.csv 생성 (정답 칸 비움, AI 결과 없음)
    python scripts/ai_eval.py run qwen3.5:2b qwen3.5:4b     # 모델별 분류 → docs/ai_eval_pred.csv
    python scripts/ai_eval.py score                         # 정답을 채운 뒤 정확도 비교

채점 기준: docs/ai_eval.md. 채점할 때는 ai_eval_pred.csv(AI 결과)를 보지 않는다.

- 같은 문장이 여러 약에 반복되므로(1,252문장 중 서로 다른 문장 149개),
  서로 다른 문장 중에서 무작위 50개를 뽑는다. seed 고정.
- make는 docs/ai_eval_blind.csv가 이미 있으면 덮어쓰지 않는다 (채운 정답 보호). --force로만 덮어씀.
"""

import argparse
import csv
import json
import random
import sys
from collections import Counter, defaultdict

from ai_classify import LABELS, classify
from common import ROOT

MATCHES = ROOT / "data" / "cache" / "matches.json"
EVAL_CSV = ROOT / "docs" / "ai_eval_blind.csv"
PRED_CSV = ROOT / "docs" / "ai_eval_pred.csv"
N, SEED = 50, 20261206


def hit_terms(s: dict) -> list[str]:
    terms = [h["term"] for h in s["disease_hits"]] + [h["term"] for h in s["condition_hits"]]
    return list(dict.fromkeys(terms))


def cmd_make(force: bool) -> None:
    if EVAL_CSV.exists() and not force:
        sys.exit(f"{EVAL_CSV.relative_to(ROOT)}가 이미 있습니다 (정답 보호). 다시 만들려면 --force")
    uniq = {}
    count = Counter()
    for r in json.loads(MATCHES.read_text(encoding="utf-8")):
        for s in r["sentences"]:
            if s["severity"] is None:
                count[s["text"]] += 1
                uniq.setdefault(s["text"], (r["item_name"], s["section"], hit_terms(s)))
    print(f"규칙 미분류 문장 {sum(count.values())}개, 서로 다른 문장 {len(uniq)}개 → {N}개 추출")
    picked = random.Random(SEED).sample(sorted(uniq), N)
    EVAL_CSV.parent.mkdir(exist_ok=True)
    with EVAL_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "정답", "걸린 단어", "문장", "같은 문장 약 수", "예시 약", "칸"])
        for i, text in enumerate(picked, 1):
            name, sec, terms = uniq[text]
            w.writerow([i, "", ", ".join(terms), text, count[text], name, sec])
    print(f"{EVAL_CSV.relative_to(ROOT)}: '정답' 칸에 {'/'.join(LABELS)} 중 하나를 채워 주세요")


def read_eval() -> list[dict]:
    with EVAL_CSV.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def cmd_run(models: list[str]) -> None:
    rows = read_eval()
    preds = {}
    if PRED_CSV.exists():
        with PRED_CSV.open(encoding="utf-8-sig", newline="") as f:
            for p in csv.DictReader(f):
                preds[(p["id"], p["model"])] = p
    for m in models:
        secs, fails = [], 0
        for r in rows:
            res = classify(r["문장"], r["걸린 단어"].split(", "), m)
            secs.append(res["sec"])
            fails += res["label"] is None
            preds[(r["id"], m)] = {"id": r["id"], "model": m, "label": res["label"] or "분류실패",
                                   "tries": res["tries"], "sec": res["sec"], "raw": res["raw"]}
            print(f"  [{m}] {r['id']:>2}: {res['label']}  ({res['sec']}s)", flush=True)
        print(f"{m}: {len(rows)}개, 평균 {sum(secs) / len(secs):.2f}s, 분류 실패 {fails}개")
    with PRED_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["id", "model", "label", "tries", "sec", "raw"])
        w.writeheader()
        for k in sorted(preds, key=lambda k: (k[1], int(k[0]))):
            w.writerow(preds[k])
    print(f"{PRED_CSV.relative_to(ROOT)} 저장")


def cmd_score() -> None:
    gold = {r["id"]: r["정답"].strip() for r in read_eval()}
    missing = [i for i, g in gold.items() if g not in LABELS]
    if missing:
        sys.exit(f"정답이 비었거나 {LABELS} 밖인 행: {', '.join(missing)}")
    by_model = defaultdict(dict)
    sec = defaultdict(list)
    with PRED_CSV.open(encoding="utf-8-sig", newline="") as f:
        for p in csv.DictReader(f):
            by_model[p["model"]][p["id"]] = p["label"]
            sec[p["model"]].append(float(p["sec"]))
    print(f"정답 분포: {dict(Counter(gold.values()))}\n")
    for m, pred in by_model.items():
        ok = sum(pred.get(i) == g for i, g in gold.items())
        # 가장 위험한 오류: 정답이 금지인데 금지가 아니라고 한 것
        miss_forbid = sum(g == "금지" and pred.get(i) != "금지" for i, g in gold.items())
        to_unrel = sum(g != "무관" and pred.get(i) == "무관" for i, g in gold.items())
        print(f"## {m}")
        n_forbid = sum(g == "금지" for g in gold.values())
        hit_forbid = sum(g == "금지" and pred.get(i) == "금지" for i, g in gold.items())
        print(f"  전체 정확도 {ok}/{len(gold)} = {ok / len(gold):.0%}   평균 {sum(sec[m]) / len(sec[m]):.2f}s/문장")
        if n_forbid:
            print(f"  정답이 금지인 문장 중 AI도 금지: {hit_forbid}/{n_forbid} = {hit_forbid / n_forbid:.0%}")
        print(f"  금지를 놓침 {miss_forbid}건, 금지·상의를 무관으로 {to_unrel}건")
        print("  혼동표 (행=정답, 열=모델)")
        cols = LABELS + ["분류실패"]
        print("        " + "  ".join(f"{c:>4}" for c in cols))
        for g in LABELS:
            cnt = Counter(pred.get(i) for i, x in gold.items() if x == g)
            print(f"   {g:>3}  " + "  ".join(f"{cnt[c]:>4}" for c in cols))
        wrong = [i for i, g in gold.items() if pred.get(i) != g]
        print(f"  틀린 id: {', '.join(wrong) or '없음'}\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    mk = sub.add_parser("make")
    mk.add_argument("--force", action="store_true")
    rn = sub.add_parser("run")
    rn.add_argument("models", nargs="+")
    sub.add_parser("score")
    a = ap.parse_args()
    if a.cmd == "make":
        cmd_make(a.force)
    elif a.cmd == "run":
        cmd_run(a.models)
    else:
        cmd_score()


if __name__ == "__main__":
    main()
