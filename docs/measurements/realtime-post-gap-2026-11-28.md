# Realtime vs post on the owner's truth: why realtime lost accuracy, and what changed (2026-11-28)

Measured on this Mac (Apple silicon, CoreML) with branch `fix/realtime-post-gap` (PR #384) against the owner's truth v2
(`docs/ground-truth/2026-11-28/v2/`), scored as in PR #383 (`gamst.eval.multi_person`, 0.5 s, the example ranges left
out). Configuration of every run: Main's chosen one (RTMW-l 384x288 + YOLOX-m, SCRFD + LVFace + PersonViT person binding,
face 0.15 / reject 0.10, reject_after 2, body 0.85, reach_back, `감스트.person.json`); 관제탑 the rule + 7 examples in
search mode (`gwan_search.json`), 맨까송 the punch rule (`man_best.json`). Every run went through `try-it/guard.sh` with
`GAMST_SPILL_FLOOR_GB=5`; free disk was checked before and after each (9.5-11 GB). Every number below is measured; one
run per row unless said otherwise.

## 해석 (사장님과 함께, 2026-11-30)

**병목 한 줄:** 사람 수에 비례하는 두 모델입니다. 포즈(RTMW-l, GPU)가 사람당 약 13 ms, 얼굴·몸 비교(SCRFD + LVFace +
PersonViT, CPU) 대기가 사람당 약 8-15 ms(사람이 많을수록 한 사람당 더 비쌈)입니다. 관제탑에서 포즈가 프레임당
**34.5 ms로 단계 합의 53 %**, 얼굴·몸 비교 대기가 **23.4 ms로 36 %**이고, 포즈 하나만으로 30 fps 예산(33 ms)을 넘습니다
(얼굴·몸을 끄고도 36 ms, RTF 1.08). 나머지(디코딩, 연결 판단, 규칙·예시, 저장)는 모두 합쳐 프레임당 5-8 ms입니다.

### 1. 실시간이 시간이 지나며 나빠진 것이 아닙니다. 일이 무거워졌습니다.

- 샷건 클립: 한 사람, 포즈만, 프레임당 14 ms(60 fps 클립, 예산 16.7 ms), RTF 0.93. 따라갑니다.
- 관제탑·맨까송: 화면에 평균 2.2명(관제탑) / 2.3명(맨까송), 최대 4명. 포즈는 사람마다 한 번씩 돌고, 사람마다 얼굴과
  몸 비교가 따로 돌며, 장면이 바뀔 때마다(관제탑 11번) 다시 확인합니다.
- 그래서 이 Mac은 **post(파일을 끝까지 순서대로)조차 영상보다 느립니다**: 오늘 관제탑 RTF 1.30, 맨까송 1.41-1.56(같은
  설정, 부하 차이); 11-28에는 1.25 / 1.78. RTF 1.30은 "1초 영상을 1.3초에 처리"라는 뜻입니다.
- 이 계측 실행들은 post 대조군과 같은 결과를 냈습니다(관제탑 0.860, 맨까송 0.600; 얼굴·몸 점수 개수까지 같음). 시간을
  재는 장치가 결과를 바꾸지 않았습니다.

### 2. 못 따라가면 왜 L1/L2 경계가 생기고, 왜 "누구인지"를 잃는가

- 실시간에서는 화면이 계속 옵니다. 처리가 영상보다 느리면 밀린 프레임이 쌓이고, 라이브 레인(L1)은 밀린 것을 건너뛰고
  최신 프레임으로 점프합니다. 건너뛴 구간은 L2 작업자가 나중에 따로 처리합니다. 그 점프 지점이 L1/L2 경계입니다. 느릴수록
  경계가 자주 생깁니다(맨까송 67초에 20-35번, 1.5-3초마다).
- 경계마다 L2는 **새 추적기, 새 "누구인지" 상태**로 시작합니다(직전 384 ms만 미리 봅니다).
- "누구인지"는 시간에 걸쳐 쌓이는 증거입니다. 얼굴은 0.2-1초 간격으로만 보고, 얼굴이 감스트라고 확인되면 post는 그 트랙의
  시작까지 거슬러 올라가 앞의 동작도 감스트로 칩니다(예: 7.64초의 얼굴이 5.07초부터의 펀치를 감스트로). 실시간에서 그 사이
  (6.74초)에 경계가 있으면, 앞 구간은 다른 레인이라 거슬러 올라갈 수 없습니다. 그래서 놓친 감스트 펀치는 **모두 경계에서
  2.5초 안**이었습니다.

### 3. 다른 앱의 부하

- 얼굴·몸 모델은 CPU에서 각각 4-5코어를 씁니다(이 Mac은 10코어). 다른 앱이 CPU를 쓰면 그대로 느려집니다.
- 이전 측정(11-27): 부하 평균 13-20일 때 라이브 포즈 프레임이 약 1,170개에서 약 720개(1,628개 중)로 줄었습니다.
- 오늘: 같은 설정의 맨까송 post가 부하 7.9에서 95초, 부하 10.2에서 105초(+10 %). 실행마다 1분 부하 평균은 3.8-14.2였고
  (GAMST 자신의 스레드도 포함), 실행 시작 때 CPU 상위는 Ghostty, WindowServer, Aside, Chrome, claude였습니다. 조용한 Mac에서
  다시 잴 스크립트를 준비해 두었습니다(아래 Details의 `prof_all.sh quiet both`).

### 4. 숫자 정정

- **관제탑 실시간 0.61 → 0.408**: 채점 오류였습니다. #383의 채점기는 기록 파일의 모든 사건(저장소가 버린 L2 예열, 중복)을
  셌습니다. 저장소가 실제로 남긴 사건으로 세면 0.408입니다.
- **관제탑 post 0.89 → 0.86**: 설정 변경입니다. 0.889는 identity-recall 이전의 연결 설정이고, 지금 설정의 post는 0.860입니다.
- **맨까송의 흔들림**: 감스트 펀치가 16개뿐이라 한 개가 F1 약 0.06입니다. 0.26 / 0.27 / 0.37 / 0.54 / 0.60은 맞은 개수
  3 / 3 / 5 / 7 / 9개로, 이웃한 숫자끼리는 1-2개 차이입니다(예: 0.538 대 post 0.600은 7개 대 9개).

### 5. 병목 표 (post, 프레임당 ms: 평균 / p95)

| 단계 | 어디서 | 관제탑 720p | 맨까송 360p |
|---|---|---|---|
| 디코딩 | CPU | 2.3 / 10.6 | 1.1 / 6.8 |
| 사람 찾기 (YOLOX-m, 500 ms마다; 사람이 없으면 매 프레임) | GPU | 2.6 / 7.4 | 4.1 / 28.0 |
| 포즈 (RTMW-l, 사람마다) | GPU | **28.3 / 43.9** | **30.4 / 51.9** |
| 포즈 앞뒤 처리 + 전달 + 추적 | CPU | 3.6 / - | 3.5 / - |
| 얼굴·몸 비교 대기 (SCRFD + LVFace ‖ PersonViT) | CPU | **23.4 / 210.8** | **32.3 / 269.9** |
| 연결 판단 (누구인지) | CPU | 0.8 / 6.4 | 0.5 / 2.4 |
| 규칙·예시 + 채널 + 반복 | CPU | 2.7 / - | 1.2 / - |
| 저장 (Store) | CPU | 1.9 / 3.3 | 1.8 / 2.9 |
| **단계 합** | | **65.6** | **74.9** |
| **실제 프레임당 (벽시계)** | | **43.4** (RTF 1.30) | **52.2** (RTF 1.56) |
| 그중 기다림 (호스트가 모델 답을 기다린 시간) | | 32.1 (74 %) | 45.0 (86 %) |
| 예산 (30 fps) | | 33.3 | 33.4 |

- 단계 합이 벽시계보다 큰 것은 포즈(GPU)가 다음 8프레임을 처리하는 동안 얼굴·몸 비교(CPU)가 앞 8프레임을 처리해서
  겹치기 때문입니다.
- 얼굴·몸 비교 한 번의 비용(관제탑, 모델 하나 호출당 평균): SCRFD 얼굴 찾기 137 ms, LVFace 얼굴 비교 76 ms, PersonViT
  몸 비교 122 ms. 모두 CPU(호출당 4-5코어)입니다. 포즈 모델 호출은 CPU 시간이 벽시계의 6 %뿐이라 거의 전부 GPU입니다.
  ANE(뉴럴 엔진)는 아무 모델도 쓰지 않습니다.

**사람 수별 프레임당 ms (관제탑, 포즈 / 얼굴·몸 대기 / 단계 합):**

| 화면의 사람 | 프레임 수 | 포즈 | 얼굴·몸 대기 | 단계 합 |
|---|---|---|---|---|
| 1명 | 1,275 | 15.6 | 8.4 | 30.9 |
| 2명 | 10,980 | 30.3 | 20.3 | 59.5 |
| 3명 | 2,805 | 45.6 | 34.8 | 91.2 |
| 4명 | 610 | 59.7 | 58.6 | 130.4 |

맨까송도 같습니다(포즈 17.1 / 30.9 / 44.5 / 60.8, 대기 16.4 / 27.9 / 40.0 / 59.4). 한 명이면 예산 안, 두 명부터 넘습니다.

**끄고 잰 속도 (정확도 선택지가 아니라 각 부분의 비용입니다):**

| | 관제탑 RTF (ms/프레임) | 맨까송 RTF (ms/프레임) |
|---|---|---|
| 전부 (대조군 설정) | 1.30 (43.4), 부하 10.0 | 1.56 (52.2), 부하 10.2 / 1.41 (47.2), 부하 7.9 |
| 몸 비교(PersonViT) 끔 | 1.16 (38.8), 부하 4.4 | 1.26 (42.0), 부하 7.5 |
| 얼굴·몸 비교 모두 끔 (포즈 + 규칙만) | 1.08 (36.0), 부하 3.8 | 1.15 (38.5), 부하 14.2 |

실행마다 부하가 달라서(3.8-14.2) 차이에는 모델 비용과 부하가 섞여 있습니다. 조용한 Mac에서 다시 재면 분리됩니다.

### 6. 구조 제안 (쉽게)

- **끊기지 않는 확정 줄 하나:** post와 똑같이 모든 프레임을 순서대로, 얼굴 점수를 기다리며 처리합니다. 점프도 경계도 없으니
  최종 숫자는 post와 같습니다(관제탑 0.860).
- **같은 모델로 만든 미리보기:** 확정 줄이 밀려 있는 동안 최신 프레임으로 건너뛰며 바로 보여주는 숫자입니다. 이 숫자는
  **잠정**입니다. 확정 줄이 그 구간에 도착하면 맞은 것은 확정(✓), 틀린 것은 취소("-1 취소"), 놓친 것은 추가("+1 추가")합니다.
  저장소의 `event.revision`과 HUD 표시는 이미 있습니다.
- **대가:** 이 Mac에서는 확정 줄이 영상보다 느립니다(RTF 1.30-1.56). 그래서 **스트림이 길수록 확정이 점점 더 늦어집니다**:
  관제탑 속도로 1시간 방송이면 끝에 약 18분, 맨까송 속도면 약 34분 늦게 확정됩니다(0.30 x 60분, 0.56 x 60분; 계산). 미리보기도
  같은 GPU를 쓰므로 확정 줄은 그보다 더 느려질 것입니다(예상, 측정 안 함). 파일은 밀린 프레임을 위치만 기억하면 되지만, 카메라는
  밀린 프레임을 저장해야 합니다: PNG로 GB당 약 1.3분(실제 카메라에 가까운 잡음을 넣으면 0.4분; 아래 "3. Backlog storage")이라 18분 밀리면
  약 14-45 GB이고, 이 Mac의 빈 공간은 7-10 GB입니다.
- 결정 41("라이브 숫자는 확정, 취소 없음")을 바꾸는 일이라 사장님 결정이 필요합니다.

### 7. 병목을 없애려면 (측정된 비중 순서, 정확도 우선: 더 약한 모델로 바꾸지 않음)

1. **포즈 RTMW-l (단계 합의 51-53 %, 사람당 약 13 ms, GPU 71-84 % 사용 중).** 한 번에 여러 사람을 묶어도 사람당 비용은
   그대로입니다(호출당 평균 7.6명 분량에 99 ms). 같은 모델을 더 빠르게 하려면: (a) 더 큰 GPU(GPU 코어가 더 많은 Apple
   칩이나 NVIDIA), (b) 같은 가중치를 ANE(뉴럴 엔진)에서 돌려 보기(지금 비어 있음). (b)는 관절 좌표가 같은지와 F1이 같은지 먼저
   재야 합니다. 포즈 작업자를 하나 더 두는 것은 GPU가 이미 71-84 % 바빠서 효과가 적을 것입니다(측정 안 함).
2. **얼굴·몸 비교 (단계 합의 36-43 %, 모두 CPU).** 같은 모델(SCRFD, LVFace, PersonViT)을 CPU 대신 CoreML(비어 있는 ANE, 또는
   GPU)에서 돌리면 CPU 4-5코어씩이 풀립니다. 결과 임베딩이 같은지와 F1이 같은지 먼저 재야 합니다(FP16에서 값이 조금 바뀔 수
   있음). 또 얼굴과 몸 모델이 같은 CPU 코어를 동시에 쓰며 서로 느리게 합니다(SCRFD 호출이 몸 비교를 끈 실행에서 89 ms, 켠
   실행에서 관제탑 137 ms / 맨까송 154 ms; 부하도 달랐음): 스레드 수 조정은 정확도와 무관합니다. 참고: SCRFD는 448 px
   이하의 머리 영역을 640 x 640 캔버스에 넣어 돌립니다. 입력 크기를 바꾸면 검출이 달라지므로 재기 전에는 바꾸지 않습니다.
3. **다른 앱의 부하.** 같은 설정에서 10 % 차이(부하 7.9 vs 10.2). 조용한 Mac에서 다시 잴 수 있습니다.
4. 나머지(디코딩, 연결 판단, 규칙·예시, 저장: 프레임당 5-8 ms 합)는 병목이 아닙니다.

포즈와 얼굴·몸을 모두 해결해도 실시간 = post는 6절의 구조가 있어야 보장됩니다. 속도는 경계의 수를 줄일 뿐입니다.

### Details (English)

- **Method.** A `sitecustomize` hook (`scripts/stage_timing/hook/`, on `PYTHONPATH` only for these runs; GAMST's code
  unchanged) wraps, in the host and in each model worker: the video decode, `RemoteRTMW.infer_batch`, the RTMW worker's
  `infer_batch`, its YOLOX call and ONNX session runs, `SCRFD.detect`, `LVFaceEmbedder.embed`, `ReIDEmbedder.embed`,
  `PersonBinding.process` (minus its `_wait_scores`, which is reported as the identity wait), the exemplar / channel /
  repetition modules, `Gamst.push_signal` (the Store), and the event loop's `select()` (time blocked = waiting). Each
  record has wall ms and the process's CPU ms (all threads) over the same call. A batched pose call is shared by its
  frames: the RTMW session by crops, the detector and the rest evenly.
- **Runs** (post, Main's configuration as the control, through `guard.sh` with `GAMST_SPILL_FLOOR_GB=5`; free disk 9.2
  GB before the first, 7.0 GB at the lowest, 8.9 GB after the last; the dip was swap (6.2 GB used), not these runs'
  75 MB): `load_man_full`, `bn_man_full` (an earlier copy of the same), `load_man_faceonly`, `load_man_nobind`,
  `load_gwan_full`, `load_gwan_faceonly`, `load_gwan_nobind`. Instrumented post gave the control's events: 관제탑 0.860
  (37 / 47 / 39), 맨까송 0.600 (9 / 14 / 16), 관제탑 binding 1,219 face and 1,411 body embeddings, 2,086 jobs (as the
  11-28 control).
- **Per model call** (관제탑 full; wall mean / p95 ms, process CPU / wall):

  | call | calls per frame | wall ms | CPU / wall | where |
  |---|---|---|---|---|
  | RTMW-l session (≈7.6 crops) | 0.286 | 99.1 / 111.0 | 0.06 | GPU (CoreML CPUAndGPU) |
  | YOLOX-m | 0.067 | 38.8 / 63.5 | 0.30 | GPU |
  | SCRFD-10GF (640 x 640) | 0.116 | 137.4 / 212.0 | 4.17 | CPU, ONNX Runtime |
  | LVFace-B | 0.078 | 75.7 / 102.0 | 5.32 | CPU |
  | PersonViT-B | 0.090 | 121.6 / 197.0 | 4.08 | CPU |
  | face job without a face (SCRFD found none) | 0.038 | 127.2 / 202.8 | 4.30 | CPU |

  Whole-run process CPU (관제탑 full, 680 s): face worker 1,611 s (2.4 cores on average), body worker 778 s (1.1),
  host 185 s, pose worker 94 s. The pose worker's sessions were busy 483 s of 680 s (71 %); without identity 459 of
  563 s (82 %); 맨까송 without identity 65 of 77 s (84 %).
- **Per person** (rtmw session share): 12.5-13.2 ms per person on both clips, linear (25-26 / 38-40 / 51-53 ms for
  2 / 3 / 4). The identity wait grows faster than linear (8 / 20 / 35 / 59 ms on 관제탑): one scorer takes one track's
  job at a time. A frame with nobody pays a detector run every frame (맨까송, 108 frames: 28 ms).
- **Commands.** `scripts/stage_timing/prof_run.sh NAME gwan|man full|nobind|faceonly` (one run, through
  `try-it/guard.sh`), `scripts/stage_timing/prof_all.sh TAG [man|gwan|both]` (all six through the guard, then the
  table), `scripts/stage_timing/prof_sum.py NAME...` (`summary.json` per run). Outputs: `try-it/testbed/rtgap/prof/`
  (not in the repository). For the quiet-machine run, after closing the other apps: `prof_all.sh quiet both`
  (about 45 minutes).
- **What this does not measure:** realtime mode (the lanes overlap differently there: the live lane does not wait for
  identity, and L2 forks add pose workers); the quiet-machine case (`prof_all.sh quiet both`, not run yet); GPU vs ANE
  share inside CoreML (only CPU vs not-CPU is measured).

## 요약 (한국어)

- **무엇이 문제였나 (맨까송, 프레임 손실 0인데 F1 0.38 vs 0.60):** 동작을 세는 것은 같았습니다(모두 F1 post 0.57, 실시간 0.49). 다른 것은 **누가** 했는지입니다(감스트 맞음 9 vs 4).
  1. **사람 연결(누구인지)이 L2 구간에서 잘려 나갔습니다.** 파이프라인이 사람 연결 이벤트를 "개수"처럼 L2가 맡은 시간 범위로 잘랐습니다. 그래서 L2 작업자가 예열(pre-roll) 동안 넘겨받거나 얼굴로 찾은 연결이 카운터와 저장소에 닿지 않았습니다. 이전 실행에서 L2 29번 중 **넘겨받기(handover) 0번**이었습니다.
  2. **100 ms 중복 제거가 사람을 보지 않았습니다.** 두 사람의 펀치(또는 연결 이벤트)가 다른 레인에서 100 ms 안에 오면 하나로 합쳤습니다.
  3. **L2 작업자는 얼굴 점수를 기다리지 않았습니다.** 라이브 작업이 먼저라 L2의 얼굴 점수는 1초를 넘겨 버려졌습니다.
  4. **L1/L2 경계마다 상태가 끊깁니다.** 이 Mac에서 실시간은 처리 능력을 넘습니다(라이브가 2,013 프레임 중 954만 처리, L2 29번). 경계마다 새 추적기·새 연결 상태로 시작하므로, post에서 7.6초에 얼굴로 정해져 5.1초까지 거슬러 올라가는 연결이 실시간에서는 다른 레인에 떨어져 거슬러 올라가지 못했습니다. 놓친 감스트 펀치는 모두 경계에서 2.5초 안이었습니다(경계가 1.5–3초마다 있음).
  5. **라이브 레인 자신도 얼굴 점수를 버립니다**(278개 중 오래됨 44, 교체 61). post는 0입니다.
- **고친 것:** (1) 사람 연결은 레인마다 통째로 둠(`events_by_lane`), (2) 중복 제거는 사람별, (3) L2는 자기 얼굴 점수를 기다림, (4) 넘겨받기는 끊긴 바로 그 프레임에서, (5) L2가 이어받은 트랙을 처음 연결하면 라이브 쪽 같은 사람 트랙의 끊기 전 구간까지 거슬러 올라감(`by: l2`).
- **저장(관제탑, 15,670 중 6,777 프레임 잃음):** 파일을 실시간으로 다시 볼 때는 메모리(256 MB)를 넘는 프레임을 **위치와 CRC만 기억**하고, L2가 그 프레임에 오면 파일에서 다시 읽습니다. 디스크 0 바이트입니다. 카메라 프레임은 PNG(무손실)로 압축해 저장합니다.
- **결과 (전 → 후):**

  | | 관제탑 search | 맨까송 punch |
  |---|---|---|
  | post (같은 설정, 이 코드) | 0.860 (37/47/39) | 0.600 (9/14/16) |
  | 실시간 전 (#383) | 0.610 (#383 채점) / **0.408** (저장소 기준), **6,777 프레임 잃음** | 0.381 / 0.381 |
  | 실시간 후 (기본값) | **0.747**, **0 잃음**, 디스크 0 B | 0.261 / 0.273 (2회) |
  | 실시간 후 + 라이브도 점수 기다림 + L2 넘김 10초 | **0.837** (36/47/39), 0 잃음 | **0.538** (7/10/16) |

  - **채점 주의:** #383의 실시간 채점은 기록 파일의 모든 사건(L2 예열, L2가 맡은 범위의 L1 사건, 두 레인의 같은 사건)을 셌습니다. 저장소가 실제로 남긴 사건으로 세면 #383 관제탑 실시간은 0.610이 아니라 **0.408**(10/10/39)입니다. 아래 "후" 숫자는 모두 저장소 기준입니다(post는 둘이 같음).
  - 관제탑 post 목표는 0.89가 아니라 **0.860**입니다. #383의 0.889는 이 실행과 다른 연결 설정(identity-recall 전)의 post입니다. 같은 설정의 post는 identity-recall 문서도 0.860입니다.
  - **목표(실시간 = post)는 완전히 이루지 못했습니다.** 가장 가까운 것은 "라이브도 점수를 기다리고, L2로 넘기는 기준을 1초에서 10초로" 한 실행입니다: 관제탑 **0.837 vs 0.860**(맞음 36 vs 37, 말함 47 vs 47), 맨까송 0.538 vs 0.600(7 vs 9).
  - 그 대가는 지연입니다. L1(바로 센 것) p50 / 최대: 관제탑 8.4초 / 20.1초, 맨까송 2.9초 / 9.5초. L2 보정: 관제탑 p50 282초, 최대 437초; 맨까송 32초.
  - 기본값(라이브는 기다리지 않음, 1초에 넘김)은 바꾸지 않았습니다. L1 지연을 얼마까지 받을지는 사장님 결정입니다.
- **결론:** 이 Mac에서는 실시간이 처리 능력을 넘고(맨까송 RTF 2.5, 관제탑 4.4), 결정 41의 "L1 확정 + L2 구간 보정" 구조는 경계마다 상태가 끊겨 post와 같은 수가 나올 수 없습니다. 같은 수를 보장하려면 **끊기지 않는 한 줄(post와 같은 순서로 모든 프레임을 처리하는 확정 레인) + L1은 잠정(나중에 확정/취소)** 구조가 필요합니다. 저장소에 이미 잠정→확정/취소 상태(`event.revision`)가 있습니다. 결정 41을 바꾸는 일이라 사장님 결정이 필요합니다.

## 1. Causes, with evidence (맨까송, the #383 realtime run, `man_punch_rt`)

| what | post (`man.CW` replayed, = this branch's post) | realtime #383 |
|---|---|---|
| everyone F1 (matched / said) | 0.57 (12 / 26) | 0.49 (11 / 29) |
| 감스트 matched / said | 9 / 14 | 4 / 5 |
| frames the live lane processed | 2,013 | 954 (29 L2 intervals, 384 ms pre-roll each, up to 15 pending) |
| `handover` bindings in L2 forks | — | **0** of 29 forks |
| face jobs: stale / replaced / total (live module) | 4 / 0 / 329 | 53 / 54 / 224 |

- **Binding events trimmed like counts.** `Pipeline._commit` trimmed every module's events to the lane's owned range
  by end time (the L2 rule for counts). For `person_binding` that removed a fork's handover and face bindings made in
  its pre-roll (never seen by the fork's counter, never stored), and the live lane's bindings inside a range an L2
  interval had claimed. Reproduced with stand-ins: `tests/test_realtime_pose.py::LaneStateCatchUp` (with the old
  behaviour as a control, L2's hits are nobody's).
- **The 100 ms safety net keyed by `person`**, which neither punch nor binding events carry: two people's events from
  two lanes within 100 ms were one (`SafetyNetByPerson`).
- **L2 forks did not wait for scores**: their jobs go after the live lane's and were dropped as older than 1 s.
- **Not causes:** track ids renamed across forks (the fork's binding and counter both name tracks `<track>@<from_ms>`,
  checked on the run); the pre-roll length for the punch rule (the rule holds 34 ms; the pre-roll is 384 ms); hand
  raw-score gates (L2 poses carry `raw_score` through the same `committed()` path).
- **Boundaries (after the fixes).** For each 감스트 punch post matched and realtime missed, the distance to the nearest
  L1/L2 boundary (`lanes.py` in the scratch folder):

  | run | intervals | time owned by L2 | both matched | post only (L2 / L1 moment) | missed: s to nearest boundary |
  |---|---|---|---|---|---|
  | `man_rt` (fixes, defaults) | 20 | 45 % | 3 | 1 / 5 | 1.4, 0.9, 0.4, 0.4, 2.2, 2.5 |
  | `man_rt2` (+ reach-back) | 22 | 49 % | 3 | 4 / 2 | 0.4, 0.5, 0.0, 0.8, 2.2, 0.6 |
  | `man_rtw` (+ live waits for scores) | 35 | 85 % | 5 | 1 / 3 | 0.6, 0.5, 1.3, 1.4 |
  | `man_rtlag` (L2 after 10 s, live does not wait) | 2 | 31 % | 3 | 2 / 4 | 22.0, 21.6, 21.1, 20.3, 0.6, 5.2 |
  | `man_rtwlag` (live waits + L2 after 10 s) | 2 | 32 % | 6 | 0 / 3 | 18.6, 2.2, 2.5 |

  - With a cut every 1.5-3 s every miss is near a boundary. With only 2 cuts the live lane's own misses remain (its
    face scores are dropped: `man_rtlag`); waiting for them as well closes most of the gap (`man_rtwlag`).
  - Example (`man_rt`, 5.07-8.3 s): post binds track person-2 to 감스트 at 7.64 s (face 0.715), reaching back to 5.07 s;
    realtime's interval 6.74-8.49 s puts that face in a fork, whose binding then reached back only to the fork's
    start, so the live lane's punches at 5.3-6.6 s stayed nobody's. `by: l2` reach-back fixes exactly this case (seen
    in `man_rt2` at 0.2-3.24 s), but the next boundary breaks the same way elsewhere.

## 2. Fixes (code)

- `gamst/providers/person_binding.py`: `events_by_lane = True` (the Pipeline keeps the events of such a module whole in
  every lane); forks `wait_for_scores` for their own jobs only (`_Scorer.waiting` counts the job in flight); the
  handover happens at the cut's own frame (`snapshot()['at_ms']`) and never to an untracked pose; a fork's first own
  binding of a track that continues a live track nobody held at the cut reaches back over that live track (`by: l2`, a
  closed binding with `until_ms`, floored by the person's earlier bindings and by a face of that track that said
  someone else; `intervals_of` keeps it beside the track's other bindings).
- `gamst/pipeline.py`: lane-state events skip the owned-range trim and the safety net; the safety net keys by
  `person`, else `person_id`, else `who`.
- `gamst/providers/video_memory.py`, `gamst/inputs.py`: frames beyond the memory keep their file position
  (`VideoFileInput.position_of`, `rereader()` -> `FileFrames`) or are PNG-compressed (camera), see 3.

## 3. Backlog storage

| | 관제탑 realtime before (#383) | 관제탑 realtime after (`gwan_rt`) |
|---|---|---|
| frames lost | **6,777 / 15,670** (spill bound 0.8 GB) | **0 / 15,670** |
| spilled to disk | 0.8 GB (full) | **0 B** |
| frames kept by position (re-read) | — | 34,906 (frames of the lane and of L2 intervals; 96.5 GB of pixels not stored) |
| most waiting at once | — | 28,664 frames (79 GB of pixels; 86 % of the clip); 6,419 with live waiting + 10 s lag |
| re-read mismatches (CRC) | — | 0 of 41,356 reads |
| re-read cost | — | 1.19 ms per read on average (49.2 s in total, seeks included, beside the event loop) |

맨까송 realtime: 951 frames kept by position, 0 mismatches in 989 reads (0.93 ms each), 0 B spilled.

- **Seeking is exact on these files:** 200 random OpenCV seeks per clip, 0 frames differing from the sequential decode;
  seek 8 ms (360p) / 18 ms (720p), in-order re-read 0.47 ms per 720p frame. A CRC-32 costs 0.08 ms per 720p frame. A
  mismatch would decode again from the file's start; a frame that still differs is a declared gap, never another frame.
- **RAM per waiting frame kept by position:** about 0.9 KB (tracemalloc, 10,000 frames): an hour of 30 fps is ~93 MB.
- **Live cameras** (no position): lossless compression on a worker thread, measured on every 15th frame of the clips
  (one thread):

  | 720p30 backlog | ratio | KB per frame | encode / decode ms | minutes per GB |
  |---|---|---|---|---|
  | raw (before) | 1 | 2,700 | — | 0.22 |
  | PNG level 1 (default), 관제탑 frames | 5.94 | 455 | 22.1 / 9.4 | 1.3 |
  | zlib level 1, 관제탑 frames | 4.75 | 569 | 13.1 / 2.9 | 1.0 |
  | PNG level 1, the same frames + Gaussian noise σ=2 (a camera stand-in, not a camera) | 1.88 | 1,434 | 38.9 / 15.2 | 0.4 |
  | position of a seekable file | ∞ | 0 on disk | 1.19 ms per re-read | unbounded by disk |

  360p (맨까송) PNG-1: ratio 2.84, 8.0 / 3.4 ms. Decoded H.264 is smoother than a sensor, so a real camera's ratio is
  likely nearer the noisy row; no camera was measured. PNG at 22 ms per 720p frame is 66 % of one core at 30 fps, on
  its own threads (two by default), not on the event loop.

## 4. Realtime vs post, after

| run | F1 감스트 (matched / said / truth) | everyone F1 | lost | L2 intervals | L1 latency p50 / max | L2 latency p50 / max | wall (RTF) |
|---|---|---|---|---|---|---|---|
| 맨까송 post (control, this code) | **0.600** (9 / 14 / 16) | 0.571 | 0 | — | — | — | 120 s (1.78) |
| 맨까송 realtime #383 (before) | 0.381 (4 / 5 / 16) | 0.439 | 0 | 29 | 0.94 / 1.32 s | 29.9 / 39.2 s | 135 s (2.00) |
| 맨까송 realtime, fixes | 0.261 (3 / 7 / 16) | 0.513 | 0 | 20 | 0.99 / 1.30 s | 62.0 / 66.0 s | 173 s (2.57) |
| 맨까송 realtime, fixes + reach-back | 0.273 (3 / 6 / 16) | 0.611 | 0 | 22 | 0.61 / 1.15 s | 26.6 / 76.2 s | 170 s (2.53) |
| ... + live waits for scores | 0.370 (5 / 11 / 16) | 0.465 | 0 | 35 | 1.17 / 1.66 s | 92.5 / 128.6 s | 211 s (3.14) |
| ... + L2 after 10 s (live does not wait) | 0.273 (3 / 6 / 16) | 0.600 | 0 | 2 | 2.24 / 10.20 s | 37.0 / 37.3 s | 110 s (1.64) |
| ... + live waits + L2 after 10 s | **0.538** (7 / 10 / 16) | 0.556 | 0 | 2 | 2.92 / 9.48 s | 32.2 / 32.6 s | 117 s (1.74) |
| 관제탑 post (control, this code) | **0.860** (37 / 47 / 39) | 0.800 | 0 | — | — | — | 655 s (1.25) |
| 관제탑 realtime #383 (before) | 0.408 (10 / 10 / 39); #383's scorer: 0.610 (18 / 20) | 0.735 | **6,777** | 76 | 0.99 / 1.51 s | 21.5 / 25.6 s | 563 s (1.08) |
| 관제탑 realtime, fixes + reach-back | 0.747 (28 / 36 / 39) | 0.683 | **0** | 185 | — (6 L1 events) | 1,311 / 1,733 s | 2,291 s (4.38) |
| 관제탑 realtime, + live waits + L2 after 10 s | **0.837** (36 / 47 / 39) | 0.773 | **0** | 22 | 8.42 / 20.1 s | 282 / 437 s | 944 s (1.81) |

- F1 is of what the Store kept (`event_states`, who from the stored bindings). #383 scored every event of the pose dump,
  which in realtime also holds events the Store dropped (an L2 pre-roll's, the live lane's inside a range L2 owns, one
  event seen by two lanes): on #383's 관제탑 run that gave 0.610 for 132 events, the Store kept 60 (0.408). On 맨까송 the
  two agree (0.381). Post: the same in both.
- Latency = when the Store had the count (`committed_ms`, the `--realtime` clock shift removed) minus the event's own
  end, over every counted event of the lane (L1: final at once; L2: `decided_by: catch_up`).
- Run-to-run spread is large in realtime: the same configuration gave 0.261 and 0.273 on 맨까송, and the boundaries fall
  differently every run. Post gave the same events as Main's post runs.
- 관제탑 after the fixes: forks wait for their scores, so L2 is slower; 185 intervals covered 481.6 of 522 s, up to 161
  were pending, and corrections came up to 29 minutes late. Accuracy rose (0.61 -> 0.75, nothing lost), latency became
  unusable for a live view.

## 5. What would make realtime equal post

Realtime here exceeds the machine (RTMW-l + YOLOX-m + SCRFD/LVFace/PersonViT for up to 4 people: post itself runs at
RTF 1.25-1.78). In decision 41's design the live lane's counts are final and L2 corrects intervals, each a fresh chain
of forks; every boundary restarts the tracker, the identity state and the scorer's timing, and post has none. The
fixes above make each boundary lose less, but the number of boundaries grows exactly when the machine is short, and the
count then depends on where they fall. A design that gives post's count by construction:

- one **settling lane** that never jumps: every frame in capture order, the person binding waiting for its scores (what
  post does), late when the machine is short;
- an **L1 preview** (a fork that jumps to the newest frame while the settling lane is behind) whose counts are
  `state: provisional`; the settling lane then marks each `final` or `revoked` and adds what L1 missed (the Store's
  `event.revision`, `gamst/counting.py`, already used for words; the HUD already draws "-1 취소" and "+1 추가").

This changes decision 41 ("live counts are final; nothing is revoked") and is not implemented here. Until then the
measured trade-off is the "live waits + L2 after 10 s" rows: `--set person_binding.wait_for_scores=true` and
`catch_up.lag_ms` 10000 give 관제탑 0.837 vs post 0.860 and 맨까송 0.538 vs 0.600, at an L1 latency of p50 8.4 / 2.9 s,
max 20.1 / 9.5 s, and L2 corrections p50 282 / 32 s.

## Commands

- Runs: `scratchpad/rtgap/rt_run.sh NAME gwan|man MOVEMENT realtime|post` (as #383's `gamst_rt.sh` with this branch's
  code; refuses to start below the floor + 300 MB), via `try-it/guard.sh`. Extra settings by `EXTRA="--set ..."`.
- Scores: `scratchpad/rtgap/score.py NAME CLIP` (#383's `gamst_rt_score.py` plus what the Store kept: the
  `event_states` events with who from the stored bindings; on #383's run both give 0.381). Outputs:
  `try-it/testbed/rtgap/` (not in the repository).
