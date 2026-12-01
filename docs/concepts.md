# GAMST concepts: one index

Every GAMST concept is documented, but across many files. This page names each concept in one paragraph and links the
documents and code that hold it. Links are relative to this folder (`docs/`); code links point into `gamst/`.

## 한국어 요약

1. **철학 — AI의 반사신경(Reflexes for AI).** 고빈도 멀티모달 신호(영상, 소리, 센서)를 LLM·VLM이 프레임마다 추론하지
   않습니다. 가벼운 모델과 물리·수학 계산이 그 신호를 실시간 context로 바꾸어, 시간이 찍힌 근거와 함께 LLM·VLM에 넘깁니다.
2. **누구(Who).** 사람은 이름이나 글로 정하지 않고, 반드시 few-shot 예시(사진, 영상 구간, 카메라 앞 몇 초, 목소리)로 정합니다.
   얼굴(LVFace), 몸 전체(PersonViT), 목소리(CAM++). 한 실행 안에서 이어지는 `person_id`, 그리고 위쪽 사람 트랙 레인(upstream).
3. **무엇 — 사람의 동작.** 동작은 글(규칙), 예시 영상, 또는 둘 다로 지정합니다. 사장님이 말한 단위 하나를 한 번만 셉니다.
4. **말 — 사람의 발화.** 특정 화자가 말한 단어를 셉니다: 목소리 few-shot, 스트리밍 ASR, 화자 분리, 검증.
5. **색인과 근거.** 모든 기록은 캡처 시각에 맞춘 타임라인 위에 있고, 사건은 시작과 끝을 가집니다. 근거 카드, MCP 질의
   (`get_pipeline`, `explain_state`, `who` / `person_id` 거르기).
6. **실시간 vs post.** L1 레인이 바로 답하고, 밀리면 L2가 쌓인 구간을 다시 읽어 고칩니다(catch-up). 하드웨어 한계도 측정.
7. **Recipe.** `compose_recipe`가 요청에서 recipe를 만들고, `choices`가 여기서 어떻게 돌지 정하며, 규칙 스킬(rule
   refinements)이 측정으로 찾은 기준을 자동으로 더합니다.
8. **정답과 평가.** 사장님이 손으로 만든 정답(`ground-truth/2026-11-28`, v2)과 채점기 `gamst/eval/multi_person`.
9. **최신 모델과의 비교.** GAMST vs Gemini Live vs Claude Code, 같은 클립·정답·채점기.
10. **결정 기록과 교훈.** 사장님 결정은 번호가 붙은 결정 기록에, 배운 것은 교훈 목록에 쌓입니다. 전체 정리와 다음 방향:
    [wrapup-2026-12-02-final.md](wrapup-2026-12-02-final.md).
11. **화면 속 글자 — 박힌 자막(hardsub).** 영상에 박혀 나오는 자막을 시간이 찍힌 줄(line)로 뽑습니다. 자막 띠(band)를
    스스로 찾고, 띠가 바뀔 때만 OCR(PP-OCRv5, 한국어)을 돌리며, SRT·WebVTT·AutoRAG용 JSONL로 내보냅니다. 로컬, API 비용 0.

## 1. The philosophy: reflexes for AI

GAMST keeps high-frequency perception out of the language model. Light models plus physics and math (tracking,
counting, timing, geometry) turn high-frequency multimodal signals into realtime context, and the LLM or VLM receives
bounded, timestamped evidence instead of polling frames. GAMST gives an LLM perception, the way reflexes give a body
fast reactions without thought. Integrated structure: input -> user-given references (few-shot / zero-shot) -> recipe
-> pipeline lanes -> who -> find and count -> context -> MCP -> LLM.

- [design-2026-11-27-integrated-perception.md](design-2026-11-27-integrated-perception.md) (section 1, philosophy;
  section 2, the integrated structure)
- [perception-context-decisions.md](perception-context-decisions.md)
- [multimodal-decision.md](multimodal-decision.md)

## 2. Who: person identity from enforced few-shot

A person is never identified from a name or a description: "who" needs a checked few-shot reference (photos, a range of
a recording, a few seconds in front of the camera, a voice) with a consent record, or the request is refused before it
starts. Evidence: the face (LVFace-B), the whole body and clothes (PersonViT ViT-B/16, only within the recording it was
seen in) and the voice (CAM++, for words). Records carry a persistent `person_id`. In realtime, one upstream
person-track lane per input detects, tracks and binds every person once, and every pose lane (L1 and each L2 interval)
crops its boxes and keeps its track ids; post keeps a binding in each lane (decided by timing, section 7).

- [person-identity.md](person-identity.md)
- Measurements: [person-identity](measurements/person-identity-2026-11-27.md),
  [identity-recall](measurements/identity-recall-2026-11-28.md),
  [upstream-identity](measurements/upstream-identity-2026-11-30.md),
  [identity-coreml](measurements/identity-coreml-2026-11-30.md)
- Code: [`gamst/person_reference.py`](../gamst/person_reference.py),
  [`gamst/providers/person_binding.py`](../gamst/providers/person_binding.py),
  [`gamst/providers/person_tracks.py`](../gamst/providers/person_tracks.py)

## 3. What: a person's action

A movement is specified by text (a rule: steps over joint angles, heights, distances, hand openness and their rates),
by example clips (few-shot), or by both (the rule is the skeleton, the clips set its numbers). Every tracked person is
counted, and who it was is attached afterwards. Each unit the owner describes is counted once (a repeated movement is
one count per repetition, never one per frame).

- Rules on the owner's clips: [movements/gwanjetap.rule.json](movements/gwanjetap.rule.json),
  [movements/punch.rule.json](movements/punch.rule.json)
- [recipe-pose-and-voice.md](recipe-pose-and-voice.md),
  [measurements/action-spec-2026-11-28.md](measurements/action-spec-2026-11-28.md),
  [handoff-feat-movement-spec.md](handoff-feat-movement-spec.md)
- Code: [`gamst/providers/movement_rule.py`](../gamst/providers/movement_rule.py),
  [`gamst/providers/pose_exemplar.py`](../gamst/providers/pose_exemplar.py),
  [`gamst/providers/track_exemplar.py`](../gamst/providers/track_exemplar.py)

## 4. Words: a person's speech

Words are counted for a given speaker: the speaker is enrolled from a voice few-shot, a streaming ASR gives words with
times, each word is checked against the enrolled voice and diarization, and overlapped speech goes to target speaker
extraction. A word is committed at once (provisional) and a verification lane later confirms or revokes it.

- [realtime-attribution-decisions.md](realtime-attribution-decisions.md), [realtime-tse.md](realtime-tse.md)
- Measurements: [owner-labels](measurements/owner-labels-2026-11-26.md),
  [attribution-bottleneck](measurements/attribution-bottleneck-2026-11-26.md),
  [av-speaker](measurements/av-speaker-2026-11-26.md)
- Code: [`gamst/providers/term_events.py`](../gamst/providers/term_events.py),
  [`gamst/providers/speaker_verify.py`](../gamst/providers/speaker_verify.py),
  [`gamst/providers/word_verification.py`](../gamst/providers/word_verification.py),
  [`gamst/providers/overlap_tse.py`](../gamst/providers/overlap_tse.py)

## 5. Indexing and evidence

Every record keeps its capture time, so what each module said about one moment lines up on one timeline, with an
explicit answer to "was it done with that moment?". Events have a start and an end. The live view opens an evidence card
for each occurrence (rule steps with their times, the nearest example and its distance; L2 corrections marked LATE).
An LLM reads it over MCP: `count_events` and `get_timeline` (filtered by `who` / `person_id`), `get_pipeline` (lanes,
the resolved choices and refinements), `explain_state` (walks a causal state chain back).

- [aligned-timeline.md](aligned-timeline.md), [perception-api.md](perception-api.md),
  [README, MCP for AI agents](../README.md#-mcp-for-ai-agents), [hud-demo.md](hud-demo.md) (evidence cards),
  [compose-recipe.md](compose-recipe.md) (`explain_state`)
- Code: [`gamst/timeline.py`](../gamst/timeline.py), [`gamst/counting.py`](../gamst/counting.py),
  [`gamst/mcp.py`](../gamst/mcp.py)

## 6. Realtime vs post

Realtime first: an L1 lane answers at once. When it falls behind, the Pipeline keeps the backlog and L2 forks re-read
those intervals (catch-up) and correct L1's records late; post reads a recording with nothing to catch up. The
difference between the two and the hardware limits are measured (on this Mac, two or more people on screen exceed the
realtime budget; an NVIDIA L4 keeps up with post, not with realtime on the longer clip).

- [realtime.md](realtime.md), [catch-up-verification.md](catch-up-verification.md),
  [design-2026-11-27-integrated-perception.md](design-2026-11-27-integrated-perception.md) (section 4)
- Measurements: [realtime-post-gap](measurements/realtime-post-gap-2026-11-28.md),
  [realtime-gpu-gcp](measurements/realtime-gpu-gcp-2026-11-30.md)
- Code: [`gamst/pipeline.py`](../gamst/pipeline.py)

## 7. Recipes: compose, choices and rule refinements

A recipe says what to count; `compose_recipe` builds one from a structured request (the calling LLM fills it in; GAMST
has no hidden LLM) with a reason for every choice. How it runs here and now is resolved in one place (`choices`): the
identity layout by timing, the identity device, the machine budget. Measured criteria are rule refinements ("rule
skills"): small declared units added when they apply, in order, each with its evidence and a default, turned off or
tuned with `--set refine.<id>`.

- [compose-recipe.md](compose-recipe.md), [rule-refinements.md](rule-refinements.md)
- Code: [`gamst/recipes/compose.py`](../gamst/recipes/compose.py),
  [`gamst/recipes/choices.py`](../gamst/recipes/choices.py),
  [`gamst/rules/refinements/`](../gamst/rules/refinements/__init__.py)

## 8. Ground truth and evaluation

The owner labelled two multi-person clips by hand (who is 감스트, and when each action happened); v2 is the current
version. Every measurement of "a given person's given action" is scored against it with one scorer: events matched one
to one by time (0.5 s), the few-shot examples' ranges left out of both sides.

- [ground-truth/2026-11-28/README.md](ground-truth/2026-11-28/README.md),
  [ground-truth/2026-11-28/v2/CHANGELOG.md](ground-truth/2026-11-28/v2/CHANGELOG.md)
- Code: [`gamst/eval/multi_person.py`](../gamst/eval/multi_person.py)

## 9. The comparison with frontier models

GAMST, Gemini Live and Claude Code on the same clips, truth, scorer, movement text and photos: GAMST post 0.860 on
관제탑 against Claude Code 0.878 (after seeing the whole clip) and Gemini Live 0.26 in realtime; on fast movements
(맨까송 punches) only GAMST counts.

- [measurements/gamst-vs-gemini-live-vs-claude-2026-11-28.md](measurements/gamst-vs-gemini-live-vs-claude-2026-11-28.md)

## 10. The decision log and lessons

The owner's decisions are numbered in the decision log (what was decided, the source, where it lives); what was learned
is numbered in the lessons (what happened, the evidence, what we do now). The wrap-ups put each period's experiments in
one place.

- [decision-log-2026-11-26.md](decision-log-2026-11-26.md), [lessons-2026-11-26.md](lessons-2026-11-26.md)
- Wrap-ups: [2026-11-26](wrapup-2026-11-26-person-words-and-movements.md),
  [2026-11-28](wrapup-2026-11-28-person-action.md), [2026-11-30](wrapup-2026-11-30-realtime-and-comparison.md),
  [2026-12-01](wrapup-2026-12-01-identity-realtime-final.md),
  [2026-12-02, final: everything so far, measurements, limits, ranked directions, issue triage](wrapup-2026-12-02-final.md)

## 11. Text in the picture: burned-in subtitles

The `hardsub` recipe turns the subtitles printed into a video into timestamped lines, so an LLM or a RAG corpus gets the
text with when it was on screen, not frames. Subtitle bands are found from samples of the whole file (text that is new,
confident and stays put; chat columns, logos, clocks and scene text are left out, each with its reason), OCR runs only when
a band changed, and readings are merged into lines with a start, an end, the most confident text and its evidence frame.
Lines are `subtitle.line` events of `vision.hardsub` (MCP `count_events`, `get_timeline`) and SRT, WebVTT and JSONL files
(one AutoRAG corpus row per line). `compose_recipe` builds it from `what.subtitles`. Measured against a Claude-made reference
(not owner-approved).

- [hardsub.md](hardsub.md), [ocr-context.md](ocr-context.md) (the local OCR it builds on),
  [ground-truth/hardsub-2026-12-01/reference.json](ground-truth/hardsub-2026-12-01/reference.json)
- Code: [`gamst/providers/hardsub.py`](../gamst/providers/hardsub.py), [`gamst/eval/hardsub.py`](../gamst/eval/hardsub.py),
  [`gamst/recipes/hardsub.json`](../gamst/recipes/hardsub.json)
