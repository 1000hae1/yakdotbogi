# 약돋보기 (yakdotbogi)

산정특례 환자가 내 질환과 몸 상태를 고르면, 일반의약품 설명서 속 주의 문장에
밑줄을 쳐서 원문 그대로 보여 주는 검색 도구. (MVP, 3시간)

## 실행 환경
- 맥(애플 실리콘), conda 환경 `yakdotbogi` (Python 3.11)
- `python3`는 시스템 3.9를 가리키므로 쓰지 말 것. 반드시 `python`, `python -m pip` 사용
- 로컬 AI: Ollama, 모델 `qwen3.5:4b` (http://localhost:11434), 호출 시 `"think": false`
  (2b는 분류 정확도가 낮아 쓰지 않음. docs/ai_eval.md, docs/ai_test.md)

## 구조: 서버 없는 정적 사이트
```
yakdotbogi/
├── .env              # DATA_GO_KR_KEY (Decoding 키). 절대 커밋 금지
├── .gitignore        # .env, data/cache/ 포함
├── CLAUDE.md
├── data/
│   ├── raw/          # 희귀질환 대상질환 목록 원본
│   ├── cache/        # API 수집 결과 (커밋 안 함)
│   ├── conditions.json   # 몸 상태 9개 + 표현 사전
│   ├── diseases.json     # 희귀질환 목록 (diseases.py 결과)
│   └── aliases.json      # 검수 승인된 질환명 철자 변형
├── docs/
│   ├── alias_review.md   # alias 후보 검수 기록 (승인/거절 + 이유)
│   ├── data_issues.md    # 공공데이터 원본 문제와 처리 방법
│   ├── ai_eval.md        # AI 분류 채점 기준과 결과 (ai_eval_blind.csv, ai_eval_pred.csv)
│   ├── ai_test.md        # AI 쉬운 말 요약 테스트 기록 (요약을 템플릿으로 바꾼 근거)
│   └── manual_labels.csv # 규칙에 안 걸린 문장의 사람 분류 (서비스에 쓰는 값)
├── scripts/          # 내 PC에서만 실행
│   ├── collect.py    # e약은요 전체 수집 → SQLite
│   ├── diseases.py   # 희귀질환 목록 → diseases.json
│   ├── common.py     # 공통 함수 (문장 분리, 질환명 형태 등)
│   ├── alias_candidates.py  # 질환명과 비슷한 설명서 표현 → 검수용 후보 (자동 추가 안 함)
│   ├── match.py      # 문장 분리 + 질환명/상태 매칭 + 금지/상의 분류
│   ├── ai_classify.py   # Ollama 금지/상의/무관 분류 함수 (think=false)
│   ├── ai_eval.py    # AI 분류 모델 비교 (표본 50개)
│   ├── summarize.py  # 새로 생긴 규칙 미분류 문장을 4b로 1차 분류 → 사람 확인용 후보 (서비스에 직접 안 씀)
│   └── build.py      # site/data.json 생성 (빠진 페이지가 있으면 만들지 않고 멈춤)
├── tests/            # python -m unittest discover -s tests
└── site/             # GitHub Pages로 배포
    ├── index.html
    ├── app.js
    ├── style.css
    └── data.json
```

## 데이터
- e약은요 API: `http://apis.data.go.kr/1471000/DrbEasyDrugInfoService/getDrbEasyDrugList`
  - 파라미터: serviceKey, pageNo, numOfRows(최대 100), type=json
  - 사용할 필드: itemSeq, itemName, entpName, atpnWarnQesitm(경고), atpnQesitm(주의사항)
  - intrcQesitm(상호작용), seQesitm(부작용)은 매칭에 쓰지 않는다
  - 호출 사이 짧게 쉬고, 실패 시 재시도. 수집 결과는 data/cache/에 저장해 재실행 시 재사용
- 희귀질환 목록: KCD코드, 국문/영문 질환명, 산정특례코드(V코드). 화면에 "2026년 목록 기준" 표시

## 매칭 규칙
- 경고·주의사항 칸만 문장 단위로 나눠서 검사
- 🔴 선택한 질환명(국문)이 문장에 있음 (띄어쓰기 무시)
- 질환명은 자동으로 빼지 않고 match_type으로 걸린 방식을 표시한다 (놓친 경고가 더 위험)
  - exact → 🔴 / contains(더 긴 단어 안) → 🟠 "관련 표현이 있어요"
  - treatment("OO 치료제") → 🟠 "이 질환 치료제와 관련된 주의예요"
  - excluded("(OO 제외)") → 🟠 "설명서에 언급이 있어요. 원문을 확인하세요"
- 철자 변형은 data/aliases.json(사람이 검수한 것)만 사용. 후보를 자동으로 추가하지 않는다
  - alias의 match_type이 있으면 🔴 대신 그 값(예: 루푸스 단독 → 🟠)
  - alias의 message가 있으면 기본 문구 대신 그 문구 (예: 유당 → "약에 든 유당(젖당) 관련 경고예요. 원문을 확인하세요")
- 🟠 체크한 상태의 terms 중 하나가 있고 exclude에 걸리지 않음
  (자동 제외는 exclude처럼 뜻이 완전히 다른 경우만. 예: 키 '신장')
- ⚪ 언급 없음 (경고·주의사항 원문은 있지만 걸린 문장이 없음)
- ❔ 정보 없음: 경고·주의사항 칸이 둘 다 비어 있는 약. ⚪와 반드시 구분한다
- 금지/상의 분류는 conditions.json의 severity_rules 규칙 먼저. 규칙에 안 걸린 문장은 사람이 분류한
  docs/manual_labels.csv 값을 쓴다 (AI 결과를 서비스에 직접 쓰지 않음)
  - manual_labels의 무관 → severity "unrelated", 화면 문구 "설명서에 언급이 있어요. 원문을 확인하세요"
  - 분류가 빈 문장은 "unknown"(확인 필요)
  - 사람 분류 기준 (docs/ai_eval.md 채점 기준과 같음)
    - 금지: 먹거나 쓰면 안 된다고 적힘 / 상의: 먹기 전·중에 상의하거나 주의하라고 적힘 /
      무관: 먹을지 말지 판단과 직접 관련 없는 참고 정보. 애매하면 무관 < 상의 < 금지
    - 금지는 문장에 먹지/쓰지(투여하지) 말라, 피하라는 표현이 실제로 있을 때만.
      위험 설명("…이 나타날 수 있습니다")이나 확인 요구("…아님을 확인하십시오")는 상의.
      (화면에서 금지는 "이 약을 쓰지 말라고 되어 있어요"로 나오므로 문장에 그 말이 있어야 한다)
    - 경고 칸(atpnWarnQesitm) 문장은 무관이 될 수 없다. 사람 분류가 무관이면 build.py가 상의로 올린다
    - 요검사 방해 문장("…요검사 시 혈당의 검출을 방해할 수 있습니다")은 무관으로 통일
    - manual_labels.csv의 '문장' 칸은 고치지 않는다 (문장 글이 그대로 같아야 분류가 적용됨)
- 걸린 단어는 화면에서 강조 표시
- 원본에서 잘린 문장(괄호가 열린 채 끝남, docs/data_issues.md)은 truncated: true,
  severity "forbid_or_consult"로 고정하고 AI 분류 대상에서 뺀다
  - 화면 문구: "원문이 잘려 있어요. 먹지 말라는 내용일 수도 있어요. 아래 링크에서 전체 설명서를 확인하세요."
  - 화면 강조는 상의보다 눈에 띄게, 금지와 같은 수준
  - 이지드럭 링크: https://nedrug.mfds.go.kr/pbp/CCBBB01/getItemDetail?itemSeq={itemSeq} (약마다 detail_url)
- 고른 질환이 "(OO 제외)" 문맥으로만 걸린 문장은 화면에서 금지/상의 문구 대신
  "설명서에 언급이 있어요. 원문을 확인하세요"로 보여 준다 (금지 문장이 거꾸로 읽히지 않게)
- 사람 분류 전 문장(severity unknown)은 "설명서에 언급이 있어요. 원문을 확인하세요" (분류 후 교체)
- 문장 나누기: 빈 줄과 문장 끝 꼴(…다./…오./…요. 등) 마침표에서만 자른다. 줄바꿈 하나는 앞이 문장 끝 꼴일 때만 경계,
  아니면 이어 붙인다 ('…있는 환자\n는 이 약을 복용하지 마십시오.'). tests/test_common.py
- HTML 태그는 실제 태그 이름(p, br, div, span 등)만 지운다. '<' 부등호 뒤 문장을 지우면 안 된다 (tests/)

## 한 줄 요약 (템플릿, AI 사용 안 함)
- 2B 모델이 "신장애"를 다른 질환으로 오해하고 요약에서 질환명을 빠뜨려서, 요약은 템플릿으로 만든다
- 형식: `[걸린 질환명 또는 상태 label] → [분류별 문구]`
  - 금지: "이 약을 쓰지 말라고 되어 있어요. 의사·약사에게 확인하세요"
  - 상의: "복용 전에 의사·약사와 상의하세요"
  - 무관/분류 실패: "설명서에 언급이 있어요. 원문을 확인하세요"
  - 예: "🟠 신장 기능 저하 → 복용 전에 의사·약사와 상의하세요"
- 한 문장에 여러 개가 걸리면 이름을 쉼표로 이어 한 줄로 만든다. 🔴(질환명)를 앞에 둔다
- 화면에서 요약 옆에 "자동 요약 · 원문을 꼭 확인하세요" 표시

## 분류 순서와 AI 사용 규칙
1. severity_rules(규칙)로 금지/상의
2. 규칙에 안 걸린 문장은 **사람이 분류한 값**(docs/manual_labels.csv)을 서비스에 쓴다
   - 2026-12-06 기준 서로 다른 문장 113개 (약 개수 많은 순). 재분류 기록: docs/label_review.md
3. AI(qwen3.5:4b)는 **새 문장이 생겼을 때 1차 분류하는 보조**로만 쓴다
   - 데이터를 다시 수집해 manual_labels.csv에 없는 문장이 생기면 summarize.py가 4b로 1차 분류해
     후보로 내놓고, 사람이 확인한 뒤에만 manual_labels.csv에 넣는다. AI 결과를 그대로 서비스에 쓰지 않는다
   - 3차 채점: 4b 68% / 금지 87%, 2b 48% / 35%. 금지 원칙 적용 후 4차 채점: 4b 40% / 91%, 2b 64% / 55%
     (4b가 위험 설명을 금지로 올림). 지시문에 금지 원칙을 넣고 다시 채점한 뒤 모델을 다시 정한다. docs/ai_eval.md
- AI는 요약·문장 생성을 하지 않는다 (docs/ai_test.md). 웹에서는 AI를 호출하지 않는다
- Ollama 호출은 `"think": false`, 출력은 JSON 형식으로 강제
- 파싱 실패 시 1회 재시도, 그래도 실패하면 "분류 실패"로 두고 사람이 분류

## 화면 (index.html 한 장)
1. 산정특례 질환 선택: V코드/질환명/KCD코드 자동완성, 여러 개 선택 가능
2. 상태 체크박스 9개 (conditions.json에서 읽음)
3. 약 이름 검색 또는 "주의할 약 전체 보기"
4. 결과: 약 이름, 업체명, 🔴/🟠/⚪/❔, 원문 문장(강조), 한 줄 요약(템플릿)
5. 결과 아래 "약사에게 보여 줄 질문 카드" (템플릿으로 생성, AI 사용 안 함):
   "저는 [질환명] (산정특례 [V코드]) 환자입니다. [약 이름]을 복용하려고 하는데,
    제 질환이나 복용 중인 약과 문제가 없을까요?"
6. 하단 고정 문구: "이 서비스는 의료 판단을 대신하지 않습니다. 복용 전 의사·약사와 상담하세요."

## 절대 하지 말 것
- "안전", "괜찮음", 초록색, ✅ 표시 사용 금지. ⚪ 문구는
  "설명서에 언급이 없어요. 안전하다는 뜻은 아니에요. 의사·약사에게 확인하세요."
  ❔ 문구는 "이 약은 공공데이터에 주의사항 정보가 없어요. 제품 설명서나 약사에게 확인하세요."
- API 키를 site/ 안의 어떤 파일에도 넣지 않는다
- 사용자가 고른 값을 URL 쿼리(?)에 넣지 않는다 (필요하면 # 뒤에)
- 분석 도구(Google Analytics 등), 외부 CDN, 외부 폰트 사용 금지. 모든 파일은 저장소 안에
- 선택값을 localStorage에 자동 저장하지 않는다
- 사용자 입력을 어떤 외부 서버나 AI로도 보내지 않는다

## 스택
- scripts: Python, requests, python-dotenv, openpyxl, sqlite3(표준)
- site: Vanilla JS, HTML, CSS (프레임워크·빌드 도구 없음)

## 진행 방식
한 단계 끝날 때마다 멈추고 결과를 보여 준 뒤 확인받기:
collect → diseases → match → summarize → build → 화면
(alias 후보는 alias_candidates.py → 사람 검수 → aliases.json → match 다시 실행)
