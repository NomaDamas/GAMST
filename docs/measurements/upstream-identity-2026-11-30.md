# Who did it, decided once upstream: one person-track lane per input (2026-11-30)

Branch `feat/upstream-identity`. Measured on this Mac (Apple M2 Pro, 10 cores, CoreML GPU for RTMW and YOLOX, SCRFD +
LVFace + PersonViT on the CPU) against the owner's truth v2 (`docs/ground-truth/2026-11-28/v2/`), scored as #384 and
#386 (`gamst.eval.multi_person`, 0.5 s, the example ranges left out, F1 of the events the Store kept, who from the
stored bindings). Configuration of every run: #384's (RTMW-l 384x288 + YOLOX-m, SCRFD + LVFace + PersonViT, face 0.15 /
reject 0.10, reject_after 2, body 0.85, reach_back, `감스트.person.json`; 관제탑 the rule + 7 examples in search mode,
맨까송 the punch rule), now with `--identity upstream` (the default). Every run went through `try-it/guard.sh` with
`GAMST_SPILL_FLOOR_GB=5`; free disk and `uptime` load before and after each run are in section 8. Every number below is
measured; one run per row.

> **정정 (2026-12-01, 채점 버그):** 이 문서의 실시간 숫자는 `exemplar.ended`를 (트랙, 번호)로 짝지은 채점으로 쟀습니다.
> 위쪽 레인 구조에서는 L1과 모든 L2 구간이 같은 트랙 번호를 쓰고 레인마다 번호를 1부터 세므로, 한 키에 끝이 2–5개 생겨
> 사건이 4–10초 늘어났습니다. (트랙, 시작)으로 짝지어 다시 채점한 값(`docs/measurements/counting-gaps-analysis-2026-12-01.md`
> 표 5·6): 2라운드 관제탑 실시간 0.721 → **0.828** (36/48), 0.705 → **0.818** (36/49) = post 0.818; 맨까송 실시간 2회
> 0.424 → **0.485** (8/17) = post. 1라운드 관제탑 실시간 0.771 → 0.810, 0.667 → 0.696; 맨까송 0.452 → 0.516, 0.333 → 0.417;
> 대비책 규칙 0.485 → 0.545. post 숫자는 바뀌지 않습니다. **위쪽 레인에서 실시간 = post입니다.** 아래 "관제탑 실시간이 6개 덜
> 맞힘(원인 미확인)"은 이 채점 버그였습니다. 고친 채점: `gamst.eval.multi_person.occurrences`(트랙, 시작),
> `gamst.counting.event_rows`(키에 트랙 추가).
> **L2 구간 수도 정정:** 관제탑 "64"는 보고서 목록의 상한(`deque(maxlen=64)`)이었습니다. 실제로 끝난 구간은 1라운드 136 / 121,
> 2라운드 156 / 148(`catch_up.done`)입니다. "185(#384) → 64"가 아니라 "185 → 136 / 121"(1라운드)입니다. 관제탑 행의 "L2가
> 차지한 시간"과 "L2 경계에서 39–227초"는 마지막 64개 구간(303.9초 이후)만으로 계산한 값입니다. 보고서는 이제
> `catch_up.intervals`에 모든 구간 수를 적습니다.

## 요약 (2라운드, 2026-12-01; 사장님 승인 후)

| 감스트 F1 (맞음/말함/정답) | 맨까송 | 관제탑 |
|---|---|---|
| 옛 post (Main) | 0.600 (9/14/16) | 0.860 (37/47/39) |
| 1라운드 새 post / 실시간 | 0.452 / 0.452, 0.333 | 0.753 / 0.771, 0.667 |
| **2라운드 새 post** | **0.485** (8/17/16) | **0.818** (36/49/39) |
| **2라운드 새 실시간 1회 / 2회** | **0.485 / 0.424** | **0.721 / 0.705** |

- **고친 것:** (1) 움직임으로 옮긴 상자가 검출 사이에 커지지 않게(마지막 검출 크기의 0.9–1.1), 모양이 바뀐 같은 사람은 같은 트랙
  번호를 유지(관제탑 28번), 동작 중간에 번호가 바뀌면 열린 창을 물려받음. 관제탑의 1초 리듬 가짜 사건이 없어지고 모두의 F1이
  옛 post와 같아졌습니다(0.795 vs 0.800). (2) 결정 74: 사진도 감스트, 한 사람이 동시에 두 트랙에 있을 수 있음. 다만 두 번째
  트랙은 자기 얼굴 0.5 이상일 때만(몸만으로는 안 됨). 0.15로 다 허용했더니 관제탑에서 다른 사람이 감스트가 되어 0.727로
  떨어졌습니다(측정). (3) 위쪽 레인을 자기 스레드·이벤트 루프로: 실시간 밀림 p50 0.7–1.0초 → 0.2–0.27초, 실시간 얼굴 점수
  수가 post와 같아졌습니다(맨까송 158/164 vs 157, 관제탑 956/952 vs 950). (4) #388(얼굴·몸 CoreML) 병합.
- **사람 확인:** 실시간과 post가 같습니다(관제탑 P/R 0.994/0.807 vs 0.993/0.790). 사진 박스를 감스트로 세면 맨까송 post
  0.951/0.762입니다. 사진 트랙에서 나온 동작 사건은 모든 실행에서 0입니다.
- **목표(새 post ≥ 옛 post)는 아직 아님.** 남은 차이는 누구가 아니라 **세기**입니다. 맨까송의 남는 감스트 사건은 펀치가 아닌
  감스트의 다른 동작이고(옛 post에도 같은 종류), 관제탑 실시간은 post보다 6개를 덜 맞혔는데 L2 경계와 상관이 없습니다(원인 미확인).
  자르기 배율 1.1은 맨까송 post 9/18(1회)로 좋아 보이지만 관제탑에서 안 쟀으므로 기본값은 1.25로 둡니다.

## 요약 (1라운드, 2026-11-30)

**무엇을 만들었나.** 사람을 찾고 누구인지 정하는 일을 입력마다 하나뿐인 위쪽 레인(`person_tracks`)으로 옮겼습니다. 이 레인은
끊기지 않습니다. 사람 찾기(YOLOX, 500 ms마다), 매 프레임 움직임 추적(median flow + OC-SORT 번호), 누구인지(얼굴·몸, 기존
`person_binding` 규칙 그대로)를 합니다. 프레임마다 `{track_id, 상자}`를 표(TrackTable)에 씁니다. 아래의 포즈 레인(L1, 모든
L2 구간, post)은 그 상자를 그대로 잘라 포즈를 구합니다. 자기 사람 찾기·추적기·누구인지는 없습니다. 그래서 L2 구간은 같은
`track_id`와 같은 사람을 **매칭이나 넘겨받기 없이** 물려받습니다. 상자 겹침으로 정체를 정하는 곳은 없습니다. #386의
이음(stitch)은 이 구조에서는 필요 없습니다.

**사장님 규칙(대비책).** 위쪽 레인 자신이 5초 넘게 밀려 끊어야 할 때만 씁니다. 따라잡기는 끊기 전 마지막으로 얼굴이 감스트를
확인한 프레임의 2.5초 전부터 다시 읽습니다(최대 15초 전). 같은 증거로 누구인지를 다시 정하고, 밀린 구간의 트랙만 씁니다.

**L1이 따라가면 L2 없음.** L2는 1초 넘게, 1초 동안 계속 밀리고 줄지 않을 때만 생깁니다. 위쪽 레인을 기다리는 시간은 밀림으로
치지 않습니다. 시험으로 확인했습니다.

**자원 예산.** `--cpu-share`(CPU 모델의 스레드 수 제한), `--nice`, `--l2-nice`(L2 작업자는 기본 nice 10)를 둡니다.
`get_pipeline`과 보고서에 나옵니다.

### 결과 (감스트 F1, 저장소에 남은 사건 기준; 맞음/말함/정답)

| | 맨까송 | 관제탑 |
|---|---|---|
| 옛 post (Main, #384) | 0.600 (9/14/16) | 0.860 (37/47/39) |
| #384 실시간 | 0.261 / 0.273 | 0.747 (하한) |
| #386 이음 실시간 | 0.222–0.445 | 0.819–0.857 |
| **새 post** | **0.452** (7/15/16) | **0.753** (35/54/39) |
| **새 실시간 1회** | **0.452** (7/15/16) | **0.771** (32/44/39) |
| **새 실시간 2회** | **0.333** (4/8/16) | **0.667** (23/30/39) |

- **레인 사이 정체 유실은 없어졌습니다.** 모든 레인이 같은 트랙 번호를 씁니다. 맨까송 실시간 1회는 post와 **같은 7/15**였습니다.
  프레임 손실은 모든 실행에서 0입니다. 관제탑 L2 구간은 185개(#384)에서 64개로 줄었습니다. L2 지연 p50은 1,311초에서
  577–817초로 줄었습니다.
- **그러나 새 post가 옛 post보다 낮습니다**(맨까송 0.452 vs 0.600, 관제탑 0.753 vs 0.860). 원인은 두 가지입니다(측정):
  1. **포즈 관절점 없이 상자만으로 얼굴을 찾습니다.** 맨까송에서는 감스트가 벽의 자기 사진 앞에 등을 돌리고 서 있을 때, 사진이
     감스트로 묶여 실제 감스트(5.6–6.5초 펀치)를 가져갔습니다. 얼굴이 더 잘 맞는 상자에 가도록 고쳐 0.333→0.452가 되었습니다.
     사진을 픽셀 정지로 거르는 규칙은 측정해 보니 구분이 안 되어(사진은 최대 0.5초 정지, 관제탑의 실제 사람은 최대 7.9초 정지)
     넣지 않았습니다.
  2. **관제탑에서 1초 리듬의 가짜 감스트 사건**(82, 83, 84초; 268.5–271.5초). 팔을 벌린 한 사람에게 검출기가 넓은 상자와 좁은
     상자를 번갈아 주고, OC-SORT가 0.5초마다 새 트랙 번호를 줍니다. 트랙마다 셈이 새로 시작되어 같은 동작을 다시 셉니다
     (말함 54 vs 옛 47). 옛 경로에서는 관절점 상자가 둘을 이어 주었습니다. 다음 단계는 검출 때 상자 모양이 바뀌어도 같은
     트랙을 유지하는 것입니다(측정 안 함).
- **실시간 2회의 차이는 위쪽 레인의 얼굴 점수입니다.** 위쪽 레인은 계산으로는 따라갑니다(프레임당 7–18 ms, RTF 0.22–0.55).
  그러나 같은 이벤트 루프를 포즈 레인과 L2가 함께 써서 p50 0.7–1.0초, 최대 2.2–3.9초 밀립니다. 300 ms 넘게 밀리면 점수를
  기다리지 않으므로 얼굴 점수가 post의 1,036개(관제탑)에서 686 / 522개로 줄었습니다. 맨까송은 179개에서 119 / 77개입니다.
  감스트 인식률(프레임)도 0.783에서 0.781 / 0.707로, 0.696에서 0.677 / 0.458로 내려갔습니다. #388(얼굴·몸 모델 CoreML)로
  CPU가 비면 이 부분이 줄어들 것입니다(측정 안 함).
- **대비책 규칙의 효과**(맨까송, 위쪽 레인을 29–37초에 일부러 늦춤, 각 1회): 규칙대로 시작(감스트 확인 2.5초 전)하면 감스트 F1
  0.485, 인식률 0.748입니다. 1초 전부터만 다시 읽으면 0.160, 0.526입니다. 따라잡기 구간 안의 인식률은 0.857 vs 0.845입니다.
- **부하**(맨까송, CPU 소모 프로세스 4개를 함께 돌림. 다른 에이전트의 작업으로 시스템 부하가 최대 60까지 올라가 섞여 있음):
  소모 프로세스만 돌리면 71,245 ops/s입니다. GAMST를 함께 돌리면 기본 예산에서 46,303(−35 %), 예산(`--cpu-share 0.5 --nice 5
  --l2-nice 15`)에서 54,352(−24 %)입니다. GAMST 쪽 벽시계는 혼자 97–110초, 부하와 함께 기본 340초, 예산 230초였습니다.
  부하 중에는 위쪽 레인이 16초 넘게 밀려 대비책이 2번 쓰였고, 프레임 손실은 0이었습니다.
- **스위트:** host는 알려진 3개 오류(test_streaming_semantic, test_watch, test_yoloe)만 남습니다. numpy 없는 환경의 실패는 Main의
  목록과 이름이 같습니다(7절).


### 구조: 전 (old, `--identity lanes`) vs 후 (new, `--identity upstream`, 기본값)

```
전 (old): 레인마다 사람 찾기·추적·누구인지를 따로 함. 끊긴 곳에서는 상자 겹침으로 넘겨받음.

 camera ─┬─> [L1 pose lane]  YOLOX ─ 추적기 ─ RTMW ─ person_binding ─ 규칙 ─ 셈   (track "person-3")
         │        │ cut (밀림)
         │        └─> [L2 interval] YOLOX ─ 새 추적기 ─ RTMW ─ 새 person_binding ─ 규칙 ─ 셈 (track "person-1@51230")
         │              ▲ 누구인지 = 끊긴 프레임의 상자 겹침으로 넘겨받기 (handover), #386: 경계 프레임 상자+관절로 잇기 (stitch)
         └─ (post: 끊김 없음, L1 하나)

후 (new): 사람은 위에서 한 번만 찾고 계속 따라감. 아래 레인은 그대로 물려받음.

 camera ──> [person_tracks]  (입력마다 하나, 절대 끊지 않음)
               YOLOX (500 ms마다) + 매 프레임 움직임 추적 (median flow) + OC-SORT 트랙 번호
               + 누구인지 (얼굴 SCRFD+LVFace, 몸 PersonViT; person_binding 그대로)
               ──> TrackTable: 프레임마다 {track_id, box}      ──> vision.person_binding 기록 (Store)
                        │ 같은 상자, 같은 track_id
          ┌─────────────┴──────────────┐
          v                            v
 [L1 pose lane] RTMW(그 상자) ─ 규칙 ─ 셈   [L2 interval] RTMW(같은 상자) ─ 규칙 ─ 셈
   track "person-3", 감스트                 track "person-3", 감스트   (매칭·넘겨받기 없음)

 post = 같은 person_tracks를 모든 프레임 순서대로 (점수를 기다림) + pose 한 줄.
 person_tracks 자신이 5초 넘게 밀리면(대비책): 끊기 전 마지막으로 얼굴이 감스트를 확인한 프레임의 2.5초 전부터
 (최대 15초 전) 다시 읽어 누구인지를 같은 증거로 다시 정하고, 밀린 구간의 트랙만 TrackTable에 씀.
```

## 1. What was built

**The upstream person-track lane** (`gamst/providers/person_tracks.py`, module `person_tracks`, one per input, its own
lane with `backlog: spill`, never cut except by the fallback below):

- **Boxes.** The pose model's own person detector (YOLOX-m, a `detector_only` RTMW worker: `RTMWModels.detect`) every
  `det_every_ms` (500, as before), and at once on a frame without a box. Between detections every box of the frame before
  moves with the image: median optical flow of an 8 x 8 grid of points in the box (OpenCV pyramidal Lucas-Kanade on the
  frame scaled to 640 px wide, points kept only when followed back to within 2 px; the box scales by the median change of
  distances between them, bounded to 0.9-1.1 per frame). A box whose points cannot be followed is dropped until the next
  detection. Track ids: OC-SORT over these boxes, frame by frame (as before over the pose model's boxes). Every frame's
  `{track_id, box, detected}` goes into the run's `TrackTable`.
- **Who.** `PersonTracks` is a `PersonBinding` over box-only poses, so every rule of the binding is unchanged
  (thresholds, retroactive first binding, `reach_back`, one person on one track at a time, scene cuts, anonymous persons,
  enrolment while it runs). Body crop: the box. Face: the box's upper part goes to the face worker, whose SCRFD picks the
  face nearest where the box's head would be (`pick='upper'`); the lane then keeps that face only if it sits better in this
  box than in any other box of the frame (`head_cost`): a person standing in front of someone, or of a photo, never takes
  their face (lesson 141).
- **Records.** The binding's own capability and contract (`vision.person_binding`), so `count_events(who=...)`,
  `get_timeline`, the HUD and the scorers read it as before; each track entry also carries its box and whether it was
  detected on that frame.
- **Keeping up (realtime).** Each frame measures its lag (the input's newest frame minus this frame). Below 300 ms it
  waits for the face and body scores it asked for (as post does); above, scores are decided on when they come back; above
  1 s faces and bodies are looked at half as often; above 2 s the detector runs every 1 s. The tracker runs on every frame.

**The pose lane** (`RTMWPosePlugin(tracks=...)`): each frame waits for its entry in the TrackTable, crops exactly those
boxes (`RemoteRTMW.infer_batch(boxes=...)`: the worker neither detects nor tracks), and gives each pose the entry's
`track_id` (`track_scope: run`, the same id in every lane) and who as the upstream binding knows it now. A box the tracker
moved between detections is cropped 1.25 x larger about its centre, as the old path grew the box around the last
keypoints (lesson 142); a detected box as it is. Its L2 intervals are forks of the pose lane only (pose, channels,
exemplar, repetition): no detector, tracker or binding in them. The counter (`TrackExemplar`) keeps upstream track ids
as they are (no `@<ns>` renaming in forks), so the safety net between lanes keys by track.

**When L2 runs at all.** (a) The pose lane is behind only by frames it could already process: frames whose boxes the
upstream lane has not written yet are waited for, not cut (`ready_ms`). (b) `sustain_ms` (1 s for the pose lane): a lane
is cut only after it has been more than `lag_ms` behind for that long and its lag did not fall meanwhile; a lane that
keeps up on average starts no L2 (beyond 4 x `lag_ms` it is cut at once). Tests: `test_no_l2_while_the_pose_lane_keeps_up`,
`test_a_moment_s_stall_starts_no_l2_when_a_real_backlog_is_asked_for`,
`test_waiting_for_the_upstream_lane_is_no_backlog_of_the_pose_lane`.

**The owner's fallback rule** (only if the upstream lane itself must be cut: more than 5 s behind for 1 s). The lane jumps
to its newest frame; a catch-up worker (a fork of it: the same detector, scorer and registry of persons, a fresh tracker,
track ids `...:l2.<ms>:person-N`) re-reads from `catch_up_from(start)`: 2.5 s (`catch_up_lead_ms`) before the last frame
before the cut on which an enrolled person was confirmed by face, the earliest of them when several are enrolled, never
earlier than 15 s (`catch_up_cap_ms`) before the cut. It writes tracks only for the skipped frames (the backlog); its
pre-roll is evidence only. The pose lanes wait for those frames (`TrackTable.hold`). **What the cap means:** evidence
older than 15 s before the cut is not read again; a person last confirmed earlier than that is found again only by faces
inside those 15 s or after the cut, and a cut with nobody confirmed in the window starts the worker at the cap. Nothing is
handed over by boxes (`snapshot()` has no boxes). Tests: `test_the_catch_up_starts_before_the_last_face_that_confirmed_the_person_and_is_capped`,
`test_the_upstream_lane_falls_behind_its_catch_up_starts_before_the_last_face_and_writes_the_backlog`.

**Post** runs the same `person_tracks` lane over every frame in order, waiting for every score, then the pose lane: the
same code decides identity in both timings.

**Old path for comparison:** `--identity lanes` (each pose lane detects, tracks and binds; handover by box overlap). A run
whose realtime pose choice falls back to MediaPipe also goes back to it (MediaPipe has no upstream boxes).

**#386's stitching is unnecessary in this design.** It linked L1 and L2 pieces of a person at boundary frames by box
overlap and joints, because each lane had its own tracks. Here every lane has the upstream lane's tracks; there are no
pieces to link. #386 is not merged and nothing of it is in this branch except `Pipeline._hand_on` (L2 records reach the
run's hook, so reports are complete).

**Resource budget** (`gamst/resources.py`; `--cpu-share`, `--nice`, `--l2-nice`; `get_pipeline` and every report say it
under `resources`): `cpu_share` bounds the intra-op threads of every ONNX Runtime CPU session (and the BLAS/OpenMP
threads) to floor(cores x share / 2) (two CPU model workers: face, body); `nice` lowers every model worker's OS priority,
`l2_nice` (default 10) every L2 worker's. macOS has no per-process GPU share; GAMST's GPU use is bounded by how many GPU
workers run (live pose, detector, L2 pose, which exists only on a real backlog).

## 2. Results: post and realtime twice per clip (`--identity upstream`, commit 98fb6a8 code)

| run | 감스트 F1 (matched/said/truth) | everyone F1 | lost | L2 intervals | L2 share of time | L1 share of frames | L1 latency p50/max | L2 latency p50/max | identity P / R | wall s (RTF) |
|---|---|---|---|---|---|---|---|---|---|---|
| up_man_post | 0.452 (7/15/16) | 0.524 (11/26/16) | 0 | 0 | 0.0 | 1.0 | — | — | 0.984 / 0.696 | 152.6 (2.27) |
| up_man_rt1 | 0.452 (7/15/16) | 0.488 (10/25/16) | 0 | 14 | 0.616 | 0.416 | 1.55 / 2.49 s (n=12) | 19.18 / 23.22 s (n=13) | 0.982 / 0.677 | 97.0 (1.44) |
| up_man_rt2 | 0.333 (4/8/16) | 0.450 (9/24/16) | 0 | 13 | 0.674 | 0.355 | 2.11 / 3.16 s (n=7) | 20.88 / 31.73 s (n=17) | 0.990 / 0.458 | 109.7 (1.63) |
| up_gwan_post | 0.753 (35/54/39) | 0.725 (58/99/61) | 0 | 0 | 0.0 | 1.0 | — | — | 0.996 / 0.783 | 1028.6 (1.97) |
| up_gwan_rt1 | 0.771 (32/44/39) | 0.722 (57/97/61) | 0 | 64 | 0.477 | 0.29 | — | 577.39 / 1092.48 s (n=107) | 0.994 / 0.781 | 1631.9 (3.12) |
| up_gwan_rt2 | 0.667 (23/30/39) | 0.724 (55/91/61) | 0 | 64 | 0.496 | 0.164 | — | 817.25 / 1291.64 s (n=98) | 0.973 / 0.707 | 1835.4 (3.51) |

| run | upstream ms/frame | upstream RTF | lag p50 / p95 / max ms | detections | waited / not waited frames | slow scoring / slow detection frames | faces scored | jobs (replaced, stale) | pose waited for tracks (s) | detect / flow / track / binding / waiting for scores (s) | upstream cuts |
|---|---|---|---|---|---|---|---|---|---|---|---|
| up_man_post | 37.99 | 1.139 | — / — / — | 245 | 2013 / 0 | 0 / 0 | 179 | 379 (None, 4) | 3.2 | 10.5 / 4.9 / 0.8 / 76.5 / 75.7 | 0 |
| up_man_rt1 | 18.47 | 0.554 | 701 / 1702 / 2603 | 245 | 84 / 1929 | 534 / 48 | 119 | 495 (283, 19) | 16.7 | 19.8 / 6.9 / 1.3 / 37.2 / 36.6 | 0 |
| up_man_rt2 | 17.81 | 0.534 | 1034 / 2669 / 3270 | 233 | 45 / 1968 | 1040 / 372 | 77 | 532 (357, 50) | 21.5 | 20.4 / 8.2 / 1.7 / 35.8 / 35.3 | 0 |
| up_gwan_post | 34.48 | 1.034 | — / — / — | 1046 | 15670 / 0 | 0 / 0 | 1036 | 2550 (None, None) | 0.2 | 63.5 / 38.0 / 6.3 / 540.1 / 531.1 | 0 |
| up_gwan_rt1 | 13.02 | 0.391 | 667 / 1667 / 2200 | 1044 | 647 / 15023 | 3392 / 153 | 686 | 2384 (1053, 159) | 87.8 | 107.5 / 60.8 / 11.8 / 203.9 / 195.0 | 0 |
| up_gwan_rt2 | 7.51 | 0.225 | 933 / 3000 / 3867 | 973 | 186 / 15484 | 8053 / 2490 | 522 | 2105 (1159, 252) | 121.2 | 156.6 / 70.4 / 14.2 / 117.6 / 110.1 | 0 |

- Columns: 감스트 F1 and everyone F1 of the events the Store kept (who from the stored bindings), scored as #384 / #386;
  `lost` frames; L2 intervals of the pose lane; the share of the clip's time L2 intervals owned; the share of frames the
  live pose lane processed; latency from the event's end to when the Store had it (L1, L2); per-frame identity of 감스트
  (truth v2 boxes, "one of", IoU 0.5); wall seconds and wall / clip. Upstream: ms per frame of the lane's own work (its
  waits for scores included), that over the clip's span, how far behind its input it was, detections, frames that waited
  for their scores or not, frames at half cadence, face embeddings, scorer jobs (replaced by a newer crop, stale), how long
  pose lanes waited for its boxes, the stage times, and its own cuts (fallback). L1 latency on 관제탑 is "—" as in #384:
  the live lane's few events have no commit time in the report.
- **Comparison** (the brief's references): post on Main 0.860 / 0.600; #384 realtime 0.747 (lower bound, its report was
  incomplete) / 0.261-0.273; #386 stitch 0.819-0.857 / 0.222-0.445.
- **Identity across lanes.** Every pose lane crops the same boxes and keeps the same track ids; the realtime runs' stored bindings
  are `face`, `body`, `scene_cut` and `continuation` ones only: none is `handover`, `l2` or `stitch`. 맨까송 realtime 1 kept the same 감스트 events as post (7 / 15). Frames lost:
  0 in every run. On 관제탑 the pose lane was cut 64 times (#384: 185), its L2 corrections came p50 577 / 817 s late (#384:
  1,311 s).
- **Post is below the old post on both clips.** 맨까송 0.452 vs 0.600, 관제탑 0.753 vs 0.860. Causes, measured:
  1. *Faces from boxes.* Without pose keypoints the face is looked for in the box's upper part. On 맨까송 the real 감스트,
     back to the camera in front of a framed photo of himself, lost 5.6-6.5 s to the photo (the photo's track held 감스트;
     one person is on one track at a time). Giving a face only to the box it sits best in (`head_cost`) raised 맨까송 post
     from 0.333 to 0.452 (development runs of the same clip: the first post at 13:45 and `d2_man_post`).
  2. *Track ids that follow the box's shape.* On 관제탑 a person with spread arms gets a wide or a narrow box at alternate
     detections; OC-SORT gives the other shape a new id every 0.5 s (person-19 / person-27 at 81-84 s, person-47 / person-48
     at 266-272 s) and each new track's counter completes the movement again: a 1 s rhythm of 감스트 events the truth does not
     have (54 said against 47 in the old post; matched 35 vs 37). The old path's keypoint boxes bridged the two shapes. Not
     fixed here.
- **Realtime vs post.** The upstream lane's own work fits easily (7-18 ms per frame, RTF 0.22-0.55), but it shares the
  host's event loop with the pose lane and its L2 chains and ran p50 0.7-1.0 s, at most 2.2-3.9 s behind. Above 300 ms it
  stops waiting for scores and halves its face cadence, so it scored 686 / 522 faces against post's 1,036 on 관제탑 (맨까송:
  119 / 77 against 179); per-frame identity recall followed (관제탑 0.781 / 0.707 vs 0.783; 맨까송 0.677 / 0.458 vs 0.696),
  and with it 감스트 F1 run to run.

## 3. The upstream lane's keep-up

From the second table of section 2: the lane never lost a frame and was never cut in the six main runs; its own work is
7.5-18.5 ms per frame in realtime (detection 20-157 s, flow 7-70 s, tracker 1-14 s, the binding 36-204 s over a run) and
34-38 ms in post, where it waits for every score (531 s of 540 s of binding time on 관제탑). Its lag in realtime is the
event loop's: the lane is busy 22-55 % of the clip yet 0.7-1.0 s behind at p50. The pose lanes waited 17-121 s in total for
its boxes. Moving the face and body models to CoreML (#388) frees the CPU the scorer used; moving the upstream lane to its
own process would free the event loop (not done, not measured).

## 4. The owner's fallback rule (맨까송 realtime, the upstream lane slowed by 120 ms per frame at 29-37 s, one run each)

| run | 감스트 F1 (matched/said/truth) | everyone F1 | lost | L2 intervals | L2 share of time | L1 share of frames | L1 latency p50/max | L2 latency p50/max | identity P / R | wall s (RTF) |
|---|---|---|---|---|---|---|---|---|---|---|
| up_fb_rule | 0.485 (8/17/16) | 0.486 (9/21/16) | 0 | 9 | 0.717 | 0.304 | 3.45 / 4.13 s (n=3) | 41.22 / 69.86 s (n=18) | 0.992 / 0.748 | 153.0 (2.28) |
| up_fb_ctrl | 0.160 (2/9/16) | 0.450 (9/24/16) | 0 | 9 | 0.614 | 0.406 | 29.88 / 48.54 s (n=5) | 31.26 / 59.16 s (n=19) | 0.988 / 0.526 | 131.2 (1.95) |

| run | upstream ms/frame | upstream RTF | lag p50 / p95 / max ms | detections | waited / not waited frames | slow scoring / slow detection frames | faces scored | jobs (replaced, stale) | pose waited for tracks (s) | detect / flow / track / binding / waiting for scores (s) | upstream cuts |
|---|---|---|---|---|---|---|---|---|---|---|---|
| up_fb_rule | 15.43 | 0.266 | 1001 / 3671 / 16483 | 182 | 55 / 1102 | 597 / 182 | 48 | 290 (200, 25) | 31.9 | 18.1 / 4.1 / 0.8 / 17.8 / 17.6 | 3 |
| up_fb_ctrl | 11.45 | 0.254 | 1301 / 14281 / 16750 | 191 | 28 / 1460 | 871 / 629 | 58 | 366 (251, 31) | 10.0 | 26.4 / 6.0 / 1.2 / 17.0 / 16.6 | 2 |

| run | catch-up windows (start s, end s, re-read before the cut s) | 감스트 per-frame identity inside the windows (P / R) | 감스트 events inside the windows (matched / said / truth) |
|---|---|---|---|
| up_fb_rule (2.5 s before the last face, cap 15 s) | 30.5-36.2 (4.3), 36.4-52.8 (0.1), 56.1-62.4 (3.3) | 1.000 / 0.857 (563 tp, 94 fn) | 2 / 7 / 7 |
| up_fb_ctrl (re-read 1 s only: `catch_up_cap_ms=1000`) | 30.7-36.6 (1.0), 36.7-48.3 (0.1) | 1.000 / 0.845 (359 tp, 66 fn) | 1 / 7 / 5 |

- With the rule the whole run's 감스트 F1 was 0.485 against 0.160 for the 1 s control, per-frame recall 0.748 against 0.526.
  The windows differ between the two runs (the cuts fall where the lane happens to be), so the in-window counts compare
  unlike stretches; one run each.
- A cut right after another (36.4 s) re-reads only 0.1 s: the live lane's kept frames start at its own jump. The worker of
  the cut before it held that evidence; carrying it over is not done.

## 5. Budget and background load (맨까송 realtime; a stand-in for the owner's apps: 4 processes of single-threaded NumPy)

| run | 감스트 F1 (matched/said/truth) | everyone F1 | lost | L2 intervals | L2 share of time | L1 share of frames | L1 latency p50/max | L2 latency p50/max | identity P / R | wall s (RTF) |
|---|---|---|---|---|---|---|---|---|---|---|
| up_man_load | 0.308 (4/10/16) | 0.500 (10/24/16) | 0 | 6 | 0.913 | 0.101 | 6.99 / 6.99 s (n=2) | 118.25 / 238.92 s (n=22) | 0.988 / 0.614 | 339.5 (5.06) |
| up_man_loadb | 0.296 (4/11/16) | 0.615 (12/23/16) | 0 | 5 | 0.864 | 0.148 | 3.28 / 3.28 s (n=1) | 86.57 / 136.61 s (n=22) | 0.992 / 0.639 | 230.4 (3.43) |
| up_man_budget | 0.308 (4/10/16) | 0.571 (12/26/16) | 0 | 14 | 0.782 | 0.249 | 3.8 / 3.8 s (n=2) | 49.42 / 64.6 s (n=24) | 0.997 / 0.399 | 142.6 (2.12) |

| run | upstream ms/frame | upstream RTF | lag p50 / p95 / max ms | detections | waited / not waited frames | slow scoring / slow detection frames | faces scored | jobs (replaced, stale) | pose waited for tracks (s) | detect / flow / track / binding / waiting for scores (s) | upstream cuts |
|---|---|---|---|---|---|---|---|---|---|---|---|
| up_man_load | 41.49 | 0.472 | 2135 / 16149 / 16550 | 127 | 20 / 743 | 647 / 413 | 18 | 198 (164, 25) | 180.6 | 13.2 / 5.5 / 0.9 / 31.6 / 31.4 | 2 |
| up_man_loadb | 29.87 | 0.347 | 1902 / 6507 / 7074 | 146 | 31 / 749 | 552 / 378 | 18 | 184 (141, 24) | 84.2 | 12.8 / 4.0 / 0.7 / 23.3 / 23.0 | 2 |
| up_man_budget | 17.54 | 0.526 | 1102 / 2235 / 3103 | 240 | 32 / 1981 | 1148 / 213 | 80 | 574 (423, 55) | 29.8 | 29.0 / 6.2 / 1.2 / 35.3 / 34.9 | 0 |

| | stand-in alone (90 s) | beside GAMST, default budget | beside GAMST, `--cpu-share 0.5 --nice 5 --l2-nice 15` |
|---|---|---|---|
| stand-in work (ops/s, mean) | 71,245 | 46,303 (−35 %) | 54,352 (−24 %) |
| GAMST wall (s) | 97.0 / 109.7 (alone, section 2) | 339.5 | 230.4 |

- `get_pipeline` / the reports show the budget: `threads_per_cpu_session` 2 under share 0.5 (10 cores, 2 CPU workers), and
  the workers whose priority was lowered (live pose, face, body, detector at nice 5; the L2 pose worker at 15).
- Under the load the upstream lane fell 16 s behind and the fallback cut it twice in both load runs; frames lost 0.
- **Confounded:** the system load average reached 60-65 during `up_man_load` and `up_man_loadb` (other agents' jobs ran
  outside the shared lock, e.g. video renders), so the numbers mix the stand-in and those. With the budget alone and no
  stand-in (`up_man_budget`) GAMST took 142.6 s and 감스트 F1 0.308 (4 / 10) against 0.452 / 0.333 without it.

## 6. A still picture's face (asked: it should not bind a live track)

*Round 2: owner decision 74 settled this differently: the photo IS 감스트, and both tracks may hold 감스트 when each has its own face (section 10). What follows is round 1.*

still.py (head region 16x16 gray, mean abs diff vs same place 1 s earlier, every 3rd frame; "still" < 1.5 gray levels)
맨까송 (d2_man_post dump, upstream tracks): poster track person-9 (6.1-11.0 s): p10 0.52, p50 10.95, still 20 % of samples,
  longest still run 0.5 s (감스트 keeps passing in front); photo montage person-6 (3-5 s) longest 0.3 s; person-15 1.4 s.
관제탑 (rtgap gwan_post dump, Main's tracks; truth has no photos): real people with still runs up to 7.9 s (person-49),
  5.8 s (person-52), 5.6 s (person-26), 3.7 s (person-1, person-60); 24 tracks had a still run >= 0.3 s.
=> pixel stillness does not separate a picture from a seated person here; no stillness rule enabled.

The safe part is in place: a face goes to the box it sits best in (`head_cost`), so a photo's face never binds the live
track standing in front of it. The photo's own track can still be bound to 감스트 (the face matches), and one person is on
one track at a time, so while the photo holds 감스트 the live track does not; that cost 감스트 events at 5.6-6.5 s on 맨까송.

## 7. Suites

Round 2, commit f367d9a (the code of section 10), exported and run through the shared lock: host venv 2,031 tests, errors 3 (the known `test_streaming_semantic`, `test_watch`, `test_yoloe`), failures 0; numpy-free venv after `pip install .` 1,804 tests, errors 32, the same 32 test names as Main's list.

Round 1:
Commit e3dc5ca (the code of this doc), exported and run through the shared lock:
- host venv: 2,009 tests, errors 3 (the known `test_streaming_semantic`, `test_watch`, `test_yoloe`), failures 0.
- numpy-free venv after `pip install .`: 1,782 tests, errors 32, the same 32 test names as Main's list (`main.txt`).

## 8. Runs: disk and load

- up_man_post 20:37:27 free 23499 MB on ~ (floor 5 GB); load averages: 8.46 7.43 5.71 / 20:40:00 free after 22588 MB; load averages: 24.63 12.58 7.95
- up_man_rt1 20:40:01 free 22588 MB on ~ (floor 5 GB); load averages: 22.74 12.39 7.91 / 20:41:38 free after 22463 MB; load averages: 13.05 12.53 8.48
- up_man_rt2 20:41:40 free 22463 MB on ~ (floor 5 GB); load averages: 13.05 12.53 8.48 / 20:43:30 free after 22441 MB; load averages: 17.20 14.69 9.83
- up_gwan_post 20:43:31 free 22438 MB on ~ (floor 5 GB); load averages: 16.23 14.53 9.80 / 21:00:40 free after 21792 MB; load averages: 21.91 18.23 14.83
- up_gwan_rt1 21:00:42 free 21792 MB on ~ (floor 5 GB); load averages: 20.47 17.99 14.77 / 21:27:54 free after 14509 MB; load averages: 7.01 7.54 11.30
- up_gwan_rt2 21:27:55 free 16005 MB on ~ (floor 5 GB); load averages: 7.01 7.54 11.30 / 21:58:30 free after 15858 MB; load averages: 6.13 5.62 8.39
- up_fb_rule 21:58:33 free 15858 MB on ~ (floor 5 GB); load averages: 6.13 5.62 8.39 / 22:01:06 free after 12793 MB; load averages: 22.59 12.59 10.74
- up_fb_ctrl 22:01:07 free 12793 MB on ~ (floor 5 GB); load averages: 22.59 12.59 10.74 / 22:03:19 free after 11685 MB; load averages: 15.49 13.74 11.48
- up_man_load 22:04:53 free 11689 MB on ~ (floor 5 GB); load averages: 10.44 12.31 11.15 / 22:10:33 free after 14618 MB; load averages: 65.41 49.65 29.39
- up_man_loadb 22:10:39 free 14617 MB on ~ (floor 5 GB); load averages: 60.49 48.89 29.24 / 22:14:29 free after 14628 MB; load averages: 20.20 34.26 27.52
- up_man_budget 22:14:30 free 14628 MB on ~ (floor 5 GB); load averages: 20.20 34.26 27.52 / 22:16:53 free after 14621 MB; load averages: 6.56 23.29 24.11

Every run went through `try-it/guard.sh` (`fairguard.sh` waits for the free lock, then calls it); `GAMST_SPILL_FLOOR_GB=5`.
Free disk never fell below 11 GB during these runs. A first chain of the same runs (commit 27c2cf4) measured nothing: the
pose lane failed on NumPy numbers in a record (lesson 147); it is not used here.

## 9. Interaction with #388 (identity models on CoreML)

*Round 2: #388 is merged into this branch (section 10). What follows is round 1.*

#388 moves SCRFD, LVFace and PersonViT to CoreML. It touches `onnx_session` (this branch adds the CPU budget there: a
two-line conflict) and leaves pose (RTMW) as the limit: two people take about 34 ms of pose alone. For this design that
means the scorer of the upstream lane stops competing for the CPU, which is what made realtime score fewer faces than post
here; the pose lane stays behind on this Mac either way, and its L2 intervals inherit identity as above. Not rebased, not
measured together.

## 10. Round 2 (2026-12-01, after the owner's "지금 방향대로 진행해"): the fixes, measured

Code fcc06cb, merged with #388 (identity models on CoreML, chosen per host: `coreml` / `CPUAndGPU` here).

**What changed since round 1**
1. *One track across a change of box shape.* The cause of 관제탑's 1 s rhythm was a moved box that grew: the median-flow
   scale was bounded per frame (0.9-1.1) and compounded between detections, so 감스트's box grew over the seated person
   beside him and his real, narrow box got a new id at the next detection. A moved box now stays within 0.9-1.1 of its last
   detection's size (`bounded`). A new detection that continues a track lost on that very frame (the narrower box at least
   70 % inside the wider one, vertical overlap at least 60 %, one to one, appearance not against it: PersonViT of the new
   box against the lost track's recent look) keeps the lost id (`continues`, `_continue_shapes`; 28 on 관제탑 post). A new id
   that appears inside a movement takes over the open window of the track it continues, so a movement is counted once
   (`TrackExemplar._open_window`; 0 needed in these runs).
2. *Owner decision 74: the photo is 감스트.* One person may be on several tracks at once when each has its own evidence
   (`person_binding.exclusive`, default off). Measured on 관제탑 post (no photo) with every second claim at the 0.15 face
   threshold or by body: 감스트 0.727 (36/60/39), identity P/R 0.794/0.789, against 0.828 (36/48/39), 0.995/0.796 with
   `exclusive=true`. So a second track of a person in view needs its own face at 0.5 (`concurrent_face`; the photo and the
   real 감스트 scored 0.72-0.85 on 맨까송, in-sample) and never takes them by body alone; a track that holds the person keeps
   them. 20 weak second claims were refused on 관제탑 post.
3. *The upstream lane on its own event loop* (`gamst/lane_thread.py`): its detector, face and body workers are opened on
   that loop; the Pipeline awaits each frame from its own. Measured (section 2 vs below): realtime lag p50 0.7-1.0 s ->
   0.20-0.27 s on 맨까송; faces scored in realtime 77-119 -> 158-164 (post 157).

**Results (post and realtime twice per clip; F1 of the events the Store kept; identity P / R per truth v2, photos left out)**

| run | 감스트 F1 (matched/said/truth) | everyone F1 | lost | L2 intervals | L2 share of time | L1 share of frames | L1 latency p50/max | L2 latency p50/max | identity P / R | wall s (RTF) |
|---|---|---|---|---|---|---|---|---|---|---|
| up_man_post | 0.485 (8/17/16) | 0.524 (11/26/16) | 0 | 0 | 0.0 | 1.0 | — | — | 0.950 / 0.750 | 132.9 (1.98) |
| up_man_rt1 | 0.485 (8/17/16) | 0.488 (10/25/16) | 0 | 19 | 0.612 | 0.431 | 1.09 / 1.96 s (n=11) | 15.07 / 19.69 s (n=14) | 0.936 / 0.697 | 112.8 (1.68) |
| up_man_rt2 | 0.424 (7/17/16) | 0.488 (10/25/16) | 0 | 19 | 0.655 | 0.387 | 1.22 / 2.03 s (n=10) | 23.81 / 29.46 s (n=15) | 0.956 / 0.749 | 124.1 (1.85) |
| up_gwan_post | 0.818 (36/49/39) | 0.795 (60/90/61) | 0 | 0 | 0.0 | 1.0 | — | — | 0.993 / 0.790 | 753.9 (1.44) |
| up_gwan_rt1 | 0.721 (31/47/39) | 0.715 (54/90/61) | 0 | 64 | 0.415 | 0.376 | — | 606.06 / 953.01 s (n=99) | 0.994 / 0.807 | 1555.3 (2.98) |
| up_gwan_rt2 | 0.705 (31/49/39) | 0.707 (53/89/61) | 0 | 64 | 0.443 | 0.395 | — | 736.74 / 986.83 s (n=97) | 0.993 / 0.806 | 1590.0 (3.04) |

| run | upstream ms/frame | upstream RTF | lag p50 / p95 / max ms | detections | waited / not waited frames | slow scoring / slow detection frames | faces scored | jobs (replaced, stale) | pose waited for tracks (s) | detect / flow / track / binding / waiting for scores (s) | upstream cuts |
|---|---|---|---|---|---|---|---|---|---|---|---|
| up_man_post | 8.43 | 0.253 | — / — / — | 245 | 2013 / 0 | 0 / 0 | 157 | 328 (None, 2) | 3.2 | 10.5 / 5.1 / 0.8 / 17.0 / 16.2 | 0 |
| up_man_rt1 | 15.9 | 0.477 | 200 / 734 / 1568 | 245 | 1305 / 708 | 47 / 0 | 158 | 377 (47, 6) | 9.6 | 19.7 / 4.3 / 0.8 / 32.0 / 31.3 | 0 |
| up_man_rt2 | 17.74 | 0.532 | 267 / 1001 / 2002 | 245 | 1019 / 994 | 101 / 1 | 164 | 422 (74, 5) | 9.7 | 21.9 / 4.0 / 0.7 / 35.7 / 35.1 | 0 |
| up_gwan_post | 6.62 | 0.199 | — / — / — | 1046 | 15670 / 0 | 0 / 0 | 950 | 2412 (None, None) | 0.1 | 55.3 / 33.7 / 6.4 / 103.7 / 95.7 | 0 |
| up_gwan_rt1 | 15.38 | 0.461 | 200 / 600 / 900 | 1046 | 11036 / 4634 | 2 / 0 | 956 | 2591 (224, 1) | 24.9 | 114.0 / 29.9 / 7.8 / 240.9 / 232.7 | 0 |
| up_gwan_rt2 | 14.3 | 0.429 | 200 / 667 / 1066 | 1046 | 11930 / 3740 | 12 / 0 | 952 | 2580 (248, None) | 19.5 | 108.3 / 29.6 / 7.3 / 224.0 / 215.5 | 0 |

- Identity with the framed photo counted as 감스트 (labels v1; decision 74), P / R: 맨까송 post 0.951 / 0.762, realtime
  0.937 / 0.709 and 0.957 / 0.761; 관제탑 has no photo boxes (the same as above).
- Events on the photo's track (the track that is on the labelled photo boxes, inside the photo's times): 0 in every run.
- 관제탑 realtime: identity as in post (P / R 0.994 / 0.807 and 0.993 / 0.806 against 0.993 / 0.790; faces scored 956 / 952 against 950; the upstream lane p50 200 ms, at most 0.9-1.1 s behind, never cut); the counting is below post (everyone 54 / 90 and 53 / 89 matched / said against 60 / 90). Of post's matches that realtime 1 missed (6, none it added), one was 1.3 s from an L2 edge, the others 39-227 s away: not boundaries; the cause is not found yet (the pose lane's L2 pre-roll was 3.1 s).

**Against the target (new post >= old post: 0.860 / 0.600).** Not reached: 관제탑 post 0.818 (36/49/39) against 0.860
(37/47/39), 맨까송 post 0.485 (8/17/16) against 0.600 (9/14/16). Everyone's F1 on 관제탑 is the old post's (0.795 / 0.800).
What is left is counting, not who: on 맨까송 the extra 감스트 events are 감스트's own movements that are not punches (28-45 s);
the old post had the same kind (30.2, 41.7, 51.7 s), and with identity recall higher (0.75 against 0.68) more of them are
called 감스트. A crop of 1.1 instead of 1.25 matched 9 / 18 on 맨까송 post (one run; 1.0: 7 / 17), not run on 관제탑: the
default stays 1.25 (lesson 154).

**Runs (round 2): disk and load**

- up_man_post 00:06:19 free 10668 MB on ~ (floor 5 GB); load averages: 5.29 4.40 4.07 / 00:08:32 free after 10656 MB; load averages: 5.27 4.78 4.27
- up_man_rt1 00:08:34 free 10656 MB on ~ (floor 5 GB); load averages: 5.27 4.78 4.27 / 00:10:27 free after 10663 MB; load averages: 4.12 4.44 4.19
- up_man_rt2 00:10:28 free 10663 MB on ~ (floor 5 GB); load averages: 4.12 4.44 4.19 / 00:12:33 free after 10644 MB; load averages: 3.62 4.22 4.14
- up_gwan_post 00:12:33 free 10644 MB on ~ (floor 5 GB); load averages: 3.62 4.22 4.14 / 00:25:07 free after 11371 MB; load averages: 3.65 3.97 3.99
- up_gwan_rt1 00:25:09 free 11371 MB on ~ (floor 5 GB); load averages: 3.65 3.97 3.99 / 00:51:04 free after 10923 MB; load averages: 4.60 5.49 4.70
- up_gwan_rt2 00:51:06 free 10923 MB on ~ (floor 5 GB); load averages: 4.60 5.49 4.70 / 01:17:36 free after 10889 MB; load averages: 4.92 4.48 4.51

## Commands

Scratch folder `upstream/` (copies of #384 / #386's scripts, adapted): `rt_run.sh NAME man|gwan MOVEMENT realtime|post`
(`EXTRA=` for options), `chain_main.sh`, `chain_extra.sh` (fallback, burner, budget), `load_run.sh`, `burn.py`,
`summ.py CLIP NAME...` (F1, identity, lanes, latency, upstream), `fbscore.py`, `ident_up.py`, `still.py`, `tables.py`,
`cmp.py`, `suites.sh REV`. Outputs: `try-it/testbed/upstream/` (not in the repository).

