# Wrap-up: realtime vs post, and GAMST vs Gemini Live vs Claude Code (2026-11-28 evening – 2026-11-30)

The experiments of these days: PR #383 (GAMST vs Gemini Live vs Claude Code, corrected), #384 (realtime vs post on this
Mac: causes, fixes, re-read backlog, stage timing; **merged**), #385 (the same on an NVIDIA L4 on GCP; Draft) and #386
(identity stitching across L1/L2; Draft). Every number below is copied from those measurement documents; nothing was
measured again for this summary. Numbers marked **(계산)** are arithmetic on measured numbers (a price × a measured
time), not measurements. KRW at 1,400 KRW/USD (a stated rate, not a quote). Unless said otherwise, F1 is 감스트's action
F1 on the owner's truth v2 (`docs/ground-truth/2026-11-28/v2/`, `gamst.eval.multi_person`, 0.5 s, 관제탑's 7 example ranges
left out, events the Store kept), with matched / said / truth after it.

Sources (read on their branches; only #384's is on Main):

| PR | branch | document |
|---|---|---|
| #383 | `exp/gemini-live-vs-gamst` | `docs/measurements/gamst-vs-gemini-live-vs-claude-2026-11-28.md` |
| #384 | Main (merged) | [measurements/realtime-post-gap-2026-11-28.md](measurements/realtime-post-gap-2026-11-28.md) |
| #385 | `exp/realtime-gpu-gcp` | `docs/measurements/realtime-gpu-gcp-2026-11-30.md` |
| #386 | `feat/identity-stitch` | `docs/measurements/identity-stitch-2026-11-30.md` |

GAMST's 관제탑 and 맨까송 settings were chosen while looking at these labels (in-sample, as Main says); Gemini and
Claude were not tuned. Context before these days: [wrapup-2026-11-28-person-action.md](wrapup-2026-11-28-person-action.md).

## 요약 (한국어)

- **비교 (감스트 F1):**

  | 영상 | GAMST post (같은 설정) | GAMST 실시간 (이 Mac) | GAMST 실시간 (L4 GPU) | Gemini Live 실시간 / 사후 | Claude Code |
  |---|---|---|---|---|---|
  | 관제탑 (522초, 느린 큰 동작) | **0.860** (L4 0.810) | 0.747 이상 (#384 기본값, 보고서 빠짐) · 0.819–0.857 (#386 이음) · 0.837 (라이브 대기 + L2 10초) | 0.805 / 0.827 | 0.26 / 0.30 | **0.878** (2 fps) · 0.847 (4 fps) |
  | 맨까송 (67초, 펀치 0.17초) | **0.600** (L4 0.333) | 0.261 / 0.273 · 0.222–0.445 (이음) · 0.538 | 0.095 / 0.690 | 0.11 / 0.12 | 0.17 / 0.12 |
  | 샷건 (12초, 슬램) | **1.00** (16/16) | 16/16 (Main 실시간) | 측정 안 함 | 0.06 / 0.00 | 0.00 (60 fps) |

  - 관제탑에서는 Claude Code 2 fps(0.878)가 GAMST post(0.860)보다 조금 높았습니다(정정 전에는 "0.88 vs 0.89, 거의 같음"이라고 썼습니다).
    대신 영상 1시간에 $19.00(26,599원)이고, 영상을 다 본 뒤에야 답합니다.
  - 빠른 동작(펀치, 슬램)은 GAMST만 셉니다. Gemini Live는 **초당 1장**이 최대이고, GAMST는 **모든 프레임(30/60 fps)**을 봅니다.
- **비용 (영상 1시간, 관제탑):** GAMST 이 Mac **API 0원**, L4에서 post 약 **$0.73(1,025원)**(계산: RTF 0.84 × 시간당 $0.872). Gemini Live
  실시간 $7.38(10,328원), 사후만 $0.91. Claude Code 2 fps $19.00. 맞힌 1개당: GAMST L4 post 약 $0.003(계산), Gemini 실시간 $0.22,
  Claude 2 fps $0.09.
- **왜 이 Mac에서 실시간 < post인가:** 비용이 화면의 사람 수에 비례합니다. 관제탑 프레임당 단계 합이 1명 30.9 ms, 2명 59.5, 3명 91.2,
  4명 130.4 ms이고 예산은 33.3 ms입니다. 두 명부터 못 따라가니 라이브(L1)가 1.5–3초마다 앞으로 뛰고, 그 경계마다 L2가 새 추적기·새
  "누구인지" 상태로 시작해 **누가 했는지**를 잃습니다(맨까송 놓친 감스트 펀치는 모두 경계에서 2.5초 안).
- **고친 것:** #384는 경계에서 사람 연결을 잃던 버그 5개를 고치고, 밀린 프레임을 파일 위치로 기억해 다시 읽게 했습니다(관제탑 잃은 프레임
  6,777 → 0, 디스크 0 B). #386 이음(stitch)은 경계 프레임에서 두 레인의 트랙을 이어 얼굴로 확정된 사람을 전합니다: 프레임 단위 재현율이
  8번 모두 올랐지만(맨까송 +2.4–5.1%p, 관제탑 +1.5–4.0%p) 동작 F1 효과는 작습니다(같은 실행 안 −0.050 ~ +0.037). **어느 레인도
  얼굴을 보지 못한 구간은 이음으로도 못 채웁니다.**
- **GPU (L4):** post는 따라갑니다(RTF 맨까송 0.76, 관제탑 0.84; 모델 3–15배 빠름). 실시간은 맨까송에서 따라갔고(라이브 98–100 %,
  L1 p50 0.09–0.32초), 관제탑에서는 못 따라갔습니다(라이브 54–55 %, L2 195 / 200번, L2 p50 995–1,143초). 이제 병목은 파이썬 호스트이고
  (호스트가 모델을 기다린 시간 0 ms, GPU 31–34 % 사용), 실시간은 포즈를 2–3프레임씩만 묶습니다(post 8).
- **결론 (사장님, 2026-11-30):** 실시간 = post는 **따라가는 하드웨어**가 있어야 합니다. L2와 이음은 안전망이지 주된 답이 아닙니다.
- **남은 문제:** ① 맨까송 "누구인지"가 흔들림(같은 GPU 실시간 0.095 / 0.690, post Mac 0.600 vs GPU 0.333), ② GPU에서 파이썬 호스트
  병목, ③ 실시간의 작은 배치, ④ 이 Mac에서 얼굴·몸 모델이 CPU(호출당 4–5코어), ⑤ 장면 전환을 넘는 사건의 사람 판정 버그(관제탑 183.5초,
  184.6초).
- **숫자 정정:** 관제탑 실시간 0.61 → **0.408**(채점기가 저장소가 버린 사건까지 셈), 관제탑 post 0.89 → **0.86**(같은 설정), #384 관제탑
  실시간 0.747은 **하한**(보고서가 L2 연결 사건 2,015개 중 672개를 빠뜨림).
- **다음 (순서대로):** ① 이 Mac에서 얼굴·몸 모델을 CoreML로(같은 가중치, 임베딩이 같은지 먼저 확인), ② 실시간 배치 키우기 + 호스트 일 줄이기,
  ③ 맨까송 "누구인지" 흔들림, ④ GPU 배포 프로필.
- **쓴 돈:** Gemini $3.91(5,471원), GCP L4 약 $1.86(2,604원, 시간 × 가격, 청구서 아님) + VM이 도는 동안 시간당 $0.87, Claude 비교군 정가
  $17.69(24,766원; 실제 청구는 플랜). **GCP 자원 삭제는 사장님 몫입니다**(목록과 명령은 6절).

## 1. Comparison: GAMST vs Gemini Live vs Claude Code (#383, corrected)

What each arm got (#383): the same clips, truth, scorer, owner's action text and five photos of 감스트. GAMST: RTMW-l
384x288 + YOLOX-m, SCRFD + LVFace + PersonViT person binding, every frame. Gemini Live: `gemini-3.8-live` on Vertex AI,
1 frame/s (the Live API maximum) + 16 kHz audio, asked every 5 s (slam 2 s) in realtime or once per session after the
fact. Claude Code: `claude-opus-5-5` subagents reading 4 x 4 contact sheets at 2 / 4 fps (slam 60 fps), one answer
after all sheets. Hosted arms: two runs per condition, the mean shown.

**Correction applied (owner: "정정한걸로 다시").** GAMST realtime is #384's re-measurement, scored by what the Store
kept; GAMST post is 0.860 at the same settings (not 0.889). #383's one-hour table still lists "GAMST post 0.89, 248 per
hour"; at the same settings it is 0.860, 37 matched, 255 per hour (계산: 37 × 3600 / 522).

### 1.1 Accuracy per clip (감스트 F1)

| clip | arm | condition | F1 (matched / said / truth) |
|---|---|---|---|
| 관제탑 | GAMST | post, Mac (same settings as realtime) | **0.860** (37 / 47 / 39) |
| 관제탑 | GAMST | post, L4 (#385, twice, identical) | 0.810 (32 / 40 / 39) |
| 관제탑 | GAMST | realtime, Mac, #384 defaults | 0.747 (28 / 36 / 39), a lower bound (section 4) |
| 관제탑 | GAMST | realtime, Mac, #384 + live waits for scores + L2 after 10 s | 0.837 (36 / 47 / 39) |
| 관제탑 | GAMST | realtime, Mac, #386 stitch, defaults (2 runs) | 0.819 (34 / 44), 0.857 (39 / 52) |
| 관제탑 | GAMST | realtime, L4 (#385, 2 runs) | 0.805 (31 / 38), 0.827 (31 / 36) |
| 관제탑 | Gemini Live | realtime (rt.ko) / after the fact (post.ko) | 0.261 / 0.299 |
| 관제탑 | Claude Code | 2 fps / 4 fps | **0.878** (30.5 / 30.5) / 0.847 (30.5 / 33.0) |
| 맨까송 | GAMST | post, Mac | **0.600** (9 / 14 / 16) |
| 맨까송 | GAMST | post, L4 (twice, identical) | 0.333 (4 / 8 / 16) |
| 맨까송 | GAMST | realtime, Mac, #384 defaults (2 runs) | 0.261 (3 / 7), 0.273 (3 / 6) |
| 맨까송 | GAMST | realtime, Mac, #384 + live waits + L2 after 10 s | 0.538 (7 / 10 / 16) |
| 맨까송 | GAMST | realtime, Mac, #386 stitch (4 runs, two settings) | 0.222-0.445 |
| 맨까송 | GAMST | realtime, L4 (2 runs) | 0.095 (1 / 5), 0.690 (10 / 13) |
| 맨까송 | Gemini Live | realtime (rt.ko / rt.en) / after the fact (post.ko) | 0.111 / 0.109 / 0.118 |
| 맨까송 | Claude Code | 2 fps / 4 fps | 0.170 / 0.118 |
| 샷건 (slam) | GAMST | post, 60 fps (Main) | **1.000** (16 / 16 / 16); Main's realtime runs 16/16 (`testbed-2026-11-26.md`) |
| 샷건 (slam) | Gemini Live | realtime (rt.ko) / after the fact | 0.056 / 0.000 |
| 샷건 (slam) | Claude Code | 60 fps | 0.000 (0 / 1 / 16) |

- 맨까송 has 16 punches: one punch is about 0.06 F1, so close numbers there are 1-2 punches apart (#384 해석 4).
- On 관제탑 Claude Code 2 fps has precision 1.00 and recall 0.78 (30.5 of 39); GAMST post has recall 0.95 (37 of 39)
  and precision 0.79 (37 of 47).

### 1.2 Cost per hour of video and per correct action

USD from each provider's usage records × list price (#383); per hour = per run / clip length × 3600; per correct = per
run / matched occurrences. GAMST on the Mac pays no API; the Mac itself is not priced. GAMST on the L4 is **(계산)**:
the VM's catalog price $0.872 per hour (#385 5) × the measured processing RTF.

| clip | arm, condition | USD / KRW per video hour | USD / KRW per correct action |
|---|---|---|---|
| 관제탑 | GAMST post, Mac | 0 API | 0 API |
| 관제탑 | GAMST post, L4 (계산: RTF 0.84) | $0.73 / 1,025원 | $0.0033 / 4.6원 (221 matched per hour) |
| 관제탑 | GAMST realtime, L4 (계산: processing RTF 3.65-3.69, the VM runs until L2 ends) | $3.18-3.22 / 4,456-4,505원 | — |
| 관제탑 | Gemini Live realtime (rt.ko) | $7.38 / 10,328원 | $0.2157 / 302원 |
| 관제탑 | Gemini Live after the fact only (post.ko) | $0.91 / 1,272원 | $0.0203 / 28원 |
| 관제탑 | Claude Code 2 fps (list price) | $19.00 / 26,599원 | $0.0903 / 126원 |
| 관제탑 | Claude Code 4 fps (list price) | $30.60 / 42,845원 | $0.1457 / 204원 |
| 맨까송 | GAMST post, L4 (계산: RTF 0.76) | $0.66 / 928원 | $0.0031 / 4.3원 (214 matched per hour) |
| 맨까송 | GAMST realtime, L4 (계산: RTF 1.00) | $0.87 / 1,221원 | — (F1 0.095 / 0.690) |
| 맨까송 | Gemini Live realtime (rt.ko / rt.en) | $9.31 / 13,038원; $15.24 / 21,334원 | $0.1740 / 244원; $0.2847 / 399원 |
| 맨까송 | Gemini Live after the fact (post.ko) | $1.02 / 1,423원 | $0.0190 / 27원 |
| 맨까송 | Claude Code 2 fps / 4 fps | $14.47 / 20,263원; $19.61 / 27,454원 | $0.2266 / 317원; $0.3664 / 513원 |
| 샷건 | Gemini Live realtime (rt.ko) | $5.40 / 7,555원 | $0.0163 / 23원 |
| 샷건 | Claude Code 60 fps | $305.98 / 428,379원 | none correct |

### 1.3 Realtime, latency and frames seen

| arm, condition | frames seen per second | action end → report |
|---|---|---|
| GAMST post | every frame (30 / 29.97 / 60) | after the file; Mac 관제탑 655 s for the 522 s clip (RTF 1.25), L4 463 s incl. start |
| GAMST realtime, Mac, #384 defaults | every frame, 0 lost (frames re-read from the file; L1 or L2) | 맨까송 L1 p50 0.61 / max 1.15 s, L2 p50 26.6 s; 관제탑 6 L1 events, L2 p50 1,311 s (22 min) |
| GAMST realtime, Mac, live waits + L2 after 10 s | every frame, 0 lost | 관제탑 L1 p50 8.42 / max 20.1 s, L2 p50 282 s; 맨까송 L1 2.92 / 9.48 s, L2 32.2 s |
| GAMST realtime, L4 | every frame, 0 lost; the live lane itself 98.4-100 % (맨까송), 54.0-54.6 % (관제탑) | 맨까송 L1 p50 0.09-0.32 / max 0.96-1.22 s; 관제탑 0 L1 events, L2 p50 995-1,143 s |
| GAMST realtime, shotgun (Main, Mac) | every frame, all by the live lane | L1 p50 190-216 ms at 60 fps, 24-26 ms at 30 fps (`testbed-2026-11-26.md`) |
| Gemini Live realtime | 0.996-1.008 (1 per second is the maximum) | p50 19.2 s (관제탑), 10.3 s (맨까송 rt.ko; rt.en 4.9 s), 2.2 s (slam rt.ko; rt.en 1.2 s) |
| Claude Code | what we sent: 2 / 4 / 60 | only after reading every sheet: 관제탑 260 s (2 fps) / 407 s (4 fps) |

### 1.4 The comparative advantage, in plain words

- **GAMST looks at every frame; the hosted models do not, or cannot.** Gemini Live takes at most 1 frame a second. A
  punch lasts about 0.17 s and the slams come 0.3 s apart: GAMST counted the slams 16/16, Gemini 0.06, and Claude 0 even
  with 60 fps sheets. On 맨까송's punches GAMST post 0.600 against 0.11-0.17.
- **GAMST costs no API money per hour and its cost does not grow with the questions.** Gemini Live's realtime cost grows
  with "questions × the video already in the session" (8x the after-the-fact price on 관제탑). Claude Code at 2 fps is
  $19.00 per hour of video; GAMST on a rented L4 is about $0.73 (계산).
- **GAMST answers with timestamped events and their evidence while the video runs.** Claude Code answers once, after
  the whole video. Gemini Live answers in realtime but 19 s late on 관제탑 and with F1 0.26.
- **Where a hosted model is as good:** slow, large movements. On 관제탑 Claude Code 2 fps (0.878) is slightly above
  GAMST post (0.860), not in realtime and at $19.00 per hour.
- **Where GAMST is weak today:** realtime on this Mac with two or more people (section 2), and who did it on 맨까송
  (section 2.6).

## 2. The realtime story

### 2.1 Why realtime < post on this Mac (#384 해석, stage timing)

Post, ms per frame, 관제탑 (#384 5): pose (RTMW-l, GPU) 28.3 and the identity wait (SCRFD + LVFace ‖ PersonViT, CPU)
23.4 of a 65.6 ms stage sum; the wall is 43.4 ms (RTF 1.30) against a 33.3 ms budget. Both grow with the people on
screen:

| people on screen (관제탑) | frames | pose ms | identity wait ms | stage sum ms | L4: stage sum ms (#385) |
|---|---|---|---|---|---|
| 1 | 1,275 | 15.6 | 8.4 | 30.9 | 25.3 |
| 2 | 10,980 | 30.3 | 20.3 | 59.5 | 33.4 |
| 3 | 2,805 | 45.6 | 34.8 | 91.2 | 46.1 |
| 4 | 610 | 59.7 | 58.6 | 130.4 | 58.4 |

- Budget at 30 fps: 33.3 ms. On the Mac one person fits, two do not; the owner's clips average 2.2 (관제탑) / 2.3
  (맨까송) people. The shotgun clip that keeps up is one person, pose only (14 ms per frame, RTF 0.93).
- The identity models run on the CPU: SCRFD 137 ms, LVFace 76 ms, PersonViT 122 ms a call, 4-5 cores each; nothing
  uses the ANE (#384 5, lesson 116).
- **How the boundaries lose who.** When processing is slower than the video the live lane (L1) jumps to the newest
  frame and an L2 worker takes the skipped range: on 맨까송 that happened 20-35 times in 67 s, every 1.5-3 s. Each L2
  interval starts a new tracker and a new identity state (384 ms pre-roll). Who a track is, is evidence gathered over
  time: post binds a track by a face at 7.64 s and reaches back to the punches from 5.07 s; with a boundary at 6.74 s
  the earlier frames are in another lane. Every 감스트 punch realtime missed lay within 2.5 s of a boundary.

### 2.2 What #384 fixed (merged)

- Person-binding events are kept whole in every lane (`events_by_lane`); they had been trimmed like counts, and 0 of 29
  forks had a handover.
- The 100 ms safety net keys by person (it had merged two people's events).
- L2 forks wait for their own face scores; the handover happens at the cut's own frame; a fork's first binding of a
  continuing track reaches back over the live track (`by: l2`).
- Backlog frames of a file are kept by position and CRC and re-read (camera frames PNG-compressed): 관제탑 lost frames
  6,777 → **0**, 0 B on disk, 0 CRC mismatches in 41,356 reads at 1.19 ms each.
- Results: 관제탑 realtime 0.408 → 0.747 (lower bound, section 4) with L2 corrections up to 29 min late; with the live
  lane waiting for scores and L2 after 10 s, 관제탑 **0.837** vs post 0.860 and 맨까송 0.538 vs 0.600, at L1 p50 8.4 / 2.9
  s. The defaults were not changed.

### 2.3 What identity stitching added, and what it cannot fix (#386, Draft)

- On the boundary frames both lanes process, two lanes' poses of the same detection (box overlap ≥ 0.5, joints within
  5 % of the box height, one-to-one) link their tracks; a face-confirmed person is carried along the chain, stopped by
  a face that said someone else, a binding to someone else, a track split or a scene cut. Late results are stored as
  `by: stitch` bindings and `event.revision` (`reason: identity_stitch`); default on; post is unchanged.
- **Per frame it works:** recall rose in all 8 runs (맨까송 0.633-0.685 → 0.672-0.719, post 0.679; 관제탑 0.882-0.897 →
  0.905-0.927, post 0.943), precision moved at most 0.003, 37-578 right frames added against 0-18 wrong.
- **On the action F1 the effect is small:** in-run, with vs without the stitch, 관제탑 +0.014, +0.016, 0.000, −0.011;
  맨까송 +0.037, −0.050, −0.028, −0.035. The 맨까송 events it relabelled were mostly motions the truth does not count
  (the person was right, the motion was not).
- **What it cannot fix: missing face evidence.** In 맨까송's 5.6-7.5 s punches no lane scored a 감스트 face on those
  tracks in that scene (the live lane drops its face scores: 31 stale and 49 replaced of 255 jobs; a fork's 1.4 s
  interval often has no frontal face). The stitch carries evidence that exists; it does not make a face no lane saw.
  Other remaining misses are counting (no event at 37.2, 37.4, 58.7 s) and one-to-one time matching.
- Result vs post: 관제탑 realtime with the stitch 0.819-0.857 (live waits: 0.829-0.850) vs post 0.860; 맨까송 0.222-0.445
  vs 0.600.

### 2.4 GPU results (#385, NVIDIA L4 on GCP, Draft)

| | 관제탑 | 맨까송 |
|---|---|---|
| post processing RTF, L4 / Mac | **0.84** / 1.30 | **0.76** / 1.56-1.59 |
| pose ms per frame, L4 / Mac | 8.21 / 28.3 | 9.40 / 30.4 |
| identity wait ms per frame, L4 / Mac | 4.06 / 23.4 | 4.41 / 32.3 |
| host waiting on the models, L4 / Mac | 0.0 / 32.1 ms | 0.0 / 45.0 ms |
| realtime: the live lane's share of frames | 54.6 % / 54.0 % | 98.4 % / 100 % |
| realtime: L2 intervals | 195 / 200 | 1 / 0 |
| realtime: L1 latency p50 / max | 0 L1 events | 0.09 / 1.22 s; 0.32 / 0.96 s |
| realtime: L2 latency p50 | 995 / 1,143 s | — |
| realtime processing RTF | 3.65 / 3.69 | 1.00 / 1.00 |
| 감스트 F1 post / realtime | 0.810 / 0.805, 0.827 | 0.333 / 0.095, 0.690 |

- All five models ran on CUDA (ONNX Runtime `device: cuda`, branch code; a CPU fallback is refused).
- **Post keeps up; realtime does not on 관제탑.** Realtime's pose calls carry 2.3-2.8 frames (post 8), because frames
  arrive one at a time; L2 forks run in the same host process. The host is the limit: Python stages per frame on
  관제탑 are Store 5.49 ms, rules 5.56 ms, pose pre/post-processing + transfer + tracker 7.19 ms, binding 1.96 ms (2-3x
  the Mac's on this Xeon), and the GPU was 31-34 % busy.
- 관제탑 realtime ≈ post on 감스트 (31 vs 32 matched) but the matched events are L2 corrections 17-19 min late (p50);
  everyone F1 0.70 / 0.68 vs 0.81.

### 2.5 Conclusion (the owner's, 2026-11-30)

**Realtime equal to post needs hardware that keeps up. L2 and stitching are safety nets, not the main answer.** The
evidence: every software fix on this Mac (#384, #386) made each boundary lose less, but the boundaries come from the
per-person cost, and the count still depended on where they fell (0.261 / 0.273 on two runs of one setting). Where the
machine kept up (맨까송 on the L4: 0-1 L2 intervals, L1 p50 0.09-0.32 s) there were almost no boundaries to lose who
at. The settling-lane design of #384 (해석 6, section 5: an uninterrupted final lane, L1 provisional) stays an option; it changes
decision 41 and was not chosen. Decision 72.

### 2.6 Open issues

| issue | evidence |
|---|---|
| 맨까송 identity instability | the same L4 realtime setting twice: 0.095 (1 / 5) and 0.690 (10 / 13); post Mac 0.600 vs L4 0.333 (named 감스트 9 vs 4, found by anyone 12 vs 10). Identity models on the CPU gave the L4's result exactly (not their device); confident joints agree (p95 0.003), uncertain ones differ (p95 0.18) between CoreML and CUDA: a cause by elimination, not proven (the all-CPU reference stalled at 16 s, not diagnosed). |
| Python host bottleneck on the GPU | host waited 0.0 ms on the models, GPU 31-34 % busy, Python stages 2-3x the Mac's (2.4) |
| small realtime batches | realtime pose calls 2.3-2.8 frames vs post 8 (맨까송: 711 / 867 calls vs 253; pose busy 43 s vs 36 s) |
| identity models on the CPU on the Mac | SCRFD 137 ms, LVFace 76 ms, PersonViT 122 ms a call, 4-5 cores each, the ANE unused; face and body slow each other (SCRFD 89 ms with the body model off) |
| scene-cut who resolution | an event that starts before the 184.70 s cut and ends after it takes who from after the cut (resolution by end time): 183.53 s and 184.60 s became 감스트 wrongly in two 관제탑 stitch runs (truth and post: another person). The fix is a resolver rule (the person before the cut); not done. |

## 3. Number corrections and why

| number | was | is | why |
|---|---|---|---|
| 관제탑 realtime F1 (#383's first run) | 0.610 (18 / 20) | **0.408** (10 / 10 / 39) | #383's scorer counted every event in the pose dump; in realtime that includes events the Store dropped (L2 pre-rolls, the live lane's inside a range L2 owns, one event seen by two lanes): 132 events, of which the Store kept 60. Scored by what the Store kept (lesson 110). 맨까송 agreed either way (0.381). |
| 관제탑 GAMST post (the comparison's control) | 0.889 (36 / 42) | **0.860** (37 / 47 / 39) | 0.889 is post with the binding setup before identity recall (#379's). At the settings realtime uses (#381: SCRFD, chosen thresholds) post is 0.860, as the identity-recall document says. |
| 관제탑 realtime, #384 defaults | 0.747 (28 / 36), reported as the result | **0.747 is a lower bound** | #384's report held 1,343 of the 2,015 binding events its dump recorded: L2 chains' records were not handed to the run's hook, and the final Store read keeps at most 20,000 records per capability. Per-frame recall from the report 0.624, from the dump 0.907. The action F1 cannot be re-scored (the dropped exemplar records are not in the dump as the Store kept them). #386's `_hand_on` hands L2 records on; its reports are complete (2,071 of 2,071). #386 is not merged. |
| "Claude Code 2 fps ≈ GAMST (0.88 vs 0.89)" (#383's 한 줄) | about equal | Claude 0.878 **above** GAMST post 0.860 | follows from the second row |

## 4. Next steps, ranked

1. **Identity models to CoreML on the Mac, the same weights.** SCRFD, LVFace and PersonViT on CoreML (GPU or the idle
   ANE) instead of the CPU. Gate: embeddings equal to the CPU's (FP16 can move them) and the same F1, before anything
   else. Accuracy first: no smaller model (decision 5).
2. **Bigger realtime batches and less host work.** Let the live lane batch like post (8 frames) when it is behind, and
   cut the Python stages that limit the L4 (Store 5.5 ms, rules 5.6 ms, pre/post-processing 7.2 ms per frame on 관제탑).
3. **맨까송 identity instability.** Make the binding robust to small pose differences (0.095 / 0.690 on one setting;
   0.600 / 0.333 across devices), judged by per-frame identity and action F1; diagnose the stalled all-CPU reference.
4. **A GPU deployment profile.** `device: cuda` for all five models (#385's branch), the two environments, refusal of a
   CPU fallback, and the measured L4 price, as a profile people can pick.

The scene-cut resolver rule (2.6) is a small fix that can go with step 3.

## 5. PR status

| PR | state | carries |
|---|---|---|
| #383 | Draft | the comparison harness and numbers (corrected 2026-11-30) |
| #384 | **merged** 2026-11-30 (KST) | the fixes, re-read backlog, stage timing, lessons 109-116 |
| #385 | Draft | ONNX `device: cuda`, `scripts/gpu_gcp/`, lessons 120-123 |
| #386 | Draft | identity stitching, `_hand_on` (complete reports), lessons 124-127 |
| this PR | Draft | this document, decisions 68-73, lessons 128-132 |

Lessons 117-119 are unused (#385 left them to #386, which numbered from 124).

## 6. Cost ledger

| item | USD | KRW | basis |
|---|---|---|---|
| Gemini Live (Vertex, project `songsuro`), 28 billed runs incl. failed and re-run ones | **3.91** (3.9075) | 5,471 | usage metadata × list price (#383); one stopped run unrecorded, ≤ $0.01 |
| GCP L4 VM `g2-standard-8` + 1 L4 + 100 GB disk + IP, to 19:20 UTC 2026-11-29 | **≈ 1.86** | ≈ 2,604 | 2.13 h × $0.872 per hour, catalog price; **not the bill** (#385 5) |
| GCP L4 after that | **+0.87 per hour** while the VM runs | +1,221 per hour | the guard (`--max-run-duration=6h`, DELETE) deletes the VM and disk at about 23:12 UTC 2026-11-29; at that point the total would be ≈ $5.2 |
| Claude Code arm, 10 subagent runs | **17.69** list price | 24,766 | Anthropic list price × transcript usage; billed under the plan |
| **total so far** | **≈ 23.46** (with the GCP figure to 19:20 UTC) | ≈ 32,841 | (계산) |

**GCP resources the owner still has to delete** (my delete commands were refused by the session's permission
classifier; #385 5). Whether the guard has already deleted the VM was not checked here (no hosted calls):

| resource | where |
|---|---|
| VM `gamst-rt-l4` | `songsuro`, us-central1-a |
| boot disk `gamst-rt-l4` (100 GB pd-balanced) | us-central1-a |
| firewall rule `gamst-rt-allow-ssh` | network `gamst-rt-net` |
| subnet `gamst-rt-subnet` (10.201.0.0/24) | us-central1 |
| VPC network `gamst-rt-net` | global |
| project metadata item `ssh-keys` (one public key; the project had none before) | project `songsuro` |

```
G=~/google-cloud-sdk/bin/gcloud
$G compute instances delete gamst-rt-l4 --project songsuro --zone us-central1-a --delete-disks=all --quiet
$G compute firewall-rules delete gamst-rt-allow-ssh --project songsuro --quiet
$G compute networks subnets delete gamst-rt-subnet --project songsuro --region us-central1 --quiet
$G compute networks delete gamst-rt-net --project songsuro --quiet
$G compute project-info remove-metadata --project songsuro --keys=ssh-keys
```

The check commands are in #385's document, section 5. The guard does not delete the network, subnet, firewall rule or
the `ssh-keys` item.

## 7. Owner decisions of these days

Recorded in [decision-log-2026-11-26.md](decision-log-2026-11-26.md), rows 68-73: the corrected #383 numbers (68),
merging #384 (69), GCP for hardware (70), YOLO does not replace face embedding (71), realtime needs hardware with L2 as
a safety net (72), promo videos post-based and simple with three few-shot cases (73). Lessons:
[lessons-2026-11-26.md](lessons-2026-11-26.md) 128-132.
