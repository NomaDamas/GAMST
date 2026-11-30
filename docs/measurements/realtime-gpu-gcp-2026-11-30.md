# Realtime on an NVIDIA GPU (GCP L4): does it keep up, and does realtime equal post? (2026-11-30)

Measured on a GCP VM (project `songsuro`, the owner's credits, approved: "하드웨어 필요하면 gcp로 진행"), code of Main after
PR #384 (`fix/realtime-post-gap`) plus one commit of this branch (ONNX `device: cuda`). Same configuration, clips,
references and scorer as `realtime-post-gap-2026-11-28.md`: RTMW-l 384x288 + YOLOX-m, SCRFD + LVFace + PersonViT person
binding (face 0.15 / reject 0.10, reject_after 2, body 0.85, reach_back, `감스트.person.json`); 관제탑 the rule + 7
examples in search mode (`gwan_search.json`), 맨까송 the punch rule (`man_best.json`); the owner's truth v2
(`docs/ground-truth/2026-11-28/v2/`), F1 of the events the Store kept (`score.py`, 0.5 s, example ranges left out).
Every number below is measured on this VM unless it says Mac; the Mac numbers are those of
`realtime-post-gap-2026-11-28.md`. Each GPU condition ran twice.

## 요약 (한국어)

- **무엇을 쟀나:** 사장님 승인으로 GCP(`songsuro`)에 NVIDIA L4 GPU 한 장짜리 VM(`g2-standard-8`)을 만들어, Mac과 같은
  설정·같은 클립·같은 채점으로 post와 실시간(`--realtime`)을 각각 두 번씩 돌렸습니다. 다섯 모델(RTMW-l, YOLOX-m, SCRFD,
  LVFace, PersonViT)이 모두 CUDA에서 돌았습니다(Mac은 포즈만 GPU, 얼굴·몸은 CPU).
- **post는 L4에서 실시간보다 빠릅니다.** 처리 시간 기준 RTF 맨까송 **0.76**(Mac 1.56-1.59), 관제탑 **0.84**(Mac 1.30). 모델은
  3-15배 빨라졌습니다(포즈 프레임당 28-30 → 8-9 ms, 얼굴·몸 대기 23-32 → 4 ms). 모델 로딩까지 넣은 벽시계는 1.04 / 0.89입니다.
- **이제 병목은 GPU가 아니라 호스트(파이썬 한 프로세스)입니다.** 호스트가 모델을 기다린 시간이 0이고, GPU는 31-34 %만
  바빴습니다. 저장소·규칙·연결 판단 같은 파이썬 단계는 이 Xeon에서 Mac보다 2-3배 느립니다.
- **그런데 실시간은 관제탑에서 따라가지 못했습니다.** 실시간에서는 프레임이 하나씩 들어와 포즈를 한 번에 2-3프레임만 묶습니다
  (post는 8). 관제탑은 38-53초에 처음 뒤처졌고, 그 뒤 2.4초마다 L2로 넘겼습니다(195 / 200번). 라이브가 본 프레임은 54-55 %,
  L2 보정은 p50 995-1,143초 늦게, 끝나는 데 1,943-1,965초(RTF 3.7)가 걸렸습니다. 맨까송(360p)은 따라갔습니다
  (라이브 98-100 %, L2 1번 / 0번, L1 지연 p50 0.09-0.32초, 최대 1.0-1.2초).
- **감스트 F1 (저장소가 남긴 사건):**

  | | 관제탑 | 맨까송 |
  |---|---|---|
  | GPU post (2회, 같음) | **0.810** (32/40/39) | **0.333** (4/8/16) |
  | GPU 실시간 (2회) | **0.805** / **0.827** (31/38, 31/36) | **0.095** / **0.690** (1/5, 10/13) |
  | Mac post | 0.860 | 0.600 |
  | Mac 실시간 (#384 기본값) | 0.747 | 0.261 / 0.273 |

  - 관제탑은 GPU 실시간 ≈ GPU post입니다(감스트 맞음 31 vs 32). 다만 모두 F1은 0.70 / 0.68 vs 0.81이고, 맞은 사건이 거의
    전부 L2 보정이라 몇십 분 늦습니다. "실시간 = post"를 지연 없이 이룬 것은 아닙니다.
  - 맨까송은 L2 경계가 없던 실행(실시간 #2)도 post와 다릅니다(0.690 vs 0.333). 같은 실시간 두 번이 0.095와 0.690입니다.
- **GPU post가 Mac post와 다른 이유:** 동작을 세는 것은 비슷하고(맨까송 감스트 펀치 16개 중 어떤 사람으로든 찾은 것 Mac 12,
  GPU 10; 관제탑 39 / 38), 차이는 **누구인지**입니다(감스트로 이름 붙은 것 9 vs 4, 37 vs 32). 얼굴·몸 모델을 CPU로 돌려도 GPU
  결과와 똑같았으므로(0.333, 4/8) 얼굴·몸 모델의 장치는 원인이 아닙니다. 남은 것 중 잰 차이는 **포즈 관절 값(CoreML vs
  CUDA)**입니다: 확신 높은 관절은 거의 같고(p95 0.003), 확신 낮은 관절이 다릅니다(p95 0.18). 이것이 추적 → 사람 연결을 바꾼
  것으로 보이지만 확정은 아닙니다(전부 CPU로 돌린 기준 실행이 16초에서 멈춰 결과가 없습니다). 사람 연결이 이렇게
  흔들리는 것이 이번에 드러난 가장 큰 문제입니다.
- **비용:** 예상 시간당 약 $0.87(카탈로그 가격), 예상 3시간 ≈ $2.6, 6시간 자동 삭제 상한 ≈ $5.3, 예산 $15. 실제는 시간 × 가격으로
  19:20 UTC까지 약 2.1시간 ≈ $1.9(청구서 값 아님).
- **삭제는 아직 안 됐습니다(사장님 몫).** 제 삭제 명령은 권한 분류기가 막았습니다. VM, 디스크, 방화벽 규칙, 서브넷, 네트워크,
  프로젝트 `ssh-keys` 메타데이터가 남아 있습니다. 명령은 5절에 있습니다. VM과 디스크는 늦어도 23:12 UTC에 자동 삭제됩니다.
- **다음 측정 제안:** (1) 실시간 라이브 레인이 post처럼 8프레임씩 묶을 수 있는지, (2) 호스트 파이썬 단계(저장소 5.5 ms, 규칙
  4.4 ms, 연결 2.0 ms)를 나누는 것, (3) 사람 연결이 포즈의 작은 수치 차이에 흔들리지 않게 하는 것(정확도 기준으로).

## 1. The machine and what it took

| | |
|---|---|
| VM | `g2-standard-8` (8 vCPU Intel Xeon, 32 GB), **1 x NVIDIA L4** (23 GB, driver 580.178.04), us-central1-a, image `common-cu129-ubuntu-2204-nvidia-580`, 100 GB pd-balanced, labels `owner=gamst,purpose=realtime-gpu` |
| host environment | Python 3.11.14 (uv), numpy 2.4.6, opencv-python 4.14.0.94, pillow 13.0.0, websockets 15.0.1 (as the Mac's `try-it/host`) |
| model worker environment | rtmlib 0.0.16, numpy 2.2.6, opencv(-contrib)-python 5.1.0.95, **onnxruntime-gpu 1.32.0** (CUDA 13.5 runtime, cuBLAS 13.10, cuDNN 9.28 from PyPI) instead of onnxruntime 1.32.0 (as the Mac's `try-it/venvs/rtmlib`) |
| where each model ran | RTMW-l, YOLOX-m, SCRFD, LVFace-B, PersonViT-B: all **CUDA** (`device: cuda` in the profile). Mac: RTMW and YOLOX on CoreML (GPU), SCRFD, LVFace and PersonViT on the CPU (lesson 116) |
| weights | the Mac's files, same sha256 (`rtmw bd033156…`, `yolox 3dea6513…`, `lvface 9d834ed8…`, `scrfd 5838f7fe…`, `personvit 46810e4b…`) |

What was needed (generic, in this branch):

1. **`device: cuda`** for `rtmw.pose` (RTMW + YOLOX) and for `person_match.onnx_session` (SCRFD, LVFace, PersonViT):
   ONNX Runtime's CUDA execution provider. GAMST knew only `cpu` and `coreml`. `gamst/crew/os_profiles.py`'s
   `linux-cuda` profile describes the platform (docker + NVIDIA toolkit + Triton) but chooses no ONNX provider, so the
   profile's `config.device` is the switch. RTMW on CUDA uses one session for every batch size (all crops of a call in
   one run, sizes 1-16 warmed up at start); CoreML needed one session per fixed size.
2. **Refuse a CPU fallback.** ONNX Runtime silently runs on the CPU when the CUDA provider does not load. The first try
   did exactly that (`libcublasLt.so.13: cannot open shared object file`); the new `cuda_session` refused to start
   instead of reporting a CPU run as a GPU one.
3. **`onnxruntime.preload_dlls()`** before the session: the CUDA and cuDNN libraries from PyPI wheels are not on the
   loader's path. With it every session reported `['CUDAExecutionProvider', 'CPUExecutionProvider']`.
4. **Two environments**, as on the Mac: the host's OpenCV 4.14 and rtmlib's 5.1 cannot share one; the non-headless
   OpenCV needed `libgl1`.

Single-call speeds on the L4 (synthetic input, 20 calls, p50): RTMW-l 6.4 ms for 1 crop, 14.7 ms for 4, 25.9 ms for 8;
YOLOX-m 17.2 ms on a 720p frame (pre/post-processing on the CPU included); SCRFD 12.0 ms; LVFace 5.1 ms; PersonViT 3.9 ms.

## 2. Post on the GPU

| run | 감스트 F1 (matched / said / truth) | everyone F1 | lost | processing s (RTF) | wall s incl. start (RTF) |
|---|---|---|---|---|---|
| 맨까송 post #1 | 0.333 (4 / 8 / 16) | 0.488 (10 / 25) | 0 | 51.0 (**0.76**) | 69.9 (1.04) |
| 맨까송 post #2 | 0.333 (4 / 8 / 16) | 0.488 (10 / 25) | 0 | 51.2 (0.76) | 69.6 (1.04) |
| 맨까송 post, Mac | 0.600 (9 / 14 / 16) | 0.571 (12 / 26) | 0 | 107 (1.59) | 120 (1.78) |
| 관제탑 post #1 | 0.810 (32 / 40 / 39) | 0.808 (59 / 85) | 0 | 438.8 (**0.84**) | 463.2 (0.89) |
| 관제탑 post #2 | 0.810 (32 / 40 / 39) | 0.808 (59 / 85) | 0 | 438.7 (0.84) | 463.0 (0.89) |
| 관제탑 post, Mac | 0.860 (37 / 47 / 39) | 0.800 | 0 | 43.4 ms per frame (1.30, the timed run) | 655 (1.25) |

- Processing = the report's `run_s` (first frame to last); wall adds starting the workers and loading the five models
  (about 19-25 s here). Post is the same twice on the GPU (same events), as on the Mac.
- **Post keeps up on the L4**: 25.4 / 28.0 ms per frame against a 33.4 / 33.3 ms budget.

### Stages, ms per frame (mean), GPU vs Mac

The `scripts/stage_timing` hook (as for the Mac table, `realtime-post-gap-2026-11-28.md` 5); GPU = post #1 (post #2
within 0.1 ms on every stage).

| stage | 관제탑 GPU | 관제탑 Mac | 맨까송 GPU | 맨까송 Mac |
|---|---|---|---|---|
| decode | 1.96 | 2.3 | 0.92 | 1.1 |
| detector (YOLOX-m) | 1.57 | 2.6 | 2.39 | 4.1 |
| pose (RTMW-l) | **8.21** | **28.3** | **9.40** | **30.4** |
| pose pre/post-processing + transfer + tracker | 7.19 | 3.6 | 6.00 | 3.5 |
| identity wait (SCRFD + LVFace ‖ PersonViT) | **4.06** | **23.4** | **4.41** | **32.3** |
| binding (who) | 1.96 | 0.8 | 1.06 | 0.5 |
| rule / examples + channels + repetition | 5.56 | 2.7 | 2.61 | 1.2 |
| Store | 5.49 | 1.9 | 4.43 | 1.8 |
| **stage sum** | 36.0 | 65.6 | 31.2 | 74.9 |
| **per frame, wall** | **28.0** (RTF 0.84) | 43.4 (RTF 1.30) | **25.4** (RTF 0.76) | 52.2 (RTF 1.56) |
| host waiting on the models | **0.0** | 32.1 | **0.0** | 45.0 |

One model call, ms (mean; 관제탑 / 맨까송): SCRFD 21.3 / 20.3 (Mac 137 / 154), LVFace 7.0 / 8.7 (Mac 76 / 85),
PersonViT 6.8 / 7.9 (Mac 122 / 139), RTMW session call 52.6 / 53.3 holding about 13 crops (Mac 99 for about 8),
YOLOX 23.6 / 20.5 (Mac 33-35).

- **The models are 3-15x faster; the host is now the limit.** The host never waited on a worker (0.0 ms), its process
  used 374 s of CPU in a 439 s run (관제탑), and the GPU was 31-34 % busy (`nvidia-smi` every 2 s, 3.4 GB used). The
  Python stages (Store, rules, binding, pose pre/post-processing) are 2-3x slower on this Xeon than on the M2 Pro.
- Per person (관제탑, frames with 1 / 2 / 3 / 4 people): pose 6.8 / 11.7 / 18.9 / 25.4 ms, identity wait 1.5 / 3.5 / 5.9
  / 8.8 ms, stage sum 25.3 / 33.4 / 46.1 / 58.4 ms (Mac 30.9 / 59.5 / 91.2 / 130.4). Two people now sit at the
  budget, three and four over it; the clip's mix averages under it.

## 3. Realtime on the GPU (`--realtime`, the file at its own pace, #384 defaults)

| run | 감스트 F1 (matched / said / truth) | everyone F1 | lost | live lane's frames (L1 share) | L2 intervals | L1 latency p50 / max | L2 latency p50 / max | processing s (RTF) | wall s |
|---|---|---|---|---|---|---|---|---|---|
| 맨까송 realtime #1 | 0.095 (1 / 5 / 16) | 0.474 (9 / 22) | 0 | 1,980 / 2,013 (98.4 %) | 1 | 0.09 / 1.22 s (22 events) | — (0 events) | 67.2 (1.00) | 95.6 |
| 맨까송 realtime #2 | 0.690 (10 / 13 / 16) | 0.550 (11 / 24) | 0 | 2,013 / 2,013 (100 %) | 0 | 0.32 / 0.96 s (24) | — | 67.2 (1.00) | 95.5 |
| 맨까송 post (GPU) | 0.333 (4 / 8 / 16) | 0.488 | 0 | — | — | — | — | 51.0 (0.76) | 69.9 |
| 맨까송 realtime, Mac (#384 defaults, 2 runs) | 0.261 / 0.273 | 0.513 / 0.611 | 0 | — | 20 / 22 | 0.99 / 1.30; 0.61 / 1.15 s | 62 / 66; 27 / 76 s | — | 173 / 170 (RTF 2.57 / 2.53) |
| 관제탑 realtime #1 | 0.805 (31 / 38 / 39) | 0.704 (44 / 64) | 0 | 8,554 / 15,670 (54.6 %) | 195 | — (0 L1 events) | 995 / 1,380 s (65) | 1,905 (3.65) | 1,943 |
| 관제탑 realtime #2 | 0.827 (31 / 36 / 39) | 0.682 (44 / 68) | 0 | 8,464 / 15,670 (54.0 %) | 200 | — (0 L1 events) | 1,143 / 1,401 s (68) | 1,928 (3.69) | 1,965 |
| 관제탑 post (GPU) | 0.810 (32 / 40 / 39) | 0.808 | 0 | — | — | — | — | 438.8 (0.84) | 463.2 |
| 관제탑 realtime, Mac (#384 defaults) | 0.747 (28 / 36 / 39) | 0.683 | 0 | — | 185 | — (6 L1 events) | 1,311 / 1,733 s | — | 2,291 (RTF 4.38) |

- L1 share = frames the live lane processed / frames of the clip. L2 intervals = `catch_up.skips` (the live lane
  jumping ahead; `score.py`'s `l2_handoffs` counts only the log lines with a positive "fell N ms behind" and gave 5 / 2
  here). Latency = when the Store had the count (`committed_ms`, clock shift removed) minus the event's end (`lat.py`).
- **맨까송 keeps up in realtime** (processing = the clip's 67.2 s, at most one L2 interval). **관제탑 does not**: the live
  lane first fell behind at 53.5 s (#1) / 38.1 s (#2), then every 2.4 s (p50); up to 165 intervals waited at once.
- **Why realtime falls behind when post does not.** Post's pose calls carry 8 frames each (253 calls for 맨까송's 2,013
  frames); realtime's carry 2.3-2.8 (711 / 867 calls), because frames come one at a time at the clip's pace: the same
  frames cost more calls (pose busy 43 s of 67 s on 맨까송 realtime against 36 s in post). On 관제탑 (720p, 2.2 people on
  average) that is over the budget; once L2 forks start they run in the same host process as the live lane (the host
  is the limit, section 2), so each interval makes the next more likely.
- **Realtime vs post on the GPU.** 관제탑: 감스트 31 vs 32 matched (0.805 / 0.827 vs 0.810), everyone 44 vs 59 matched
  (0.70 / 0.68 vs 0.81); the matched events are L2 corrections, p50 17-19 minutes and at most 23 minutes after the event. 맨까송: realtime #2 had no
  L2 interval at all and still differed from post (0.690 vs 0.333), and the two realtime runs differed from each other
  (0.095 vs 0.690) with one interval between them; see 4.

## 4. Why GPU post is not Mac post

Counting vs naming, 감스트's truth occurrences (example ranges left out) found by an event of anyone, and found by an
event named 감스트:

| run | 감스트 in the truth | found (anyone) | named 감스트 |
|---|---|---|---|
| 맨까송 post, Mac | 16 | 12 | 9 |
| 맨까송 post, GPU (#1, #2) | 16 | 10, 10 | 4, 4 |
| 맨까송 post, GPU, face + body on the CPU (ablation) | 16 | 10 | 4 |
| 맨까송 realtime, GPU #1 / #2 | 16 | 9 / 11 | 1 / 10 |
| 맨까송 realtime, Mac (`man_rt2`, #384) | 16 | 11 | 3 |
| 관제탑 post, Mac | 39 | 39 | 37 |
| 관제탑 post, GPU (#1, #2) | 39 | 38, 38 | 32, 32 |
| 관제탑 realtime, GPU #1 / #2 | 39 | 32 / 32 | 31 / 31 |
| 관제탑 realtime, Mac (`gwan_rt`, #384) | 39 | 32 | 28 |

- **Counting moves by 0-3; naming moves by up to 9.** The person binding is the part that changes.
- **Not the identity models' device.** 맨까송 post with RTMW on CUDA and SCRFD / LVFace / PersonViT on the CPU (as on
  the Mac) gave exactly the GPU post's result: 0.333 (4 / 8 / 16), everyone 0.488 (10 / 25), 180 face embeddings
  (RTF 1.65 with the identity models on the CPU: they are this VM's cost too).
- **The pose model's numbers: the remaining difference that was measured** (a cause by elimination, not proven; see
  the next point). 맨까송 post, GPU vs Mac, the same frames (2,013 each), people matched by box: boxes p50
  0.001 apart (normalized); 60 frames have a different number of people. Joints with a raw score ≥ 3 (56,150): p50 0.0007,
  p95 0.0028, p99 0.0059 apart; joints with a raw score < 1.5 (4,431): p50 0.001, p95 0.18, p99 0.46 apart. CoreML's ML
  Program and CUDA compute in different precisions; the confident joints agree, the uncertain ones jump. The tracker and
  the binding take that difference to who.
- **Not settled:** an fp32 CPU reference for everything (`profile-allcpu.json`) stalled at clip second 16 of 맨까송 (the
  workers idle, no error in the log) and was stopped after 28 minutes; not diagnosed. So which of Mac and GPU is
  "closer to fp32" is not measured.
- On the GPU, post is the same twice (bit-identical events), so post is a fair control on one machine. Across machines
  the controls differ (0.810 vs 0.860, 0.333 vs 0.600): F1 compared across devices measures the device as well.

## 5. Cost, resources and deletion

**Estimate (written before creating anything)**, Cloud Billing Catalog API, Compute Engine OnDemand SKUs effective
2026-11-29T08:00Z, us-central1:

| item | price | per hour |
|---|---|---|
| G2 Instance Core, 8 vCPU | $0.024988212 / vCPU-h | $0.19991 |
| G2 Instance Ram, 32 GiB | $0.002927448 / GiB-h | $0.09368 |
| Nvidia L4 GPU, 1 | $0.560040239 / h | $0.56004 |
| **g2-standard-8** | | **$0.85363** |
| Balanced PD, 100 GiB | $0.10 / GiB-month | $0.0137 |
| ephemeral external IPv4 (published list price, not queried) | | ~$0.005 |
| **total** | | **~$0.872** |

Expected 3 h ≈ $2.6. Guard: `--max-run-duration=6h --instance-termination-action=DELETE` (≤ ~$5.3). Budget $15.
Quota before creating: GPUS_ALL_REGIONS 1 (usage 0), NVIDIA_L4_GPUS us-central1 1 (usage 0). A T4 (`n1-standard-8` + T4)
would have been $0.730 / h; the L4 was taken (newer, quota 1).

**Actual (hours × price, not the bill):** created 2026-11-29 17:12:07 UTC; the measurements ended 19:15 UTC and every
output was downloaded at 19:17 UTC. Up to 19:20 UTC: 2.13 h × $0.872 ≈ **$1.86**. Each further hour until the deletion
adds $0.87; at the guard's deletion (23:12 UTC) the total would be ≈ $5.2. The billing account's figure was not read.

**What was created** (nothing else in `songsuro` or any other project was changed, except the `ssh-keys` item below):

| resource | where | label / description |
|---|---|---|
| VM `gamst-rt-l4` | us-central1-a | labels `owner=gamst,purpose=realtime-gpu`; no service account, no scopes |
| boot disk `gamst-rt-l4` (100 GB pd-balanced, auto-delete) | us-central1-a | labels `owner=gamst,purpose=realtime-gpu` |
| VPC network `gamst-rt-net` (custom) | global | description `owner=gamst,purpose=realtime-gpu` (networks take no labels) |
| subnet `gamst-rt-subnet` 10.201.0.0/24 | us-central1 | description as above |
| firewall rule `gamst-rt-allow-ssh` (tcp:22 from one /32, the measuring Mac's address) | `gamst-rt-net` | description as above |
| project metadata item `ssh-keys` (one public key) | project `songsuro` | written by `gcloud compute ssh`; the project had no `ssh-keys` item before |

The clips, the person reference, the exemplars and the five weight files were copied to the VM's own disk only (no
bucket); they go with the disk. The scratch copies on the Mac were removed after the upload.

**Deletion: not done; it is the owner's action.** My delete commands were refused by the session's permission
classifier (and a first attempt had sent `--project songsuro` as one word from zsh, so gcloud fell back to another
project and changed nothing). Until someone runs the commands below, everything in the table remains; the guard
deletes the VM and its disk at about 23:12 UTC on 2026-11-29 but not the network, the subnet, the firewall rule or the
`ssh-keys` item.

```
G=~/google-cloud-sdk/bin/gcloud
$G compute instances delete gamst-rt-l4 --project songsuro --zone us-central1-a --delete-disks=all --quiet
$G compute firewall-rules delete gamst-rt-allow-ssh --project songsuro --quiet
$G compute networks subnets delete gamst-rt-subnet --project songsuro --region us-central1 --quiet
$G compute networks delete gamst-rt-net --project songsuro --quiet
$G compute project-info remove-metadata --project songsuro --keys=ssh-keys
# check: all four lists empty of gamst-rt-*, and no ssh-keys item
$G compute instances list --project songsuro
$G compute disks list --project songsuro
$G compute firewall-rules list --project songsuro --filter="name~gamst"
$G compute networks list --project songsuro
$G compute project-info describe --project songsuro --format="json(commonInstanceMetadata.items)"
```

## Commands

- `scripts/gpu_gcp/` (no clips, no weights): `setup.sh` builds the two environments and the profile
  (`profile-cuda.json.in`: every model `device: cuda`); `run.sh NAME gwan|man post|realtime [prof]` is the Mac's
  `rt_run.sh` configuration with the VM's paths (`PROFILE=` picks another profile, `EXTRA="--set ..."` adds settings;
  `prof` adds the `scripts/stage_timing` hook); `abl.sh` writes `profile-embcpu.json` / `profile-allcpu.json` and runs
  맨까송 post with each. The 8 runs went one after the other, each condition twice: 맨까송 post, realtime, 관제탑 post,
  realtime; then the ablations.
- Scores: the 2026-11-28 `score.py NAME CLIP` (Store-kept events) and `lat.py` on the downloaded outputs
  (`RTGAP_OUT=<folder>`); stage tables: `PROF_ROOT=<folder>/prof python3 scripts/stage_timing/prof_sum.py NAME`.
  Outputs (pose dumps, reports, logs, `nvidia-smi` samples) are in this session's scratch folder `gcp/out/`, not in
  the repository; the clips never left the VM's disk.
