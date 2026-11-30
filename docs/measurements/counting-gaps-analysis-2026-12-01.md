# 세기 차이 두 가지의 원인 (2026-12-01)

PR #389(`feat/upstream-identity`) 측정 문서 9–10절에 남은 두 문제를 기록된 실행으로 다시 봤습니다. 코드와 기본값은 바꾸지
않았습니다. 새로 돌린 무거운 실행은 없습니다. 기록된 포즈(`pose_dump`)를 같은 세는 코드로 다시 재생(replay)만 했습니다.
정답은 사장님 정답 v2(`docs/ground-truth/2026-11-28/v2/`)이고, 채점은 #384·#386과 같습니다(0.5초, 한 사건 한 정답).

## 요약 (한국어)

### 1. 맨까송 post 감스트 F1 0.600 → 0.485: 원인은 펀치 규칙이고, 사람 확인 개선이 그것을 드러냈습니다

- **모두(누구든) 기준으로는 거의 같습니다.** 옛 post 말함 26 / 맞음 12, 새 post 말함 26 / 맞음 11. 규칙이 반응한 순간이
  거의 같습니다. 달라진 것은 대부분 "그 사건이 누구냐"입니다.
- **사건별로 나누면(아래 표 1):**
  - *사람 확인 때문에 바뀐 것:* 같은 사건인데 옛 post는 다른 사람, 새 post는 감스트로 본 가짜 3개(9.0초, 39.8초, 45.0초).
    정답 상자로 보면 셋 다 진짜 감스트이고, 셋 다 펀치가 아닙니다(옷 집기, 몸 돌리기, 얼굴 앞 주먹). 맞힌 펀치는 2개
    잃고(5.7초, 6.2초: 새 경로에서 감스트 트랙의 첫 얼굴이 6.51초라 그 전 사건이 '모름') 2개 얻었습니다(7.5초, 8.0초).
    합계: 맞음 0, 가짜 +3.
  - *포즈가 조금 달라서 바뀐 것:* 새 post에만 있는 가짜 3개(27.9, 36.3, 39.1초), 옛 post에만 있던 가짜 2개(51.6, 51.7초),
    옛 post만 맞힌 펀치 2개(37.1, 58.8초), 새 post만 맞힌 펀치 1개(37.6초). 합계: 맞음 −1, 가짜 +1. 거의 다 경계값에서
    뒤집혔습니다. 예: 58.8초 펀치는 손 펴짐(hand_open)이 옛 0.959, 새 1.002인데 기준이 1.0 미만입니다. 51.65초는 0.989
    대 1.045입니다. 39.1초 하나는 이유가 다릅니다. 옛 경로는 39.04초에 트랙 번호가 바뀌어 속도 기록이 끊겼고, 새 경로는
    한 트랙으로 이어져 반응했습니다.
  - 둘 다 있던 가짜 3개(30.2, 41.6, 60.3초)도 모두 진짜 감스트의 펀치 아닌 동작입니다(팔 뻗어 가리키기, 팔 들기, 주먹 쥐고
    "시우" 세리머니).
- **에이전트 주장 판정: 일부만 맞습니다.** "감스트를 더 잘 찾아서, 원래 있던 펀치 아닌 동작이 감스트로 세어졌다"는
  9.0, 39.8, 45.0초 세 개에만 맞습니다. 28–45초의 27.9, 36.3, 39.1초 세 개는 사람 확인이 아니라 규칙이 새로 반응한
  것입니다. 또 주장에는 사람 확인 때문에 잃은 펀치 2개(5.7, 6.2초)가 빠져 있습니다.
- **자르기(crop) 1.25 대 RTMW 자체 상자: 거의 같습니다.** 같은 사람·같은 프레임 3,994쌍을 비교했습니다. 팔꿈치 각도 차이
  중앙값 1.1–1.5°, 어깨너비 차이 1.2 %, 손 원점수 평균 4.21 대 4.30(새 쪽이 약간 높음), 손을 읽은 프레임은 새 쪽이 5 %
  더 많습니다. 그런데 규칙이 맞다고 한 프레임은 둘 다 107, 옛만 41, 새만 43입니다. 포즈는 거의 같은데 규칙 판정은 44 %가
  갈립니다. 규칙이 경계값에 너무 예민합니다. 같은 새 경로에서 자르기만 바꾼 실행(1.0 / 1.1 / 1.25)도 7 / 9 / 8개로
  ±1개씩 흔들립니다.
- **결론: 하락의 원인은 규칙입니다.** 사람 확인이 좋아지면서 규칙의 가짜 사건이 감스트 몫으로 3개 넘어왔습니다. 포즈의 작은 차이는 맞음 −1, 가짜 +1입니다(자르기 실행 간 흔들림과 같은 크기). 하나씩만
  바꿨다고 치면 사람 확인만 0.545(9/17), 포즈만 0.516(8/15), 둘 다 0.485(8/17)입니다. 새 post의 가짜 9개는
  모두 진짜 감스트가 한 펀치 아닌 빠른 팔 동작입니다.
- **고칠 것(일반적, 측정은 이 클립 안이라 in-sample):** 규칙의 길이 단위(어깨너비)에 바닥값을 둡니다. 단위는 어깨너비와
  (0.2 × 그 사람 상자 높이) 중 큰 값입니다. 사람이 옆이나 뒤로 돌면 어깨너비가 이미지 높이의 0.01–0.08로 줄어듭니다. 그때 "어깨너비
  기준 속도"가 수십~수백까지 커져(기준은 3) 아무 움직임이나 펀치 속도가 됩니다. 이것이 가짜의 일부입니다(9.0, 27.9, 30.2,
  39.8초).
  - 기록 4개(옛 post, 새 post 1.25 / 1.1 / 1.0)에서 감스트 F1: 0.600→0.621, 0.485→0.500, 0.529→0.581, 0.424→0.483.
    네 개 모두 올라갑니다. 새 post에서 가짜 4개가 빠지고 펀치 1개(37.6초)를 잃습니다. 37.6초는 원래도 부풀려진 속도로 맞힌
    것입니다.
  - **다른 곳 비용:** 관제탑 post(규칙이 길이·높이를 씀)에서 감스트 36/49 그대로, 모두 60/90 → 60/86(가짜 4개 감소).
    0.2는 0.3과 비교해 맨까송에서 골랐으므로 맨까송 숫자는 in-sample입니다. 관제탑은 고르는 데 쓰지 않았습니다.
  - 이것으로 다 고쳐지지는 않습니다. 남는 가짜(36.3초 주먹 들기, 41.6초 팔 들기, 45.0초 얼굴 앞 주먹, 60.3초 세리머니)는
    카메라를 보고 주먹 비슷한 손으로 빠르게 움직이는 동작입니다. 이 규칙의 값으로는 펀치와 구분이 안 됩니다. 팔꿈치 펴짐
    > 120°/140°, 속도 > 6, 주먹 < 0.9, 유지 67 ms, "친 뒤 멈춤" 단계를 시험했습니다. 모두 가짜를 지우는 만큼 진짜 펀치도
    지웁니다(표 3). 다음 단계는 사장님의 반례(세리머니, 주먹 들기)를 예시로 넣는 것입니다. 측정은 안 했습니다.
- **둘 다 놓친 펀치 4개의 이유:** 1.0초는 등을 보이고 친 것이라 주먹이 안 보입니다. RTMW가 손을 편 손(2.4)이나 모름으로
  읽었습니다. 5.1초는 규칙이 5.30초에 반응했지만 그 트랙이 아직 감스트로 묶이지 않았습니다. 6.84초는 6.67–6.84초 동안
  규칙이 쉬지 않고 맞아 두 번의 펀치가 한 사건이 됐습니다. 37.9초는 장면 전환(38.0초) 직전이라 유지 시간(34 ms, 이
  클립에서는 대부분 3프레임)을 못 채웠습니다.

### 2. 관제탑 실시간이 post보다 6개 덜 맞힌 것: 세기 문제가 아니라 채점 스크립트의 버그입니다

- **실시간이 저장한 사건은 post와 같습니다.** 시작 시각이 post와 똑같습니다(263.10, 264.10, 266.83초 등). 문제는
  채점 스크립트(`sscore.py`, 그리고 같은 방식의 `gamst/eval/multi_person.occurrences`)에 있었습니다. 이 스크립트는 사건의 끝
  표시(`exemplar.ended`)를 (트랙 번호, 트랙 안 순번)으로 짝지었습니다. 위쪽 레인 구조에서는 L1과 모든 L2 구간이 같은 트랙
  번호를 씁니다. 그런데 각 레인의 셈은 순번을 1부터 다시 셉니다. 그래서 같은 (트랙, 순번)의 끝 표시가 2–5개 생기고,
  스크립트는 마지막 것을 집었습니다. 그 결과 사건 끝이 4–10초 늘어났습니다(예: 263.10–263.77초 사건이 263.10–270.27초).
  늘어난 사건은 정답과 짝이 맞지 않았습니다.
- **고쳐서 다시 채점(시작 시각으로 짝짓기, 또는 끝 표시 없이 저장된 끝만 쓰기, 두 방법 같은 결과):**

  | 관제탑 | 감스트 F1 (맞음/말함) | 모두 (맞음/말함) |
  |---|---|---|
  | post | 0.818 (36/49) | 60/90 |
  | 실시간 1회 (문서 값 → 다시 채점) | 0.721 (31/47) → **0.828 (36/48)** | 54/90 → **60/91** |
  | 실시간 2회 | 0.705 (31/49) → **0.818 (36/49)** | 53/89 → **60/89** |

  실시간과 post의 차이는 0입니다. 맨까송 실시간 2회도 0.424 → 0.485로 post와 같아집니다.
- **포즈 레인이 받은 것도 같습니다.** post의 (프레임, 트랙) 포즈 34,033개가 실시간 1·2회에 모두 있습니다. 상자는 34,033개
  모두 같고, 관절점은 97.7 %가 비트까지 같습니다. 트랙 번호가 갈리거나 프레임이 빠진 곳은 없습니다. 한 프레임을 1–4개
  레인이 함께 처리했습니다(L1과 겹치는 L2 구간의 앞부분).
- **1회와 2회:** 버그가 같은 사건을 주로 망쳤습니다. 공통 5개(78.6, 263.2, 264.1, 266.9, 363.9초), 1회만 1개(80.1초),
  2회만 2개(173.4, 363.1초)입니다. 고친 채점에서는 둘 다 놓친 것이 없습니다.
- **함께 발견한 측정 오류:** 관제탑의 "L2 구간 64개"는 보고서 목록의 상한(`deque(maxlen=64)`)입니다. 실제로 끝난 구간은
  2라운드 156 / 148개, 1라운드 136 / 121개입니다(`catch_up.done`). 그래서 "185개(#384)에서 64개로 줄었다"는 틀립니다. 실제는
  185 → 136 / 121입니다. "L2 비율"과 "L2 경계에서 39–227초"도 잘린 목록으로 계산한 값입니다. 1라운드와 대비책·부하 실행의
  실시간 F1도 같은 채점 버그의 영향을 받았습니다(표 6).
- **고칠 것(일반적):** 끝 표시는 같은 트랙·같은 시작 시각으로 짝짓습니다. 제품의 `counting.event_rows`가 이미 이 방식이지만
  트랙 번호를 키에 넣지 않습니다. 관제탑 post에서 두 트랙이 같은 프레임에 시작한 경우가 2번 있으므로, 그쪽 키에도 트랙
  번호를 넣는 것이 맞습니다(이 부분은 측정 안 함). 보고서의 L2 구간 수는 목록 길이가 아니라 `done`으로 셉니다. 이번 PR은
  문서만이고 코드는 바꾸지 않았습니다.

---

## 1. 맨까송 post: event by event

Runs: **old post** = `try-it/testbed/rtgap/man_post` (Main code of #384, `wt-rtgap`, per-lane identity, RTMW's own detector
box; 감스트 9/14/16 = F1 0.600). **New post** = `try-it/testbed/upstream/up_man_post` (round 2, `--identity upstream`, the
tracked box cropped at 1.25; 8/17/16 = 0.485). Same rule (`try-it/testbed/action_eval/man_best.json`): a hand with
`hand_open < 1.0` and that side's `rate(distance(wrist, shoulder)) > 3` or `rate(height(wrist, shoulder)) < -3`
(shoulder widths per second), held 34 ms, margin 0.

Signals are the rule's own values: each recorded run was replayed through `pose_dump.replay` (the run's counter code) with the
scorer's `_observe` logged per track and frame (`sig.py`). The new run's replay gives exactly its 26 events; the old run's
replay (on this branch's code) gives its 26 plus one (8.01 s on person-7). Who of each event is from the run's stored
bindings, as #384/#386 scored. "Truth box" is the truth v2 identity segment whose box overlaps the event's box most at the
event's start (IoU in brackets; the old run's tracks are the ones truth v2 was labelled on, hence IoU 1.0).

### Table 1. Every 감스트 event of either run (and the same moment in the other run)

`o` = hand_open of the hand that satisfied the rule, `d'` / `h'` = rate of distance / height (shoulder widths per second),
`raw` = mean raw score of that hand's 21 joints (the gate is 3.0 per joint), `elb` = elbow angle, `sw` = shoulder width
(image-height units), first frame of the match.

| t (s) | old post | new post | truth box | signals (new; old where only old fired) | what 감스트 is doing (frame) | why the runs differ |
|---|---|---|---|---|---|---|
| 5.30 | other (person-6), fired | other (person-7), fired | G person-6 | r: o 0.575 d' 1.8 h' −3.0 raw 7.3 elb 143 | chair strike (truth 5.07) | — (both: not 감스트 then) |
| 5.71 / 5.74 | **감스트 TP** (5.61) | other | G person-2 | r: o 0.63 d' 2.5 h' −3.1 raw 8.2 elb 150 | chair strike, back to camera | identity: new 감스트 track's first face at 6.51 s |
| 6.17 | **감스트 TP** (6.01) | other | G person-2 | r: o 0.63 d' 4.3 h' −5.1 elb 147 | chair strike | identity (same) |
| 6.67 | 감스트 TP (6.51) | 감스트 TP (6.51) | G | r: o 0.648 d' 5.6 h' −6.9 raw 7.3 elb 153 | chair strike | — |
| 7.07 | 감스트 TP (7.34) | 감스트 TP (7.34) | G | r: o 0.947 d' 2.0 h' −3.0 raw 7.9 elb 165 | chair strike | — |
| 7.54 / 7.57 | other (person-7) | **감스트 TP** (7.64) | G person-7 | r: o 0.86 d' 3.4 h' −4.7 elb 155 | chair strike | identity (old: track not bound) |
| 8.01 / 8.68 | other (8.68) | **감스트 TP** (8.28) | G person-7 | r: o 0.93 d' 4.7 h' −5.2 elb 163 | chair strike | identity |
| 9.01 | other | **감스트 FP** | G person-7 | l: o 1.32 ✗; r: o 0.99 d' 9.4 h' +0.2, **sw 0.070** | grabbing a shirt from the chair, side/back | identity (old: other) |
| 27.86 | — (27.86 d' 2.13 < 3, one frame) | **감스트 FP** | G person-16 | l: o 0.91 d' 4.1 h' +4.1 elb 152, sw 0.116 | black-shirt insert: grappling a costumed person | pose noise at the threshold |
| 30.16 | 감스트 FP | 감스트 FP | G person-16 | r: o 0.80 d' 4.3 h' −5.1 elb 83, sw 0.121 | arm thrust / point at a cardboard cutout | — |
| 35.97 | 감스트 TP (36.44) | 감스트 TP (36.44) | G person-20 | l: o 0.95 d' 2.0 h' −5.3 elb 47 | fists up before the hammer strike; 0.40 s before the truth | — (matched only by the 0.5 s tolerance) |
| 36.27 | — (36.34 o 1.014) | **감스트 FP** | G person-20 | l: o 0.53 d' 4.2 h' +5.6 elb 91 | both fists raised overhead (celebration) | pose noise |
| 36.40 | 감스트 TP (37.00) | 감스트 TP (37.00) | G | l: o 0.87 d' −5.5 h' −3.6 elb 60 | hammer down; 0.46 s before the truth | — |
| 36.80 | 감스트 TP (37.17) | 감스트 TP (37.17) | G | l: o 0.36 d' 3.2 h' +7.5 elb 105 | — | — |
| 37.07 | **감스트 TP** (37.40) | — (37.10 violation 0.056) | G | old l: o 0.83 d' 7.6 | forward punch | pose noise |
| 37.64 | — | **감스트 TP** (37.67) | G | r: d' 28→113→462, **sw 0.091→0.048→0.013** | punch while turning side-on | inflated rate (shoulders collapse) |
| 39.07 | — (track switch at 39.04: rates unknown) | **감스트 FP** | G person-22 | r: o 0.996 d' 4.0 h' −4.5 elb 129 | blue-shirt insert, side view, arm swing | track continuity (old id changed) |
| 39.81 | other | **감스트 FP** | G person-21 | both hands o 0.56–0.62 d' 11–12, **sw 0.076** | blue shirt, turning away | identity (old: other) |
| 41.58 / 41.61 | 감스트 FP | 감스트 FP | G person-26 | r: o 0.98 d' 5.2 h' +4.9 elb 113 | raising an arm, cheering | — |
| 44.98 | other | **감스트 FP** | G person-26 | l: o 0.85 d' 5.1 elb 50 | fist in front of the face, cheering | identity (old: other) |
| 51.62 / 51.72 | 감스트 FP ×2 | — (o 1.045, 1.005) | G person-27 | old r: o 0.989 d' 6.4 | gesturing | pose noise at the threshold |
| 58.76 | **감스트 TP** (58.73) | — (violation 0.002: o 1.002) | G person-27 | old r: o 0.959 / l: o 0.984 d' 6.2 | the 58.7 s punch | pose noise at the threshold |
| 60.33 | 감스트 FP | 감스트 FP | G person-27 | r: o 0.83 d' 5.5 h' −5.1 elb 48 | "Siuuu" fist pump, elbow bent | — |

Count check: old 감스트 events 14 (TP 9), new 17 (TP 8); everyone 26 / 26.

**Decomposition.** Identity changes: TP −2 (5.7, 6.2) +2 (7.5, 8.0), FP +3 (9.0, 39.8, 45.0). Pose changes: TP −2 (37.1, 58.8)
+1 (37.6), FP +3 (27.9, 36.3, 39.1) −2 (51.6, 51.7). Identity alone (old pose, new who) would be 9/17 = F1 0.545; pose alone
(old who, new pose) 8/15 = 0.516; both 8/17 = 0.485.

**The agent's claim.** Verified for 9.01, 39.81, 44.98: the same physical events existed in the old post as another person,
and 감스트 is now found there (truth boxes agree: it is 감스트). Refuted for 27.86, 36.27, 39.07: the old post had no event
there at all. The claim also leaves out two true punches lost to identity (5.7, 6.2 s: the new 감스트 track, back to the
camera, had its first face at 6.51 s and the binding starts there; the old track person-2 was bound from 5.07 s).

**All nine false 감스트 events of the new post are 감스트 himself** (truth boxes G) doing something that is not a punch.
Frames checked (`try-it/testbed/gaps/frames/man_false_events.jpg`, `man_false_and_missed.jpg`, outside the repository; the
earlier measurement docs keep clip frames out of the repository, so this one does too): 9.0 s he pulls a shirt off the
chair, side-on; 27.8 s grapples a costumed person (black-shirt insert); 30.1–30.2 s thrusts an arm at a cardboard cutout;
36.3 s raises both fists overhead (the wind-up of the 36.4 s hammer strike); 39.1 / 39.8 s swings and turns in the blue-shirt
insert; 41.6 s raises an arm cheering; 45.0 s holds a fist at his face; 60.3 s a bent-elbow fist pump ("Siuuu").

**Timing caution.** The matches at 35.97, 36.40, 36.80 s start 0.30–0.46 s before the truth occurrences they take: they are
the fists going up, and they count only because the matcher allows a 0.5 s gap.

### Table 2. Misses: true 감스트 punches neither run found

| truth (s) | owner's note | what the rule saw (both runs) | cause |
|---|---|---|---|
| 1.00–1.13 | back to the camera, fist not visible | the striking right hand moves (d' 7, h' −10 at 1.03–1.07) but `hand_open` 1.2–2.6 in both runs, unknown at 1.00 (2 of 21 joints over raw 3.0) | back view: RTMW reads the hidden fist as an open hand; the fist condition fails |
| 5.07–5.24 | chair strike | a new track at 5.11 (scene start; rates need two frames); the rule fired at 5.30 on that body | identity: the track was not 감스트 yet in either run |
| 6.84–7.04 | chair strike | satisfied without a break 6.67–6.81 (the right hand, d' 5.6–13.8) | two strikes 0.33 s apart become one event (no release frame between) |
| 37.87–37.97 | forward punch | satisfied at 37.91 and 37.94; 37.97 is a scene-cut frame (old: all joints at one point, sw 0.004; new: the track ends at 37.94) | the 34 ms hold needs a third frame here (frame gaps are 33 ms in 63 % of this clip, 34 ms in 37 %) |

Lost by one run only: 5.61 / 6.01 (new: identity), 7.64 / 8.28 (old: identity), 37.40 / 58.73 (new: threshold noise), 37.67
(old: no event; new found it through an inflated rate).

### Does the crop matter?

Same person, same frame (box IoU ≥ 0.5, 3,994 pairs; median IoU 0.80) old vs new (`pair.py`):

| | old (RTMW's detector box) | new (tracked box × 1.25) |
|---|---|---|
| hands known (`hand_open` readable), left / right | 2,746 / 2,919 | 2,898 / 3,063 |
| mean raw hand score, left / right | 4.21 / 4.39 | 4.30 / 4.48 |
| elbow angle difference, median | 1.5° / 1.1° | |
| shoulder width difference, median | 1.2 % | |
| `hand_open` difference, median / p90 | 0.056 / 0.22 | |
| frames where fist-or-not flips | 126 / 2,656 (left), 132 / 2,861 (right) | |
| frames the rule is satisfied | both 107, old only 41, new only 43 | |

Same punches in both runs (first frame of the match, the striking hand): 6.67 s o 0.695 / 0.648, raw 7.06 / 7.31, elbow 154 /
153; 7.07 s o 0.869 / 0.947, raw 7.89 / 7.86, elbow 167 / 165; 35.97 s o 0.985 / 0.95, raw 5.97 / 6.49; 36.40 s o 0.902 /
0.869, raw 5.08 / 4.98; 36.80 s o 0.471 / 0.361, raw 4.61 / 5.22. The keypoints are the same within noise; the new crop
reads slightly more hands. The crop is not the cause; the rule turns that noise into different events. Crop-only runs of the
new path (one each): 1.0 → 7/17, 1.1 → 9/18, 1.25 → 8/17.

**Answer: the drop is the rule, exposed by identity.** Better identity moved three of the rule's false events onto
감스트; keypoint noise (crop, one track id) moved about one event either way.

### Table 3. Rule variants on the four recorded post runs of 맨까송 (replay, in-sample)

감스트 matched/said (truth 16) and F1; everyone matched/said. `floor` is a code change (patched in the replay); the others are
rule data.

| variant | old post | new post 1.25 | new post 1.1 | new post 1.0 |
|---|---|---|---|---|
| as run | 9/14 0.600 | 8/17 0.485 | 9/18 0.529 | 7/17 0.424 |
| **unit = max(shoulder width, 0.2 × box height)** | 9/13 **0.621** | 7/12 **0.500** | 9/15 **0.581** | 7/13 **0.483** |
| same, 0.3 × box height | 6/9 0.480 | 5/9 0.400 | 6/11 0.445 | 5/11 0.370 |
| + elbow > 120° on the moving side | 4/5 0.381 | 4/7 0.348 | 4/7 0.348 | 4/8 0.333 |
| + elbow > 140° | 2/2 0.222 | 4/5 0.381 | 3/5 0.286 | 3/6 0.273 |
| rate threshold 6 | 4/4 0.400 | 4/5 0.381 | 4/5 0.381 | 4/5 0.381 |
| `hand_open` < 0.9 | 5/8 0.417 | 6/9 0.480 | 5/10 0.385 | 5/11 0.370 |
| hold 67 ms | 5/7 0.435 | 5/9 0.400 | 6/10 0.462 | 6/9 0.480 |
| + a second step "the wrist stops" (|rate| < 1.5 within 200 ms) | 8/12 0.571 | 7/14 0.467 | 8/16 0.500 | 6/15 0.387 |
| same within 300 ms | 8/13 0.552 | 7/14 0.467 | 8/16 0.500 | 7/16 0.438 |

- Only the scale floor helps on all four recordings (+0.015 to +0.059). On the new post it removes the false 9.01, 27.86,
  30.16, 39.81 (shoulder width 0.07–0.12 of the image height there) and loses 37.64 (found only through the collapse of the
  shoulders). Everything else removes about as many true punches as false ones.
- **Cost elsewhere, measured:** 관제탑 post replayed with the floor (its rule uses `distance` and `height`): 감스트 36/49
  (unchanged), everyone 60/90 → 60/86. The replay without the floor reproduces the run (36/49, 60/90). 0.2 was chosen
  over 0.3 on 맨까송, so the 맨까송 gains are in-sample; 관제탑 was not used to choose.
- **Not removed by any variant:** 36.27, 41.58, 44.98, 60.33 (and 39.07): fast arm movements facing the camera with a
  fist-like hand. This rule's measures do not separate them from punches. The next step would be the owner's negative
  examples (celebration, fist up, fist pump) or a learned action model; not measured.

## 2. 관제탑 realtime vs post: the six "misses" are a scoring bug

### What happened

`sscore.py` (the scratch scorer of #384/#386 and #389) and `gamst.eval.multi_person.occurrences` give each stored
`exemplar.matched` its final end from the `exemplar.ended` with the same `(track_id, track_index)`. Before #389 every L2
interval had its own track names (`person-3@51230`), so that key was unique. With the upstream lane the track id is the same
in L1 and in every L2 interval (`track_scope: run`), while every lane's counter numbers its events from 1 again. The dump of
a realtime run holds the ended events of all lanes (L1 and up to four overlapping L2 intervals per frame), so one key has 2–5
ended events, and the dict keeps the last. The matched event then gets a later movement's end: 4–10 s too long, and the
one-to-one matcher pairs it with the wrong occurrence or with none. Post has one counter, so post was never affected.

The product does not pair this way: `gamst.counting.event_rows` joins an end to its match by capability, reference and start.
It has no track in the key, and 관제탑 post has 2 moments where two tracks start a movement on the same frame (not measured
further).

### Table 4. Each event realtime "missed" (round 2)

All were decided by L2 (`catch_up`) on the same track as post, with the same start.

| truth | post event | realtime stored event (lane, track index) | its own end | ended events with that key | end the scorer used | run |
|---|---|---|---|---|---|---|
| 78.57–79.63 감스트 | 78.10–79.47 person-1 | 78.10–79.47 (L2, 3 / 4) | — | 5 / 2 | 83.70 | 1, 2 |
| 80.10–81.00 감스트 | 80.30–80.77 person-1 | 80.30–80.77 (L2, 4) | — | 3 | 84.70 | 1 |
| 173.40–174.23 other | 173.20–174.13 person-34 | 173.57–174.13 (L2, 1) | — | 3 | 183.50 | 2 |
| 263.17–263.87 감스트 | 263.10–263.77 person-54 | 263.10–263.50 (L2, 1) | 263.77 | 5 | 270.27 | 1, 2 |
| 264.07–264.73 감스트 | 264.10–264.63 person-54 | 264.10–264.50 (L2, 2) | 264.63 | 5 / 4 | 274.43 | 1, 2 |
| 266.87–267.47 감스트 | 266.83–267.37 person-54 | 266.83–267.23 (L2, 2 / 3) | 267.37 | 5 | 274.43 / 274.93 | 1, 2 |
| 363.10–363.70 other | 363.37–363.87 person-74 | 363.37–363.73 (L2, 1) | 363.87 | 4 | 370.00 | 2 |
| 363.90–364.53 other | 363.90–364.67 person-74 | 363.90–364.33 (L2, 2) | 364.67 | 3 / 4 | 369.33 | 1, 2 |

Run 1 "lost" 6 (78.6, 80.1, 263.2, 264.1, 266.9, 363.9), run 2 lost 7 (78.6, 173.4, 263.2, 264.1, 266.9, 363.1, 363.9): five in
common. Re-scored, neither run loses any of post's matches, and neither gains one post did not have.

### What the pose lane received

Post vs realtime, every (frame, track) pose of the clip (`posecmp_all.py`): post has 34,033; realtime 1 and 2 have all 34,033,
the same box for all, bit-identical keypoints for 33,261 / 33,255 (97.7 %), no (frame, track) that post lacks. Around
262.5–268 s on person-54: 160 / 160 frames, 1–4 copies per frame (L1 and the overlapping L2 pre-rolls), box difference 0,
keypoint difference median 0. No track split, no dropped frame, no change of timestamps: the counter saw the same poses, and
the stored events start on the same frames as post's.

### Table 5. Round 2 re-scored (same stored events, three ways to find an event's end)

| run | as in #389 (track, index) | (track, start) | the stored end only |
|---|---|---|---|
| 관제탑 post | 0.818 (36/49), all 60/90 | same | same |
| 관제탑 realtime 1 | 0.721 (31/47), all 54/90 | **0.828 (36/48), all 60/91** | same as (track, start) |
| 관제탑 realtime 2 | 0.705 (31/49), all 53/89 | **0.818 (36/49), all 60/89** | same |
| 맨까송 post | 0.485 (8/17), all 11/26 | same | 0.424 (7/17), all 10/26 |
| 맨까송 realtime 1 | 0.485 (8/17), all 10/25 | 0.485 (8/17), all 11/25 | 0.424 (7/17), all 10/25 |
| 맨까송 realtime 2 | 0.424 (7/17), all 10/25 | **0.485 (8/17)**, all 11/25 | 0.424 (7/17) |

("The stored end only" is the moment of the match, shorter than the real end; on 맨까송 it costs post one match as well, so
(track, start) is the fair comparison.)

### Table 6. Earlier #389 realtime numbers re-scored the same way (감스트 F1, matched/said; everyone matched/said)

| run | as reported | (track, start) |
|---|---|---|
| round 1 관제탑 realtime 1 | 0.771 (32/44), 57/97 | 0.810 (34/45), 60/98 |
| round 1 관제탑 realtime 2 | 0.667 (23/30), 55/91 | 0.696 (24/30), 58/91 |
| round 1 맨까송 realtime 1 | 0.452 (7/15), 10/25 | 0.516 (8/15), 11/25 |
| round 1 맨까송 realtime 2 | 0.333 (4/8), 9/24 | 0.417 (5/8), 10/24 |
| fallback rule (section 4) | 0.485 (8/17), 9/21 | 0.545 (9/17), 9/21 |
| fallback control | 0.160 (2/9), 9/24 | unchanged |
| load / load b / budget (section 5) | 0.308 / 0.296 / 0.308 | unchanged for 감스트; everyone ±1 (10→11, 12→11, 12→11) |

Round 1's realtime 2 on 관제탑 stays below post after the fix (24/30): that run's loss was real (fewer faces scored, as
#389 said). With L2 decisions from several lanes the right key is the lane and the track; the dump does not record the lane,
so (track, start) is an approximation that agrees with "the stored end only" on 관제탑.

### The L2 interval counts

`catch_up.todos` in the report is a `deque(maxlen=64)` (`gamst/pipeline.py`); `catch_up.done` counts every finished interval.
#389's `summ.py` counted the list:

| run | listed (doc) | done |
|---|---|---|
| 관제탑 realtime 1 / 2, round 2 | 64 / 64 | 156 / 148 |
| 관제탑 realtime 1 / 2, round 1 | 64 / 64 | 136 / 121 |
| #384 관제탑 realtime (`rtgap/gwan_rt`) | 185 (doc used done) | 185 |
| 맨까송 realtime (all) | 19 / 13–14 | same (below the cap) |

So "관제탑 L2 intervals 185 (#384) → 64" is wrong; it is 185 → 136 / 121 (round 1). The "L2 share of time" of the 관제탑 rows
and the "39–227 s from an L2 edge" were computed from the last 64 intervals only (from 303.9 s on); five of the six
misses are before 303.9 s and had no listed interval near them for that reason.

### Conclusion and fix (problem 2)

- **Root cause:** the evaluation's end pairing, not the pipeline. Realtime counts what post counts on 관제탑 (everyone 60 matched
  in each) and on 맨까송.
- **Fix (general, not applied here):** pair `exemplar.ended` to `exemplar.matched` by (track, start), or put the lane (the L2
  interval id) into the events and pair by (lane, track, index); do it in `gamst.eval.multi_person.occurrences` and the scratch
  scorer; add the track to the key of `gamst.counting.event_rows`; count L2 intervals with `catch_up.done`. Then re-score
  #389's realtime rows.

## Commands

Scripts: `try-it/testbed/gaps/scripts/` (outside the repository): `ev_man.py` (events and matches), `sig.py` (replay with
the rule's values logged; outputs `gaps/old_sig.json.gz`, `new_sig.json.gz`), `evtab.py`, `cmpat.py` (one moment in both
runs), `pair.py` (crop comparison), `variant.py` / `stopv.py` (rule variants), `gfloor.py` (the floor on 관제탑 post;
`gaps/gfloor.out`), `gmiss.py` / `gmiss2.py` (the realtime misses), `rescore.py` / `rescore_all.py` (re-scoring),
`posecmp.py` / `posecmp_all.py` (post vs realtime poses). Run with `PYTHONPATH=<wt-upstream>` and `try-it/host/bin/python`.
Replays only (CPU, no models); no pipeline run was needed.
