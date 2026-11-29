# Who did it, across realtime lanes: identity stitching between L1 and L2 (2026-11-30)

Measured on this Mac (Apple silicon, CoreML) with branch `feat/identity-stitch` (rebased on Main after #384), on the
owner's truth v2 (`docs/ground-truth/2026-11-28/v2/`), scored as in #384 (`gamst.eval.multi_person`, 0.5 s, the example
ranges left out, F1 of what the Store kept). Configuration of every run: #384's (Main's chosen identity setup: RTMW-l +
YOLOX-m, SCRFD + LVFace + PersonViT, face 0.15 / reject 0.10, reject_after 2, body 0.85, reach_back, `감스트.person.json`;
관제탑 the rule + 7 examples in search mode, 맨까송 the punch rule). Every run went through `try-it/guard.sh` with
`GAMST_SPILL_FLOOR_GB=5`; free disk before / after each run and the `uptime` load are in section 5. Every number is
measured; realtime varies from run to run, so each condition ran twice.

## 요약 (한국어)

- **만든 것:** 실시간에서 L1(라이브)과 L2(보정 레인)의 경계 프레임(예열과 꼬리)은 두 레인이 모두 처리합니다. 같은 프레임에서 두 레인의
  포즈가 같은 검출(상자 겹침 + 관절 일치, 1:1)이면 두 트랙을 잇습니다. 장면 전환마다 트랙을 자릅니다. 이렇게 이은 사슬의 어느
  조각에서든 얼굴로 확정된 사람을 사슬을 따라 앞뒤로 전합니다. 다른 사람이라고 말한 얼굴, 다른 사람에게 묶인 구간, 트랙 분리,
  레인이 스스로 철회한 묶음은 넘지 않습니다. 한 레인 안에서 한 사람은 한 순간 한 트랙입니다.
  결과는 "늦게 안 묶음"(`by: stitch`)으로 저장되고, 아직 따라가는 트랙이면 그 레인이 다음 프레임에 직접 묶습니다(그 뒤 센 것은 바로
  감스트). 이미 저장된 사건은 `event.revision`(`reason: identity_stitch`)으로 고칩니다. HUD는 "모름 → 감스트"를 늦은 정정으로
  보여 주고, `count_events`·`get_timeline`·사건 행은 고친 사람을 읽고, 원래 기록은 그대로 남습니다.
- **사람 확인(프레임 단위, 감스트 상자를 맞게 불렀나):** 8번 실행 모두 재현율이 올랐습니다. 맨까송 +2.4–5.1%p, 관제탑
  +1.5–4.0%p입니다. 정밀도는 거의 그대로였습니다(변화 0.003 이하). 맨까송 재현율은 0.633–0.685에서 0.672–0.719가 되었고(post 0.679),
  관제탑은 0.882–0.897에서 0.905–0.927이 되었습니다(post 0.943). 더해진 맞는 프레임은 실행마다 37–578개이고, 더해진 틀린
  프레임은 0–18개입니다.
- **감스트 펀치 F1 (저장소 기준, 수정 반영):** 같은 실행 안에서 이음만 빼고 비교하면 아래와 같습니다.

  | | 맨까송 1회 | 맨까송 2회 | 관제탑 1회 | 관제탑 2회 |
  |---|---|---|---|---|
  | post | 0.600 (9/14/16) | | 0.860 (37/47/39) | |
  | #384 실시간 (이음 없음) | 0.261 / 0.273 | | 0.747 | |
  | 이음, #384 기본값 | **0.345** (이음 빼면 0.308) | **0.385** (0.435) | **0.819** (0.805) | **0.857** (0.841) |
  | #384 + 라이브도 점수 기다림 (이음 없음) | 0.370 | | — | |
  | 이음 + 라이브도 점수 기다림 | **0.222** (0.250) | **0.445** (0.480) | **0.850** (0.850) | **0.829** (0.840) |

  - 맨까송에서 이음이 감스트로 바꾼 사건은 실행마다 2–3개였습니다. 진짜 감스트 펀치를 맞힌 것은 1개(7.67초)입니다. 나머지는 정답에
    없는 동작입니다. 펀치가 아닌데 센 것이므로 사람은 맞고 동작이 틀렸습니다. 이 가운데 2개(51.62초, 51.72초)는 post도 똑같이
    감스트 동작으로 셉니다. 그래서 이음 뒤 F1은 실행에 따라 오르기도 하고 내리기도 합니다(+0.037, −0.050, −0.028, −0.035).
  - 정정 지연: 맨까송은 이음으로 바뀐 사건의 대부분(2–3개 중 1–3개)이 셀 때부터 감스트였습니다(레인이 이어받은 트랙을 바로 묶음).
    늦게 고친 사건은 실행마다 0–1개였고, 사건 끝 → 수정 저장은 3.2초, 50.8초, 66.0초였습니다. 사건 저장 → 수정 저장은 1.2–2.1초였습니다.
    늦음의 대부분은 L2 보정 자체의 지연입니다(L2 p50 22–61초).
  - 관제탑에서 이음이 감스트로 바꾼 사건은 실행마다 0–3개입니다. 맞힌 것은 516초 부근의 사건들입니다(post도 감스트).
    틀린 것은 2회에서 183.5–184.6초의 사건 하나씩입니다. 다른 사람의 동작인데, 그 사건이 184.7초 장면 전환을 넘어 끝납니다.
    누구인지는 사건의 끝 시각으로 정하므로 전환 뒤 감스트의 묶음이 그 사건에 붙었습니다. 레인 자신의 소급 묶음에도 똑같이
    적용되는 규칙입니다. 다음에 고칠 점: 장면 전환을 넘는 사건은 전환 전의 사람으로 정해야 합니다.
  - 관제탑의 늦은 정정은 실행마다 0–1개였습니다. 사건 끝 → 수정 저장은 725초, 825초입니다(L2 자체가 p50 1,046–1,579초
    늦음). 사건 저장 → 수정 저장은 0.2–1.7초입니다.
  - 프레임 손실: 8회 모두 0입니다.
- **#384 보고서의 빈칸(새로 찾음):** #384의 관제탑 실시간 보고서는 L2 레인의 기록을 일부 빠뜨렸습니다. 사람 연결 사건 2,015개
  가운데 672개가 없었습니다. L2 기록이 보고서로 넘어가지 않고, 끝에 저장소를 다시 읽을 때도 능력마다 최신 20,000개만 읽었기
  때문입니다. 그래서 #384의 관제탑 실시간 0.747과 사람 확인 재현율 0.624는 낮게 나온 값입니다. 같은 실행을 기록 파일의 완전한
  연결 사건으로 다시 채점하면 재현율은 0.907입니다. 동작 F1은 사건 기록이 빠져 있어 다시 채점할 수 없습니다. 이번 브랜치는 L2
  기록도 실행 훅으로 넘깁니다(`_hand_on`). 이번 실행들의 보고서는 빠짐이 없습니다(2,071 / 2,071). 그래서 관제탑에서 #384와
  비교하는 숫자에는 이 차이가 섞여 있습니다. 이음만의 효과는 같은 실행 안에서 이음을 뺀 값과 비교한 괄호 안 숫자입니다.
- **남은 차이와 이유:** 맨까송에서 post가 맞히고 실시간이 놓친 감스트 펀치를 실행마다 원인별로 나누면 다음과 같습니다.
  (1) 그 자리에 센 동작이 아예 없음(37.2초, 37.4초, 58.7초): 사람이 아니라 동작을 세는 쪽의 문제입니다.
  (2) 동작은 셌지만 그 장면에서 어느 레인도 그 트랙의 감스트 얼굴을 점수 내지 못함(5.6–7.5초 묶음): 이을 증거가 없습니다.
  post는 7.64초 얼굴(0.715)로 정합니다. 실시간에서는 그 얼굴 점수가 버려지거나(라이브 레인은 기다리지 않음) 다른 트랙이 사람을
  가져갔습니다.
  (3) 감스트로 센 동작이 시간 매칭에서 다른 정답에 붙음.
  관제탑에서 남은 차이는 실행마다 0–4개입니다. 대부분 시간 매칭이고, 2개는 감스트 얼굴이 있었지만 레인이 그 트랙을 먼저 다른 사람에게 묶은 경우입니다.
  병목 측정(#384, 7ff215f)대로 이 Mac은 사람이 둘 이상이면 33 ms 안에 못 끝냅니다. 그래서 L1/L2 경계가 1.5–3초마다 생기고,
  경계마다 얼굴 증거가 덜 모입니다. 이음은 있는 증거를 레인 사이로 옮길 뿐, 없는 얼굴을 만들지는 못합니다.
- **결론:** 레인 사이에서 사람을 잇는 일은 구현했습니다. 프레임 단위로 보면 맞는 사람을 붙입니다. 정밀도는 거의 그대로이고
  재현율은 8회 모두 올랐습니다. 감스트 동작 F1은 같은 실행 안에서 이음을 뺀 값과 비교해 관제탑 +0.014, +0.016, 0.000, −0.011,
  맨까송 +0.037, −0.050, −0.028, −0.035입니다. 맨까송 F1을 내린 사건은 정답에 없는 동작입니다(사람은 맞음).
  관제탑 이음 실행(0.819–0.857)은 post 0.860에 가깝지만, 그중 얼마가 이음 덕인지는 괄호 안의 차이만큼입니다.
  맨까송은 post와 차이가 그대로입니다. 남은 차이의 주원인은 얼굴 증거 부족, 동작 세기, 시간 매칭입니다. 이음은 기본으로 켜져 있습니다
  (`person_binding.stitch`). L2 레인이 없는 post에서는 아무것도 바꾸지 않습니다.

## 1. What was built

- `gamst/providers/identity_stitch.py` (`IdentityStitch`, one per run, shared by the live `PersonBinding` and every L2
  fork of it):
  - **Links.** When the Pipeline cuts an L2 interval it tells the binding module which frames its fork will process
    (`l2_window`). The live lane keeps its poses of those frames: the box and the first 17 joints, never pixels or the
    Store. It keeps the last 3 s before the cut and the interval's frames it processes after its jump, until the fork
    is done. The fork compares its poses of the same frames with them. Two poses are the same detection when their
    boxes overlap at least 0.5 and the joints both see agree within 5% of the box height (median). A vote counts only
    for a pair that is the one match of both poses, so a crossing where one pose matches two gives no vote. A link
    needs 2 votes of one scene and no rival partner at the same boundary with more than half as many.
  - **Chains.** A piece is a track within one scene; the cuts of every lane split every track.
  - **Propagation** of a face-confirmed person (`person.bound` by `face` or `scene_cut`) along the links, backward and
    forward. It stops at walls in time:
    - a face of that track that said someone else (below `face_reject`, outside the lane's own binding of the person:
      as `reach_back`'s floor);
    - a binding to someone else;
    - a `track.split`;
    - the end of a binding the lane withdrew (`face_contradicts`, `track_switch`, `another_person`).

    A stretch two persons reach is neither's. One person is on one track per lane at any time: what a piece gets
    leaves out the person's bindings on other tracks of its lane, and on tracks of other lanes outside the chain.
  - **Output:** a closed binding learned late (`person.bound` with `until_ms`, `by: stitch`, `stitched_from`). It ranks
    below every binding a lane made itself. When the stretch reaches the newest frame of a track a running lane still
    follows, that lane is also asked to bind the track at its next frame (`by: stitch`), so what it counts from then
    on is that person at once.
- `gamst/pipeline.py`:
  - `_revise_who`: after a binding module commits a stitch, it finds the stored events of the modules that read that
    module, on that track and in that time, and commits one `event.revision` per changed event (`who`,
    `who_before`, `person_id`, `reason: identity_stitch`, `correction: true`). The new who is what a reader resolves
    from the bindings (`who_now`), so a revision never disagrees with them. A later binding of the track's own lane
    that changes this revises the event again (`identity_rebound`). Events are revised once; nothing changes the
    event's own record.
  - `l2_window` is called at each cut.
  - The records an L2 chain commits now also reach the run's hook (`_hand_on`), so the view shows them LATE and the
    report keeps them.
- `gamst/providers/track_exemplar.py`: every `exemplar.matched` event has a stable `event_id`.
- `gamst/counting.py`: a revision with `who` gives the event that who (`who_when_counted` keeps the original). Events
  that have an id but no revision and say no state are left unchanged, so counts and report formats without
  revisions are as before.
- HUD:
  - `gamst/count_video.py`: a who change is a correction of its own ("모름 → 감스트 #n", count unchanged).
  - `gamst/views.py`: the live panel line "-> 모름 → 감스트 펀치 (identity_stitch)", in the LATE colour.
- Default: `person_binding.stitch=true`. Post has no L2 forks, no boundary frames, nothing to link.

## 2. Tests (stand-ins: synthetic poses, a Store in memory; `tests/test_identity_stitch.py`)

| test | what it shows |
|---|---|
| `test_a_person_confirmed_only_in_a_later_fork_reaches_every_earlier_piece_of_the_chain` | L1 A -> fork 1 -> L1 B -> fork 2, where only fork 2 sees P's face: A, fork 1's track and B get P. A reader resolves L1's earlier event on A as P. A second decision gives nothing new. |
| `test_no_propagation_across_a_scene_cut` | a cut between the two boundaries: nothing before it |
| `test_no_propagation_past_a_contradicting_face` | fork 1's face says not P: fork 1 is P only after that face, and A gets nothing |
| `test_a_piece_bound_to_someone_else_is_not_entered_nor_passed` | |
| `test_two_people_crossing_at_a_boundary_stay_distinct` | boxes overlap 0.74, bodies differ: only A gets P, never C. A pose that matches two poses gives no vote. |
| `test_one_person_is_on_one_track_of_a_lane_at_a_time` | P is on L1's track D from 1.10 to 1.25 s: A gets P only outside that time |
| `test_a_track_a_running_lane_still_follows_is_bound_there` | |
| `RevisionTest` | a stitched binding revises a stored L1 event once (the second commit adds nothing). `count_events(who=...)`, `count_events(where={'who': ...})`, `event_rows` and `get_timeline(who=...)` read the new who. The original record is unchanged. |
| `LanesTest` (real `PersonBinding` with colour stand-ins for the face and body models) | a face only a fork saw reaches the live track after the jump, and the live lane binds that track itself at its next frame |
| `HudTest` | "모름 → 감스트 #1" with delta 0; the live line |

## 3. Results

### 맨까송 (16 감스트 punches; 1 punch = 0.06 F1)

| run | 감스트 F1 after (matched / said / truth) | same run without the stitch | everyone F1 | lost | L2 intervals | who revisions | revision latency: event end / commit (p50 = max, n = 1) | stitched bindings + lane bindings | wall s (RTF) |
|---|---|---|---|---|---|---|---|---|---|
| post (#384, control) | 0.600 (9/14/16) | — | 0.571 | 0 | — | — | — | — | 120 (1.78) |
| #384 realtime, defaults (2 runs) | 0.261 (3/7), 0.273 (3/6) | — | 0.513, 0.611 | 0 | 20, 22 | — | — | — | 173, 170 |
| #384 + live waits | 0.370 (5/11) | — | 0.465 | 0 | 35 | — | — | — | 211 |
| **stitch, defaults, 1** | **0.345** (5/13) | 0.308 (4/10) | 0.455 | 0 | 23 | 1 | 50.8 s / 1.2 s | 76 + 4 | 154 (2.29) |
| **stitch, defaults, 2** | **0.385** (5/10) | 0.435 (5/7) | 0.564 | 0 | 19 | 0 | — | 78 + 1 | 131 (1.95) |
| **stitch + live waits, 1** | **0.222** (3/11) | 0.250 (3/8) | 0.537 | 0 | 34 | 1 | 3.2 s / 1.8 s | 87 + 8 | 180 (2.68) |
| **stitch + live waits, 2** | **0.445** (6/11) | 0.480 (6/9) | 0.556 | 0 | 33 | 1 | 66.0 s / 2.1 s | 81 + 5 | 184 (2.74) |

- **Per-frame identity** (truth v2 boxes, "one of"; is the box GAMST calls 감스트 really 감스트), with and without the
  stitched bindings of the same run:

  | run | precision with / without | recall with / without | 감스트 frames added (tp) / wrong added (fp) |
  |---|---|---|---|
  | post | 0.978 | 0.679 | — |
  | #384 realtime (no stitch): man_rt, man_rt2, man_rtw | 0.991, 0.948, 0.978 | 0.651, 0.676, 0.653 | — |
  | stitch, defaults, 1 | 0.938 / 0.935 | 0.672 / 0.633 | +61 / +1 |
  | stitch, defaults, 2 | 0.990 / 0.990 | 0.708 / 0.685 | +37 / 0 |
  | stitch + live waits, 1 | 0.973 / 0.971 | 0.709 / 0.658 | +80 / 0 |
  | stitch + live waits, 2 | 0.972 / 0.971 | 0.719 / 0.675 | +69 / 0 |

- **What the stitch changed in the action count.** Each run changed the who of 2-3 counted events, every one to
  감스트:
  - 1 matched a 감스트 punch (7.67 s, an L2 event).
  - The others have no truth occurrence: a counted motion that is not a punch, so the person is right and the motion
    is wrong. At 51.62 s and 51.72 s post says 감스트 too; at 54.45 s post says another person (the per-frame identity
    above says the stitch did not add wrong frames there: the box is 감스트's).
- **How each change reached the Store.** Every stitched who change in the four runs was either counted that way at
  once or revised late; none was left stale:
  - counted as 감스트 at once, because the lane bound the continuing track itself: 2, 3, 2 and 1 events;
  - revised late: 1, 0, 1 and 1 events.
- **Latency of the who revisions:** 3.2, 50.8 and 66.0 s from the event's end (n = 1 per run), and 1.2-2.1 s from the
  event's own commit. The rest is the L2 lane's own delay: L2 counts p50 22-61 s, max 53-92 s; L1 p50 0.9-1.0 s,
  max 1.2-1.6 s.

### 관제탑 (39 감스트 occurrences)

| run | 감스트 F1 after (matched / said / truth) | same run without the stitch | everyone F1 | lost | L2 intervals (cut) | who revisions | revision latency: event end / commit (n = 1) | stitched bindings + lane bindings | wall s (RTF) |
|---|---|---|---|---|---|---|---|---|---|
| post (#384, control) | 0.860 (37/47/39) | — | 0.800 | 0 | — | — | — | — | 655 (1.25) |
| #384 realtime, defaults (report incomplete, see below) | 0.747 (28/36) | — | 0.683 | 0 | 185 | — | — | — | 2,291 (4.38) |
| **stitch, defaults, 1** | **0.819** (34/44) | 0.805 (33/43) | 0.783 | 0 | 188 | 0 | — | 93 + 2 | 2,331 (4.46) |
| **stitch, defaults, 2** | **0.857** (39/52) | 0.841 (37/49) | 0.769 | 0 | 184 | 1 | 725 s / 1.7 s | 96 + 8 | 2,282 (4.37) |
| **stitch + live waits, 1** | **0.850** (34/41) | 0.850 (34/41) | 0.755 | 0 | 262 | 0 | — | 104 + 9 | 2,741 (5.25) |
| **stitch + live waits, 2** | **0.829** (34/43) | 0.840 (34/42) | 0.789 | 0 | 254 | 1 | 825 s / 0.2 s | 60 + 3 | 2,661 (5.09) |

- **Per-frame identity** (truth v2, "one of"):

  | run | precision with / without | recall with / without | 감스트 frames added (tp / fp) |
  |---|---|---|---|
  | post | 0.998 | 0.943 | — |
  | #384 realtime, defaults, complete bindings from its dump | 0.994 | 0.907 | — |
  | stitch, defaults, 1 | 0.993 / 0.994 | 0.912 / 0.897 | +211 / +16 |
  | stitch, defaults, 2 | 0.992 / 0.993 | 0.927 / 0.886 | +578 / +18 |
  | stitch + live waits, 1 | 0.994 / 0.994 | 0.905 / 0.882 | +336 / +3 |
  | stitch + live waits, 2 | 0.995 / 0.995 | 0.926 / 0.894 | +453 / +2 |

- **What the stitch changed in the action count** (events whose who it changed):
  - defaults 1: 516.90 s -> 감스트 (truth 감스트 at 516.9; post 감스트).
  - defaults 2: 516.13 s and 516.37 s -> 감스트 (truth 감스트 at 515.93; post 감스트); 184.60 s -> 감스트, **wrong** (truth
    and post: another person).
  - live waits 1: none.
  - live waits 2: 183.53 s -> 감스트, **wrong** (truth and post: another person).

  Both wrong ones are events that start before the scene cut at 184.70 s and end after it. Who an event is, is
  resolved at its end (`resolve`, the rule every binding follows, the lane's own retroactive ones too), and the
  stitched stretch begins at the cut (a fork's 감스트 face at 185.5 s). The fix is a resolver rule, not the stitch: an
  event that straddles a cut is the person before the cut. It is not done here.
- **The report of #384's run was incomplete.** L2 chains' records were not handed to the run's hook, and the report
  reads the Store back at the end with at most 20,000 records per capability. #384's `gwan_rt` report holds 1,343 of
  the 2,015 binding events its dump recorded. Its per-frame identity recall from the report was 0.624; from the
  dump's complete bindings it is 0.907. Its action F1 0.747 cannot be re-scored: the dropped exemplar records are not
  in the dump as the Store kept them. Since `_hand_on` (this branch) the reports are complete: `gwan_st1` holds
  2,071 of 2,071. So the 관제탑 rise from #384's 0.747 mixes the stitch, the complete report and run-to-run spread. The
  stitch alone is the in-run column: +0.014, +0.016, 0.000 and −0.011.
- Latency: L2 counts p50 1,046-1,579 s, max 1,717-2,190 s (forks wait for their scores; 159-227 intervals waiting at
  once). L1 counted almost nothing with a commit time, as in #384 (the live lane fell behind for nearly the whole
  clip).

## 4. What remains of the gap, and why

For every 감스트 punch post matched and a stitched realtime run did not (scratch `gap.py`):

| run | post / realtime matched | no event there (counting) | an event, not 감스트, no 감스트 face scored on its track in that scene by any lane | an event, not 감스트, a face said 감스트 | a 감스트 event the one-to-one match gave elsewhere |
|---|---|---|---|---|---|
| stitch, defaults, 1 | 9 / 5 | 2 (37.2, 37.4) | 3 (5.6, 6.0, 6.5) | 0 | 1 (7.3) |
| stitch, defaults, 2 | 9 / 5 | 0 | 0 | 1 (7.3) | 3 (5.6, 6.5, 37.4) |
| stitch + live waits, 1 | 9 / 3 | 2 (37.2, 37.4) | 1 (58.7) | 3 (5.6, 6.0, 6.5) | 1 (7.3) |
| stitch + live waits, 2 | 9 / 6 | 3 (37.2, 37.4, 58.7) | 1 (7.3) | 0 | 1 (6.5) |
| 관제탑 stitch, defaults, 1 | 37 / 34 | 0 | 0 | 0 | 4 (271.6, 369.9, 458.1, 492.5) |
| 관제탑 stitch, defaults, 2 | 37 / 39 | 0 | 0 | 0 | 0 |
| 관제탑 stitch + live waits, 1 | 37 / 34 | 0 | 0 | 0 | 4 (77.2, 78.6, 459.1, 516.9) |
| 관제탑 stitch + live waits, 2 | 37 / 34 | 0 | 0 | 2 (515.9, 516.9) | 2 (263.2, 369.9) |

- **No evidence to carry.** In the 5.6-7.5 s run of punches, post binds the track by a face at 7.64 s (0.715) and
  reaches back to 5.07 s. In realtime no lane scored a 감스트 face on those tracks in that scene, so no chain held
  감스트. The live lane does not wait for its face scores (31 stale and 49 replaced of 255 jobs in `stitch, defaults,
  1`), and a fork's 1.4 s interval often holds no frontal face.
  - Where a face was scored (`live waits, 1`: 0.42 at 9.74 s on L1's person-7), the fork's `by: l2` reach-back had
    already bound that live track to an anonymous person over 5.64-9.51 s. The stitch never fills over a binding to
    someone else, by design.
  - With 1.5-3 s between boundaries, every stretch has few faces. The bottleneck measurement on Main (7ff215f) shows
    why there are so many boundaries: RTMW is 13-15 ms per person on the GPU, and SCRFD + LVFace + PersonViT run on
    the CPU with 8-15 ms of waiting per person, so only one person fits in 33 ms.
- **Counting, not identity:** in 37.2-37.4 s and 58.7 s realtime counted no punch at all.
- **Matching:** a 감스트 event that lies next to two truth punches is matched to one; post's events fall otherwise.
- Stitching moves the evidence that exists across lanes; it does not create a face that no lane scored. On these
  runs it raised per-frame identity recall to post's level or above (0.672-0.719 vs post 0.679) without wrong
  frames. On 맨까송 the action F1 gap to post (0.600) remains (0.222-0.445); on 관제탑 what is left of the gap is the
  one-to-one matching of 감스트 events that are there (0-4 per run), and 2 occurrences where a face said 감스트 but the
  lane bound the track to someone else first. Decision 40 (the same result in realtime and post)
  still needs the settling lane of #384 section 5, or a machine on which the live lane is not cut every 1.5-3 s (the
  face and body models on the GPU).

## 5. Runs: disk and load

| run | free disk before | load (1 / 5 / 15 min) at start | at end |
|---|---|---|---|
| man stitch defaults 1 | 8.9 GiB | 3.48 4.05 5.19 | 9.70 7.12 6.07 |
| man stitch + live waits 1 | 8.8 GiB | 9.70 7.12 6.07 | 6.00 7.05 6.27 |
| man stitch defaults 2 | 8.1 GiB | 6.00 7.05 6.27 | 6.61 7.33 6.52 |
| man stitch + live waits 2 | 8.9 GiB | 6.61 7.33 6.52 | 5.41 7.72 6.93 |
| 관제탑 stitch defaults 1 | 8.1 GiB | 3.08 6.78 6.62 | 5.00 6.05 6.38 |
| 관제탑 stitch + live waits 1 | 8.8 GiB | 5.00 6.05 6.38 | 5.11 5.89 6.23 |
| 관제탑 stitch defaults 2 | 8.9 GiB | 5.11 5.89 6.23 | 5.95 5.22 5.92 |
| 관제탑 stitch + live waits 2 | 8.6 GiB | 5.95 5.22 5.92 | 5.54 6.25 6.18 |

Free disk never fell below 7.7 GiB (floor 5 GB). The bottleneck agent's profiling runs used the same lock between
and before these runs.

## Commands

All scripts are in the scratch folder `stitch/`. They are copies of #384's scripts, adapted; the originals are
unchanged.

- Runs: `rt_run.sh NAME man|gwan MOVEMENT realtime` via `try-it/guard.sh`. With live waits:
  `EXTRA="--set person_binding.wait_for_scores=true"`. Chains: `chain_man.sh`, `chain_gwan.sh`.
- Scores:
  - `sscore.py NAME CLIP`: F1 by what the Store kept, who after revisions, and an in-run control without the stitch;
    revision latency.
  - `ident.py`: per-frame identity with and without the stitch.
  - `changed_run.py`: events whose who the stitch changed, with the truth and post near them.
  - `gap.py`: the remaining misses by cause.
  - `offline.py`: replays an earlier run's dump through the stitcher.
- The scorers import this branch's `gamst` before `live_eval` (which puts wt-gemini's checkout on `sys.path`). Re-scored
  this way, #384's runs give the same numbers as #384's doc.
- Outputs: `try-it/testbed/stitch/` (not in the repository).
