# 최종 마무리: 이제까지 한 것, 측정, 한계, 다음 방향 (2026-12-02)

사장님 지시(2026-12-02): "모두 머지하자. 마무리짓자. 방향성이 보이지 않는다. 모두 이제껏한거 정리해서 문서화시키고, 머지할거
하고, 이슈 다한것들은 모두 닫고해."

이 문서는 사람·동작·말을 세는 작업 흐름(2026-11-25 Pipeline부터 12-02 박힌 자막까지)을 한 곳에 모읍니다. 숫자는 모두 링크한
측정 문서에서 옮겼고, 이 문서에서 새로 잰 것은 7절의 시간 민감 시험 하나뿐입니다. F1은 따로 말하지 않으면 사장님 정답 v2
(`ground-truth/2026-11-28`)에 대한 **감스트 동작 F1**, 채점기 `gamst.eval.multi_person`입니다. "in-sample"은 같은 클립에서 설정을
고르고 잰 숫자라는 뜻입니다.

## 0. 한 장 요약

- **철학:** AI의 반사신경(Reflexes for AI). 고빈도 신호는 LLM이 프레임마다 보지 않고, 가벼운 모델과 계산이 시간이 찍힌 근거로
  바꾸어 MCP로 넘깁니다. 개념 색인: [concepts.md](concepts.md).
- **만든 것 (모두 Main에 병합):** 누구·무엇·말(who / what / words), 사람 확인(LVFace + PersonViT, CoreML, 위쪽 사람 트랙 레인),
  동작 규칙과 few-shot 예시, 화자별 단어 세기, 실시간과 post(L1/L2, 밀린 구간 다시 읽기), GPU(CUDA), recipe와 `choices`, 규칙 스킬,
  HUD 설정 단계, MCP `compose_recipe`, 박힌 자막 OCR recipe, 정답과 채점(채점 버그 수정 포함).
- **핵심 숫자:** post 관제탑 0.871 / 맨까송 0.710 (in-sample) · 책상 슬램 실시간 16/16 · 화자별 단어 30/33 · 같은 클립에서
  Gemini Live 0.26 / 0.11, Claude Code 0.878 / 0.170, 1시간 비용 GAMST API 0원 vs $7.38 / $19.00 · CoreML로 얼굴·몸 대기
  23–41 → 8–10 ms/프레임 · 박힌 자막 가사 recall 1.00, precision 0.92 (Claude가 만든 기준, in-sample).
- **한계:** 이 MacBook에서 실시간은 화면에 1명일 때만 예산 안. 펀치와 다른 빠른 팔 동작을 규칙으로 못 가름. 짧은 효과 자막을 놓침.
  `_hand_on`은 규칙 스킬로 바꾸지 않음. #377(스포츠)은 멈춤.
- **방향:** 6절의 다섯 가지 중 하나를 사장님이 고르면 됩니다. 추천 순서(사장님의 12-02 한 문장 기준): (1) 에이전트용
  MCP·context 제품으로 좁히기, (2) 동작 규칙의 반례 예시, (3) GPU 실시간, (4) 홍보 조회수로 피드백 고리 닫기, (5) 박힌 자막 →
  AutoRAG를 첫 외부 사용자로.
- **이번 정리:** #393 병합, 끝난 이슈 2개 닫음(#369, #371), 나머지 109개는 주제별로 부록 A에 남김.

## 1. 철학과 개념

GAMST는 고빈도 멀티모달 신호(영상, 소리, 센서)를 LLM·VLM이 하나하나 추론하지 않게 합니다. 가벼운 모델과 물리·수학 계산이 그
신호를 실시간 context로 바꾸고, LLM은 시간이 찍힌 근거(evidence)를 MCP로 받습니다. 구조: 입력 → 사용자가 준 참조(few-shot /
zero-shot) → recipe → 파이프라인 레인 → 누구 → 찾고 세기 → context → MCP → LLM.

- 개념 하나하나의 문단과 문서 링크: [concepts.md](concepts.md)
- 설계: [design-2026-11-27-integrated-perception.md](design-2026-11-27-integrated-perception.md) (결정 50: 철학)

## 2. 만들고 병합한 것

| 기능 | 무엇 | PR | 문서 |
|---|---|---|---|
| 누구·무엇·말 | 사람(누구), 동작(무엇), 말(words)을 따로 정하고 조합. "어떤 사람의 어떤 동작" = 사람 + 동작 (결정 43) | #366, #379 | [design-2026-11-27-integrated-perception.md](design-2026-11-27-integrated-perception.md), [measurements/action-spec-2026-11-28.md](measurements/action-spec-2026-11-28.md) |
| 사람 확인 | 이름 + 사진 few-shot 필수(결정 44, 59). 얼굴 SCRFD + LVFace, 몸 전체 PersonViT, 트랙마다 묶기 | #374, #381 | [person-identity.md](person-identity.md), [measurements/identity-recall-2026-11-28.md](measurements/identity-recall-2026-11-28.md) |
| CoreML | 같은 가중치로 SCRFD·LVFace·PersonViT를 CoreML에서 (코사인 1.0000000) | #388 | [measurements/identity-coreml-2026-11-30.md](measurements/identity-coreml-2026-11-30.md) |
| 위쪽 사람 트랙 레인 | 누구인지를 입력마다 한 레인에서 한 번 정하고 모든 포즈 레인이 물려받음 | #389 | [measurements/upstream-identity-2026-11-30.md](measurements/upstream-identity-2026-11-30.md) |
| 동작 규칙과 few-shot | 글(규칙), 예시 클립, 또는 둘 다. 한 모델(RTMW-l)이 모든 프레임을 셈 (결정 37, 58, 60) | #373, #379 | [compose-recipe.md](compose-recipe.md), [movements/gwanjetap.rule.json](movements/gwanjetap.rule.json), [movements/punch.rule.json](movements/punch.rule.json) |
| 화자별 단어 세기 | 목소리 few-shot으로 그 사람이 말한 단어만 셈. 스트리밍 ASR, 화자 분리, 검증, "uncertain" 상태 | #366 | [wrapup-2026-11-26-person-words-and-movements.md](wrapup-2026-11-26-person-words-and-movements.md), [target-speaker-keyword-and-pose-count.md](target-speaker-keyword-and-pose-count.md) |
| 실시간 vs post | L1이 바로 답하고, 밀리면 L2가 밀린 구간을 파일에서 다시 읽어 고침(catch-up). post는 모든 프레임 | #366, #373, #384 | [measurements/realtime-post-gap-2026-11-28.md](measurements/realtime-post-gap-2026-11-28.md), [catch-up-verification.md](catch-up-verification.md) |
| GPU / CUDA | 다섯 모델 모두 `device: cuda` (NVIDIA L4, GCP) | #385 | [measurements/realtime-gpu-gcp-2026-11-30.md](measurements/realtime-gpu-gcp-2026-11-30.md) |
| recipe와 `choices` | recipe는 무엇을 셀지, `choices.py`는 여기서 어떻게 돌지(identity 구조, 장치, 자원) | #389 | [wrapup-2026-12-01-identity-realtime-final.md](wrapup-2026-12-01-identity-realtime-final.md) 7절 |
| 규칙 스킬 (rule refinements) | 측정으로 찾은 기준을 선언 단위로 recipe에 자동으로 더함. 남은 하드코딩 기준도 모두 옮김 (결정 78, 79) | #389, #392 | [rule-refinements.md](rule-refinements.md) |
| HUD 설정 | 실행 전 설정 단계, 사람별 세기·타임라인·근거를 보여 주는 라이브 화면 | #380 | [hud-demo.md](hud-demo.md) |
| MCP `compose_recipe` | 구조화된 요청에서 recipe를 조합·검증하고 이유를 붙여 돌려줌 (결정 46) | #376 | [compose-recipe.md](compose-recipe.md) |
| 박힌 자막 OCR | 영상에 박힌 자막을 시간이 찍힌 줄로, SRT / WebVTT / AutoRAG용 JSONL (결정 80) | #393 | [hardsub.md](hardsub.md) |
| 정답과 평가 | 사장님 정답 v2, 채점기, (트랙, 시작) 채점 수정 | #378, #389 (#390 분석) | [ground-truth/2026-11-28](ground-truth/2026-11-28), [measurements/counting-gaps-analysis-2026-12-01.md](measurements/counting-gaps-analysis-2026-12-01.md) |
| 최신 모델과 비교 | GAMST vs Gemini Live vs Claude Code, 같은 클립·정답·채점기 | #383 | [measurements/gamst-vs-gemini-live-vs-claude-2026-11-28.md](measurements/gamst-vs-gemini-live-vs-claude-2026-11-28.md) |
| 회전 (이전 흐름) | 동전·팬·바퀴 회전 세기, 240 fps 촬영 | #356, #357, #361, #362 | [halo-coin.md](halo-coin.md) |

## 3. 핵심 측정

### 3.1 사람의 동작 (post, 사장님 정답 v2, in-sample)

| 실행 | 관제탑 (522초) | 맨까송 (67초) | 출처 |
|---|---|---|---|
| post, 현재 기본값 (lanes + 규칙 스킬 둘 다) | **0.871** (37/46/39) | **0.710** (11/15/16) | [wrapup 12-01](wrapup-2026-12-01-identity-realtime-final.md) 8절 |
| post, 규칙 스킬 끔 (= 이전 Main) | 0.860 (37/47/39) | 0.600 (9/14/16) | 같음 |

괄호는 맞음/말함/정답. 관제탑을 절반씩 나눠 다른 절반에서 설정을 고르면 0.778 / 0.895 (#379).

### 3.2 실시간 vs post (이 Mac)

| 실행 | 관제탑 | 맨까송 | 출처 |
|---|---|---|---|
| post (upstream, 스킬 없음) | 0.818 | 0.485 | [measurements/upstream-identity-2026-11-30.md](measurements/upstream-identity-2026-11-30.md) |
| 실시간 (upstream) 2회, (트랙, 시작) 채점 | 0.828, 0.818 | 0.485, 0.485 | 같음 |
| 실시간 기본값 (upstream + 스킬) 1회 | 재지 않음 | 0.519, 잃은 프레임 0 | [wrapup 12-01](wrapup-2026-12-01-identity-realtime-final.md) 8절 |
| #384 이전 실시간 (lanes) | 0.408 → 0.747 | 0.261 / 0.273 | [measurements/realtime-post-gap-2026-11-28.md](measurements/realtime-post-gap-2026-11-28.md) |

- 위쪽 레인 구조에서 실시간 = post입니다(같은 사건, 같은 포즈 34,033개). 다만 post에서는 lanes가 더 높아서 recipe가 post → lanes,
  실시간 → upstream을 고릅니다.
- 화면 사람 수별 단계 합(관제탑, CoreML): 1명 29.2, 2명 50.7, 3명 73.5, 4명 101.7 ms. 30 fps 예산은 33.3 ms이므로 **1명일 때만**
  예산 안입니다 (#388).
- **책상 슬램(샷건) 실시간 16/16:** 라이브 10회 모두 16/16(60 fps 4회, 30 fps 6회), 건너뛴 프레임 0, 잃은 프레임 0, 프레임당 14 ms,
  60 fps에서 슬램이 끝난 뒤 190–216 ms(중앙값)에 저장 ([README](../README.md#person-action), #373).

### 3.3 말: 화자별 단어 세기

사장님 라벨 4개 클립(뽀또, 몇기야, 시발, 달)에서 **30/33 맞음**, 틀림 3(v8; 시발 7/7, 달 13/13). 들은 단어 45/46. 단어 → HUD
p50 약 0.7초. 출처: [wrapup-2026-11-26-person-words-and-movements.md](wrapup-2026-11-26-person-words-and-movements.md).

### 3.4 GAMST vs Gemini Live vs Claude Code (#383, 정정본, 결정 68)

| 영상 | GAMST post | Gemini Live 실시간 | Claude Code 2 fps |
|---|---|---|---|
| 관제탑 | 0.860 | 0.261 | **0.878** |
| 맨까송 (펀치) | **0.600** | 0.111 | 0.170 |
| 책상 슬램 (12초) | **1.000** (16/16) | 0.056 | 0.000 (60 fps) |

| 1시간 영상 (관제탑) | 비용 | 동작 끝 → 보고 |
|---|---|---|
| GAMST (이 Mac) | API 0원 | 실시간 #384 기본값: 맨까송 L1 p50 0.61초; 관제탑은 L2 p50 1,311초 (못 따라감) |
| GAMST post, L4 (계산: RTF 0.84 × $0.872/시간) | 약 $0.73 | 파일이 끝난 뒤 |
| Gemini Live 실시간 | $7.38 | p50 19초 |
| Claude Code 2 fps | $19.00 (정가) | 다 본 뒤 (260초) |

느린 동작(관제탑)은 Claude Code가 조금 높고, 빠른 동작(펀치, 슬램)은 GAMST만 셉니다. 실제 지출: Gemini $3.91, GCP L4 약 $1.86,
Claude 비교군 정가 $17.69. 출처: [measurements/gamst-vs-gemini-live-vs-claude-2026-11-28.md](measurements/gamst-vs-gemini-live-vs-claude-2026-11-28.md),
[wrapup-2026-11-30-realtime-and-comparison.md](wrapup-2026-11-30-realtime-and-comparison.md).

### 3.5 CoreML (#388)

같은 결과(실제 크롭 3,906개에서 코사인 1.0000000, post F1 같음)로, SCRFD 137–217 → 34 ms, LVFace 76–129 → 35–39 ms, PersonViT
122–191 → 38–42 ms(한 번 호출). 얼굴·몸 대기 23–41 → 8–10 ms/프레임(약 3–4배), 작업자 CPU 시간 약 20배 감소. 출처:
[measurements/identity-coreml-2026-11-30.md](measurements/identity-coreml-2026-11-30.md).

### 3.6 GPU (L4, #385)

post는 따라감(RTF 관제탑 0.84, 맨까송 0.76; Mac 1.30 / 1.56–1.59). 관제탑 실시간은 못 따라감(라이브 레인 몫 54 %). 병목은
파이썬 호스트(GPU 31–34 %). 출처: [measurements/realtime-gpu-gcp-2026-11-30.md](measurements/realtime-gpu-gcp-2026-11-30.md).

### 3.7 박힌 자막 (#393; Claude가 만든 기준, 사장님 승인 아님, in-sample)

| 클립 | 기준 줄 | recall | precision | exact | RTF |
|---|---|---|---|---|---|
| 맨까송 가사 | 24 | 1.00 | 0.92 | 0.75 | 1.08–1.71 |
| 맨까송 전체 (제목·효과 자막 포함) | 33 | 0.82 | 0.93 | 0.68 | 같음 |
| 관제탑 마지막 18초 | 6 | 0.67 | 1.00 | 0.67 | 0.81 |
| 피파 억까 (자막 없음) | 0 | — | 거짓 줄 0 | — | 1.41 |

recipe 실행(Pipeline 통과)에서 가사 24/24, 잘못 찾은 줄 0. 바뀔 때만 OCR: 검출 309 vs 672번, 인식 874 vs 1,783번, 정확도 같음.
화면 전체를 2 fps로 OCR하면 줄 857개, precision 0.03. 비용 0원. 출처: [hardsub.md](hardsub.md).

### 3.8 정답과 채점 수정

정답: 사장님이 손으로 만든 v2 ([ground-truth/2026-11-28](ground-truth/2026-11-28), #378). 채점: `gamst.eval.multi_person`(0.5초,
관제탑 예시 7구간 제외). #390이 찾은 버그: 위쪽 레인에서는 모든 레인이 같은 트랙 번호를 쓰는데 사건 끝을 (트랙, 순번)으로 짝지어
사건이 4–10초 늘어남. (트랙, 시작)으로 고친 뒤 관제탑 실시간 0.721 / 0.705 → 0.828 / 0.818 (= post 0.818). lanes 실행의 예전 숫자는
다시 채점해도 같음. 출처: [measurements/counting-gaps-analysis-2026-12-01.md](measurements/counting-gaps-analysis-2026-12-01.md).

## 4. 홍보 작업

- 가로·세로, 영어·한국어 영상: 긴 영상 88개, 짧은 영상 44개를 사장님 로컬 홍보 폴더에 정리했습니다(저장소에는 영상을 넣지 않음).
  주제: 책상 슬램, few-shot 사진·예시·목소리, HUD 데모, 맨까송 펀치, 단어(시발, 몇기야, 달), Gemini·Claude 비교, 실시간 실험.
- 공개 게시(2026-12-01): Instagram Reels 22개(minxing_dev), YouTube Shorts 22개(MinXingJin), 영어 11개 + 한국어 11개씩, 모두 공개.
  주소 목록은 그 폴더의 업로드 목록 파일에 있습니다.
- 조회수·반응은 아직 모으지 않았습니다(6절 방향 4).

## 5. 정직한 한계와 남은 문제

- **실시간은 이 MacBook에서 화면에 1명일 때만:** 2명부터 단계 합 50.7 ms > 33.3 ms (CoreML 후에도). L4에서도 관제탑 실시간은
  못 따라감(파이썬 호스트 병목).
- **펀치 vs 다른 빠른 팔 동작:** 맨까송에서 세리머니, 주먹 들기, 팔 들기가 펀치로 세어짐. 팔꿈치 각도·속도·주먹·유지·멈춤
  단계 어느 값도 가짜만 지우지 못함(#390 표 3). 다음은 반례 예시(측정 안 함).
- **박힌 자막:** 0.3초보다 짧은 자막과 확대·페이드로 나타나는 효과 자막을 놓침. 자음만 쓴 말(ㅅㄲ)은 음절로 읽힘. 기준은 Claude가
  만들었고 모든 값이 in-sample. AutoRAG는 실제로 돌려 보지 않음.
- **`_hand_on`은 규칙 스킬로 바꾸지 않음:** 모듈 설정이 아니라 Pipeline 전달 방식이고, 끔은 #384의 보고서 버그라서(결정 79).
- **#377 (스포츠 recipe) 멈춤:** 사장님이 다른 세션에서 멈춤. 열어 두고 손대지 않음.
- 그 밖: upstream post < lanes post; L4 맨까송 post ≠ Mac post(원인 미확정); 회전 240 fps 정확도 기준(8/10 정확) 미달(7회 중 6회
  1 flip 이내); GCP 자원 삭제는 사장님 몫(#387 6절).

## 6. 다음 방향 (결정용, 추천 순)

사장님이 "방향성이 보이지 않는다"고 하셔서, 다섯 가지를 가치·노력·근거 한 줄씩으로 놓습니다. 하나를 고르시면 됩니다.
순서는 사장님이 2026-12-02 다른 세션에서 주신 한 문장에 맞췄습니다: "가벼운 모델과 물리·수학으로 맥락을 만들고, LLM은 그
결과를 MCP로 읽는다. VLM은 쓰지 않는다. 정확도 우선(SOTA)." (그 세션의 방향 문서는 이 문서를 병합할 때 아직 Main에 없습니다.)

1. **에이전트용 MCP·context 제품으로 좁히기**
   - 가치: 위 한 문장 그대로의 제품. 비교에서 GAMST만 이긴 지점(빠른 동작, API 0원)이 중심.
   - 노력: 중간. `compose_recipe` + `count_events` / `get_timeline`을 에이전트(예: Claude Code) 예제 하나와 설치 한 줄로 묶기.
   - 근거: 펀치 0.600 vs 0.11–0.17, 슬램 16/16 vs 0.06 / 0, API 0원 vs $7.38–$19.00/시간 (#383); `compose_recipe`는 실제 모델로 확인됨 (#376).
2. **동작 규칙에 반례 예시 넣기 (정확도 우선)**
   - 가치: 지금 가장 큰 정확도 손실(펀치 아닌 빠른 팔 동작)을 직접 겨눔.
   - 노력: 작음–중간. 사장님이 세리머니·주먹 들기 구간을 표시 → `negatives`로 넣고 held-out으로 재기.
   - 근거: 맨까송 가짜 사건은 모두 감스트의 펀치 아닌 동작이고 규칙 값으로는 못 가름 (#390 표 3); `negatives`는 이미 지원.
3. **GPU에서 실시간 (여러 사람)**
   - 가치: "계속 보는 것"을 2명 이상에서도, 실시간 = post.
   - 노력: 큼. 파이썬 호스트 병목을 풀어야 함(배치, 프로세스 구조), GPU 비용.
   - 근거: L4에서 GPU 31–34 %, 관제탑 라이브 몫 54 %, 실시간 포즈 배치 2.3–2.8 vs post 8 (#385); 이 Mac은 2명 50.7 ms > 33.3 ms (#388).
4. **홍보 → 피드백 고리 닫기 (조회수)**
   - 가치: 어떤 데모가 사람을 끄는지 측정으로 정함 → 첫 사용자를 고를 근거.
   - 노력: 작음. 게시 7일 뒤 44개 게시물의 조회수·저장·댓글을 한 표로.
   - 근거: 44개 공개 게시 완료, 지표는 아직 0개 수집.
5. **박힌 자막 → AutoRAG를 첫 외부 사용자로**
   - 가치: 쓸 사람(AutoRAG)과 바로 쓰는 출력(JSONL corpus)이 있는 가장 빠른 외부 사례. 다만 영상 글자라서 위 한 문장의 물리 context와는 거리가 있음.
   - 노력: 작음. 사장님이 라벨한 다른 클립 1개(held-out) + AutoRAG 한 번 실행.
   - 근거: 가사 recall 1.00 / precision 0.92, recipe 실행 24/24 (in-sample, Claude 기준); AutoRAG 실행은 아직 없음 ([hardsub.md](hardsub.md)).

## 7. 이번에 병합한 것

| PR | 상태 | merge commit | 병합 전 확인 |
|---|---|---|---|
| #393 박힌 자막 recipe | **병합** | `ec4c332` | 브랜치가 이미 Main(7cb6ba0) 위에 있음. CI 실패 시험 이름이 Main과 같음(numpy 없는 환경 오류 32개, motion-provider 종료 코드 5는 Main도 같음). `test_catch_up` 시간 민감 시험: 예전 단독 실행 7회 중 브랜치 1회 실패, Main 0회 → 같은 guard 실행 안에서 둘을 번갈아 10회씩 돌려 모두 10/10 통과(합계 브랜치 1/17, Main 0/17 실패). 브랜치는 `gamst/pipeline.py`와 catch-up 경로를 바꾸지 않음 → 부하에 따른 시간 흔들림으로 판단하고 병합 (교훈 174) |
| 이 문서 + README 정리 (무엇인지, 구조, 측정, 방향, 문서 지도; 깨진 링크 수정) | 병합 예정 | — | 문서만 |
| #377 스포츠 recipe | **열어 둠, 손대지 않음** | — | 사장님이 멈춤 |

## 8. 결정과 교훈 색인

결정 로그: [decision-log-2026-11-26.md](decision-log-2026-11-26.md) 1–81. 교훈: [lessons-2026-11-26.md](lessons-2026-11-26.md) 1–176.

| 결정 | 주제 |
|---|---|
| 1–3, 8–9 | 실시간 시스템, 먼저 답하고 나중에 고침, 스트리밍 ASR, 밀려도 버리지 않음(catch-up) |
| 4, 10–15, 19–33, 48 | 말: 목소리 few-shot, 화자 분리, TSE, uncertain, 인식기 투표와 SOTA 우선, 단어 규칙, count / search |
| 5–7, 16–18, 36, 42 | 운영: SOTA 기본, 한 클립에 맞추지 않음, 모든 것은 GAMST 안, 키, 외부 금지, guard, 디스크, 메모리 |
| 34–35, 67, 73 | 홍보 영상 |
| 37–41, 51–55 | 동작: 한 모델 모든 프레임, RTMW-l, Sapiens2, 실시간과 post, L2 연속성 |
| 43–47, 50 | 통합 설계: 누구·무엇·말, few-shot 필수, 입력, `compose_recipe`, 의미 모듈 끔, 철학 |
| 49, 64–66 | 스포츠, Alpamayo2, 작은 VLM(#133), 비상업 SOTA 허용 |
| 56–63, 71, 74 | 사람 확인과 동작 단위: re-ID SOTA, 글 + 사진 필수, 1회씩, 관제탑·펀치 정의, 벽 사진도 감스트 |
| 68–70, 72 | 비교 정정본, #384 병합, GCP, 실시간 = post는 하드웨어 문제 |
| 75–79 | recipe 일반화, 병합 순서, #386 대체, 규칙 스킬 |
| 80 | 박힌 자막 recipe |
| 81 | 마무리와 병합 (2026-12-02, 이 문서) |

| 교훈 | 주제 |
|---|---|
| 1–57 | 측정, 누가 말했나, 듣기, 실시간과 HUD, 운영, v6 이후 |
| 58–97 | 실시간 포즈, 한 모델, 사람 확인, Sapiens2 |
| 98–127 | 여러 사람 클립, `compose_recipe`, 동작 지정, 사람 확인 recall, HUD, 정답 v2, Gemini·Claude 비교, 실시간 vs post |
| 128–157 | L4, 11-30 마무리, CoreML, 위쪽 레인, 세기 차이 분석 |
| 158–167 | 12-01 마무리, 남은 기준을 규칙 스킬로 |
| 168–173 | 박힌 자막 |
| 174–176 | 이번 마무리 (이 문서) |

---

## English summary

The owner asked (2026-12-02) to merge everything, wrap up, document all the work so far and close every finished issue.
This page gathers the person / action / words work stream (from the Pipeline of 2026-11-25 to burned-in subtitles on
2026-12-01). Every number is copied from the linked measurement documents; the only new measurement is the timing test
of section 7. F1 is 감스트's action F1 against the owner's truth v2 unless said otherwise; "in-sample" means the settings
were chosen on the clip they are measured on.

**Philosophy.** Reflexes for AI: high-frequency signals are not reasoned over frame by frame by an LLM; light models and
computation turn them into timestamped evidence handed over MCP. Index: [concepts.md](concepts.md).

**Built and merged.** who / what / words (#366, #379); person identity with an enforced name + photo few-shot, SCRFD +
LVFace faces and PersonViT bodies (#374, #381), on CoreML (#388), decided once in an upstream person-track lane (#389);
action rules, example clips or both, one model (RTMW-l) on every frame (#373, #379); word counting by speaker from a voice
few-shot (#366); realtime (L1 + L2 catch-up re-reading the backlog from the file) vs post (#366, #373, #384); CUDA on an
NVIDIA L4 (#385); recipes with `choices` and rule refinements ("rule skills", #389, #392); the HUD setup step (#380); MCP
`compose_recipe` (#376); the burned-in subtitle (`hardsub`) recipe with SRT / WebVTT / AutoRAG JSONL (#393); the owner's
truth v2 and the scorer fix (#378, #389 / #390); the comparison with Gemini Live and Claude Code (#383).

**Key measurements.**

| what | number | source |
|---|---|---|
| post, current default, 관제탑 / 맨까송 (in-sample) | 0.871 / 0.710 (Main before rule refinements: 0.860 / 0.600) | [wrapup 12-01](wrapup-2026-12-01-identity-realtime-final.md) |
| realtime vs post, upstream lane, 관제탑 / 맨까송 | realtime 0.828, 0.818 / 0.485, 0.485 = post 0.818 / 0.485; only 1 person on screen fits this Mac's 33.3 ms budget (2 people 50.7 ms) | [upstream-identity](measurements/upstream-identity-2026-11-30.md), [identity-coreml](measurements/identity-coreml-2026-11-30.md) |
| desk slam, live | 16/16 in 10 of 10 live runs, 0 frames skipped or lost | [README](../README.md#person-action) |
| words by speaker, 4 owner-labelled clips | 30/33 right | [wrapup 11-26](wrapup-2026-11-26-person-words-and-movements.md) |
| GAMST / Gemini Live / Claude Code (2 fps) | 관제탑 0.860 / 0.261 / 0.878; 맨까송 0.600 / 0.111 / 0.170; slam 1.000 / 0.056 / 0.000 | [comparison](measurements/gamst-vs-gemini-live-vs-claude-2026-11-28.md) |
| cost and latency, 1 h of video | GAMST API $0 on the Mac (L4 post about $0.73); Gemini Live $7.38, p50 19 s; Claude Code $19.00, answers after watching | same |
| CoreML | face/body wait 23-41 -> 8-10 ms per frame (about 3-4x), same embeddings (cosine 1.0000000) | [identity-coreml](measurements/identity-coreml-2026-11-30.md) |
| burned-in subtitles, 맨까송 lyrics (Claude-made reference, in-sample) | recall 1.00, precision 0.92, exact 0.75; cost $0 | [hardsub.md](hardsub.md) |

**Promo.** 88 long-form and 44 short-form videos (English and Korean, landscape and vertical) are kept in the owner's
local promo folder, not in the repository. Published on 2026-12-01, all public: 22 Instagram Reels (minxing_dev) and 22
YouTube Shorts (MinXingJin), 11 English and 11 Korean on each. View metrics have not been collected.

**Limits.** Realtime keeps up only with one person on screen on this MacBook; punches cannot be told from other fast arm
moves by rule values; the subtitle recipe misses captions under 0.3 s and animated effect captions; `_hand_on` is not
converted to a rule refinement; #377 (sports recipes) is paused by the owner and left untouched.

**Direction (ranked, pick one).** Ranked against the owner's sentence of 2026-12-02 (given in another session; its
direction document is not on Main when this page is merged): "light models plus physics and mathematics build the
context; the LLM reads it through MCP; no VLM; accuracy first".

1. Narrow to the MCP and context product for agents. Value: exactly that sentence; the one place GAMST beat hosted models
   is fast moments at $0. Effort: medium (one agent example, e.g. Claude Code, around `compose_recipe` + `count_events` /
   `get_timeline`, one-line install). Evidence: punch 0.600 vs 0.11-0.17, slam 16/16 vs 0.06 / 0, $0 vs $7.38-$19.00 per
   hour (#383).
2. Negative examples for action rules (accuracy first). Value: targets the biggest accuracy loss left. Effort: small to
   medium (owner marks celebrations and raised fists; `negatives` already exist). Evidence: every false 맨까송 event is a
   non-punch move by 감스트 that no rule value separates (#390 table 3).
3. Realtime on GPU for several people. Value: continuous watching beyond one person, realtime equal to post. Effort:
   large (Python host bottleneck, GPU cost). Evidence: on an L4 the GPU was 31-34 % busy and 관제탑's live lane kept 54 %
   (#385); this Mac needs 50.7 ms per frame for two people against a 33.3 ms budget (#388).
4. Close the promo feedback loop with view metrics. Value: picks the first user by evidence. Effort: small (one table of
   44 posts after 7 days). Evidence: 44 public posts, no metrics yet.
5. Burned-in subtitles -> AutoRAG as the first external user. Value: the quickest real consumer with a ready output, $0,
   local; but text in video is further from physical context. Effort: small (one owner-labelled held-out clip, one
   AutoRAG run). Evidence: lyrics recall 1.00 / precision 0.92 in-sample; AutoRAG not yet run.

**This wrap-up.** #393 merged (`ec4c332`); the README now opens with what GAMST is, its architecture, what is measured, the direction and a docs map; issues #369 and #371 closed as done; the other 109 open issues are listed by theme in
Appendix A. Decision 81 and lessons 174-176 record it.

---

## 부록 A. 이슈 정리 (2026-12-02)

`gh issue list --state open`의 111개를 본문까지 읽고, Main에 병합된 작업이 분명히 끝낸 것만 닫았습니다.

### 닫음

| # | 제목 | 이유 |
|---|---|---|
| #369 | Recipes: assemble the pipeline from a one-sentence request (automatic module choice) | #376 (`compose_recipe`): 호출하는 LLM이 문장을 구조화된 요청으로 채우면 GAMST가 모듈을 고르고 이유와 함께 recipe를 돌려줌; 조합한 계획이 손으로 만든 recipe와 같음을 시험이 확인 (이 이슈의 완료 기준). [compose-recipe.md](compose-recipe.md) |
| #371 | Demo: one person's words and movements counted in real time | 데모를 만들고 병합(#366, #373, #379), 결과와 영상 정리(#382, 이 문서 3절), 홍보 영상 공개 게시 |

### 열어 둠 (주제별, 109개)

**센서·하드웨어 실측 수용 (Physical sensors and hardware acceptance)** — 20개. 실제 장치·참조 계측이 필요, 장치 없음.

| # | 제목 |
|---|---|
| #2 | Epic: approved real-time sensory context SDK expansion |
| #7 | P05: Physical sensor provider pack |
| #27 | C11: Array direction and source selection |
| #31 | C15: CSI and radar |
| #32 | C16: Through-wall pose/action |
| #33 | C17: IMU and touch |
| #34 | C18: Gas/environment |
| #35 | C19: Event camera, rPPG and visual vibration |
| #53 | Thermal: acquire real radiometric capture and known-target validation evidence |
| #60 | Validate calibrated microphone-array direction and complete SRP beamforming path |
| #63 | C17 hardware gate: BNO055 capture and reference calibration evidence |
| #121 | C15 acceptance: classic ESP32 CSI firmware and live channel-motion evidence |
| #123 | C15: required real TI xWR6843 firmware, clock and live radar acceptance |
| #130 | C18: BME688 BSEC2 firmware, trained gas patterns and actual sensor acceptance |
| #137 | C19 required: EfficientPhys capture/context integration and real reference-pulse acceptance |
| #140 | C19 required: OpenEB native capture supervision and real event-camera acceptance |
| #144 | Acceptance: high-speed visual microphone reconstruction and synchronized vibration evidence |
| #188 | C17: DIGIT GelSight Sparsh tactile runtime and calibrated contact slip acceptance |
| #189 | C16: radio pose action runtime availability and controlled through-wall acceptance |
| #226 | Tactile: trained contact slip assets and actual sensor replay acceptance |

**모델 실가중치 수용 (Real-weight model acceptance, families C01–C23)** — 41개. 코드는 병합, 실제 가중치·실데이터 수용 증거 없음.

| # | 제목 |
|---|---|
| #5 | P03: Vision provider pack |
| #6 | P04: Streaming audio and DSP pack |
| #8 | P06: Food liquid and physical pipelines |
| #9 | P07: Object observation memory |
| #17 | C01: Detection and tracking |
| #18 | C02: Open-vocabulary detection |
| #19 | C03: Segmentation and mask tracking |
| #20 | C04: Body, hands, face and gaze |
| #21 | C05: OCR and visual retrieval |
| #22 | C06: Depth, flow and mapping |
| #24 | C08: Environment sound |
| #25 | C09: Prosody and vocal-expression candidates |
| #28 | C12: Duplex signal processing |
| #29 | C13: Cross-modal source separation |
| #36 | C20: Food |
| #37 | C21: Liquid |
| #38 | C22: Physical relations |
| #39 | C23: Observation memory |
| #81 | Body context: real Pose Landmarker replay and device acceptance |
| #83 | Validate actual hand geometry checkpoint replay and device performance |
| #85 | Validate actual face movement checkpoint replay and device performance |
| #87 | Validate native body hand face VIDEO continuity and temporal performance |
| #93 | Validate actual L2CS gaze checkpoints, crop parity and camera conventions |
| #95 | Validate actual Depth Anything V2 Small inference, ordinal quality and bounded replay |
| #97 | Validate actual PP-OCR mobile exports, offline runtime and multilingual replay |
| #99 | Validate actual DINOv3 visual retrieval, lookalikes and bounded observation gallery |
| #101 | Join object-region embeddings with bounded historical observation memory |
| #103 | Validate native AEC3 playback-reference duplex and preserved ambient lane |
| #105 | C22: calibrated metric tracking and physical-concept runtime acceptance |
| #107 | C21: installed OpenPIV and calibrated fluid-stream acceptance |
| #109 | C21: calibrated container-fill and real-liquid acceptance |
| #111 | C09: emotion2vec export, local inference and vocal-expression acceptance |
| #114 | C09: real speaking-rate and transcript timing acceptance |
| #125 | C02: YOLOE offline text/exemplar native runtime and real-model acceptance |
| #127 | C03: EfficientTAM native integration and actual streaming mask acceptance |
| #148 | Acceptance: target-cuisine SegFormer-B0 checkpoint, food masks and unknown-food quality |
| #186 | C06: concrete ORB-SLAM3 mapping runtime and camera-frame acceptance |
| #187 | C13: SAM-Audio native prompted separation and real-audio acceptance |
| #203 | C13 acceptance: actual SAM Audio replay, separation quality and resources |
| #242 | C22: strict local PG-InstructBLIP physical-concept Context runtime and actual acceptance |
| #292 | Optional SOTA providers: real-weight acceptance (OC-SORT, SAM3.1 video, Video Depth Anything S, Moonshine v2, TEN-VAD, CED) |

**플랫폼·런타임 에픽 (Platform and runtime epics: P-series, Linux/Windows/Jetson, memory)** — 23개. 기반만 있음, 실제 호스트 증거 없음.

| # | 제목 |
|---|---|
| #4 | P02: Independent streams and duplex runtime |
| #11 | P09: Public API MCP and observability |
| #12 | P10: Connection profiling and cadence calibration |
| #13 | P11: Optional distribution and validation matrix |
| #14 | P12: Release acceptance and independent review audit |
| #294 | Monorepo runtime unification: one GAMST system, isolated provider environments |
| #306 | P0-sub: Temporal source clocks wired through capture and provider lanes |
| #309 | P1-sub: Linux CUDA isolated runtime acceptance |
| #311 | Validate MyProxy GPT 6.1 Terra Low BYOK integration |
| #314 | Runtime unification: Apple Silicon one-command setup and diagnostics acceptance |
| #315 | Epic A sub: bounded resource allocation and release telemetry |
| #317 | Epic C sub: cross-modal relation materialization and calibration evidence |
| #318 | Epic D: bounded context memory, compression, retrieval and session resumption |
| #319 | Epic D sub: D1 state layers |
| #320 | Epic D sub: D2 compression and delta |
| #321 | Epic D sub: D3 evidence retrieval |
| #322 | Epic D sub: D4 session resumption |
| #323 | Epic E sub: Linux CPU profile acceptance |
| #324 | Epic E sub: Windows profile acceptance |
| #325 | Epic E sub: Jetson ARM profile acceptance |
| #327 | Epic B sub: Linux shared-memory transport parity |
| #329 | Epic A sub: enforce runtime resource limits at the host boundary |
| #330 | Epic D sub: deterministic physics context acceptance |

**Alpamayo2 / 물리 (owner kept)** — 6개. 사장님이 열어 두기로 결정 (결정 64).

| # | 제목 |
|---|---|
| #333 | [Epic] Alpamayo2 Edge provider and Jetson physics runtime |
| #334 | [Alpamayo2] alpa-jetson |
| #335 | [Alpamayo2] alpa-bench |
| #336 | [Alpamayo2] alpa-temporal |
| #337 | [Alpamayo2] alpa-discovery |
| #338 | [Alpamayo2] alpa-crew |

**작은 VLM·의미 (Small VLM and semantic context)** — 3개. #133은 사장님이 열어 둠 (결정 65); 나머지는 미정.

| # | 제목 |
|---|---|
| #132 | Expansion: on-demand semantic context, sports trajectories and measured VLM savings |
| #133 | C24 extension: small VLM semantic context and optional cost-aware escalation |
| #136 | Discovery: clarify and integrate multimodal Jev and cheap Jev |

**연구 로드맵 (Research roadmap)** — 6개. 계획만 있음.

| # | 제목 |
|---|---|
| #285 | Roadmap: calibrate learned multimodal decision provider (Intern-Decision) on GAMST traces |
| #287 | Roadmap: shared retrieval embeddings without replacing typed evidence (ImageBind / LanguageBind) |
| #288 | Roadmap: bounded intermediate-fusion AV specialist (MBT) and latent compressor (Perceiver IO) |
| #290 | Roadmap: physics precomputation and labeled world-model stress tests |
| #291 | Roadmap: goal-level handoff to embodied policies (RT-2 / OpenVLA / pi0) |
| #353 | Research: integrate RelateAnything as open-vocabulary relation perception provider |

**Halo 데모·순간 포착 (Halo demos and moments)** — 5개. #355는 240 fps 정확도 기준(8/10) 미달; 나머지 미착수.

| # | 제목 |
|---|---|
| #345 | Halo: Moment Catcher — sensor-only moments only GAMST can deliver |
| #346 | Halo: catch hand-raise onset with body geometry |
| #347 | Halo: catch pen-drop impact frame with flow + audio energy |
| #348 | Halo: freeze peak-velocity frame in a swing |
| #355 | Demo: multi-object rotation counting with Qwen semantic perception |

**앞으로의 제품 기능 (Future product work)** — 4개. 부분 구현 또는 사장님 결정 필요.

| # | 제목 |
|---|---|
| #351 | Parallel GAMST experiment: SOTA realtime models + MCP Watch + B/C evaluation |
| #354 | Feature: full-duplex audio conversation with lightweight sound Context |
| #365 | Prediction market (승부예측): GAMST로 예측 판정·증거 — 인수인계 |
| #367 | 하드웨어를 검사해 무거운 모델 묶음을 GPU 서버로 자동 배치 |

**스포츠 (#377과 묶임, 손대지 않음)** — 1개. #377 일시 정지.

| # | 제목 |
|---|---|
| #134 | Sports: evidence-backed object trajectories and calibrated event context |
