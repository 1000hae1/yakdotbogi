"""규칙(severity_rules)에 안 걸린 문장을 Ollama로 금지/상의/무관 분류

ai_eval.py(모델 비교)와 summarize.py(전체 분류)가 같이 쓴다.
- think=false, temperature=0, 출력은 JSON 스키마로 강제
- 파싱 실패 시 1회 재시도, 그래도 실패하면 label=None ("분류 실패")
"""

import json
import time

import requests

OLLAMA_URL = "http://localhost:11434/api/chat"
LABELS = ["금지", "상의", "무관"]

# 기준은 docs/ai_eval.md의 채점 기준과 같게 유지한다
SYSTEM = """너는 일반의약품 설명서의 한 문장을 분류한다.
문장이 '걸린 단어'에 해당하는 사람(그 질환이나 상태가 있는 사람)에게 무엇을 말하는지 하나만 고른다.

- 금지: 먹거나 쓰면 안 된다고 적혀 있다.
- 상의: 먹기 전이나 먹는 중에 의사·약사와 상의하거나 주의하라고 적혀 있다.
- 무관: 먹을지 말지 판단과 직접 관련 없는 참고 정보다.
애매하면 더 조심스러운 쪽을 고른다. (무관보다 상의, 상의보다 금지)

JSON으로만 답한다. 예: {"label": "상의"}"""

SCHEMA = {
    "type": "object",
    "properties": {"label": {"type": "string", "enum": LABELS}},
    "required": ["label"],
}


def classify(sentence: str, terms: list[str], model: str, timeout: int = 120) -> dict:
    """{'label': '금지'|'상의'|'무관'|None, 'raw': 모델 원문, 'tries': 시도 횟수, 'sec': 걸린 시간}"""
    user = f"걸린 단어: {', '.join(terms)}\n문장: {sentence}"
    body = {
        "model": model,
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
        "stream": False,
        "think": False,
        "format": SCHEMA,
        "options": {"temperature": 0},
    }
    raw = ""
    t0 = time.time()
    for tries in (1, 2):
        try:
            r = requests.post(OLLAMA_URL, json=body, timeout=timeout)
            r.raise_for_status()
            raw = r.json().get("message", {}).get("content", "")
            label = json.loads(raw).get("label")
            if label in LABELS:
                return {"label": label, "raw": raw, "tries": tries, "sec": round(time.time() - t0, 2)}
        except (requests.RequestException, ValueError, AttributeError) as e:
            raw = raw or f"ERROR: {e}"
    return {"label": None, "raw": raw, "tries": 2, "sec": round(time.time() - t0, 2)}
