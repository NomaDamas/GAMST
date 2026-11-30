# The identity models on CoreML: same weights, the same results, a shorter identity wait (2026-11-30)

Branch `perf/identity-coreml` from Main (`feat/humansense-20261112-154922` after #384). This Mac (Apple silicon,
macOS 15.6, ONNX Runtime 1.32.0 in the `rtmlib` environment). Owner clips 관제탑 and 맨까송, truth v2
(`docs/ground-truth/2026-11-28/v2/`), the scorer of #384 (what the Store kept). Configuration of every run: Main's
chosen one, as in `docs/measurements/realtime-post-gap-2026-11-28.md` (RTMW-l + YOLOX-m on CoreML, SCRFD + LVFace-B +
PersonViT-B binding, face 0.15 / reject 0.10, reject_after 2, body 0.85, reach_back, `감스트.person.json`). Every
heavy run went through `try-it/guard.sh` with `GAMST_SPILL_FLOOR_GB=5`. Every number below is measured unless it says
otherwise.

Not in Main and so not in these runs: #386 (identity stitch, not merged) and #387. The `cuda` device of #385
(`exp/realtime-gpu-gcp`, not merged) is cherry-picked here (commit `feat(onnx): device 'cuda' ...`), because the
host choice below names it.

## 요약 (한국어)

**한 줄:** 얼굴·몸 모델 3개(SCRFD, LVFace-B, PersonViT-B)를 **같은 파일·같은 가중치 그대로** CPU에서 CoreML(GPU,
fp32)로 옮겼습니다. 결과(임베딩, 얼굴 찾기, 누구인지 판단, F1)는 CPU와 같고, 얼굴·몸 비교 대기는 3-4배 줄었습니다.
하지만 포즈와 같은 GPU를 나눠 쓰게 되어, 화면에 2명이면 여전히 33 ms 예산을 넘습니다(포즈만 34 ms).

- **바꾼 것:** 모델은 그대로이고 실행 장치만 바꿨습니다. CoreML이 그대로는 LVFace를 25조각으로 나눠 CPU와 오가며
  돌려서 오히려 느렸습니다(85 ms vs CPU 67 ms). ViT의 `qkv[0]`(5차원 Gather)를 CoreML이 못 받아서입니다. 같은 원소를
  고르는 정확히 같은 연산(Slice + Squeeze)으로 바꾸니 한 조각으로 다 들어갔고(CPU에서 결과가 비트 단위로 같음),
  ONNX Runtime의 MatMul+Add 합치기를 CoreML에서만 끄니 캐시가 작아지고 더 빨라졌습니다.
- **같은지 먼저 확인 (두 클립의 실제 크롭 3,906개):** LVFace 코사인 1.0000000(같은 얼굴 크롭), PersonViT 1.0000000,
  SCRFD 얼굴 개수·사용 여부가 바뀐 곳 0, 누구인지 다시 돌려 본 결과(binding replay)는 CPU와 사건 하나까지 같음
  (상자 37,463개 중 다른 "누구" 0). ALL(뉴럴 엔진 포함)과 CPUOnly도 같았고, **CPUAndGPU를 골랐습니다**: 가장 빠르고
  설계상 fp32입니다.
- **속도 (post, 단계별 계측):**

  | | 관제탑 CPU | 관제탑 CoreML | 맨까송 CPU | 맨까송 CoreML |
  |---|---|---|---|---|
  | SCRFD 한 번 (파이프라인 안) | 137-217 ms | **34 ms** | 154-192 ms | **35 ms** |
  | LVFace 한 번 | 76-129 ms | **35 ms** | 85-121 ms | **39 ms** |
  | PersonViT 한 번 | 122-191 ms | **38 ms** | 139-169 ms | **42 ms** |
  | 얼굴·몸 비교 대기 / 프레임 | 23-37 ms | **7.8 ms** | 32-41 ms | **9.5 ms** |
  | 실제 프레임당 (예산 33.3) | 43.4 / 59.2 ms | **44.3 ms** | 52.2 / 62.5 ms | **45.3 ms** |
  | RTF (post) | 1.30 / 1.78 | **1.33** | 1.56 / 1.87 | **1.36** |
  | 얼굴·몸 작업자 CPU 시간 | 2,389 / 3,565 s | **110 s** | 543 s | **29 s** |

  CPU 칸의 두 숫자는 같은 날 다른 시간·다른 부하(부하 10.0 / 15.7, 8.6)의 CPU 실행입니다. CoreML 실행의 부하는 3.9-5.0이었습니다.
  관제탑은 조용한 CPU 실행(43.4 ms)과 비교하면 벽시계가 줄지 않았습니다: post는 이제 포즈(같은 GPU)가 속도를 정합니다.
- **사람 수별 (관제탑, 포즈 / 얼굴·몸 대기 / 단계 합, ms):** 1명 17.7 / 3.1 / 29.2, **2명 34.4 / 6.8 / 50.7**,
  3명 51.1 / 10.9 / 73.5, 4명 68.3 / 20.0 / 101.7 (CPU: 2명 30.3 / 20.3 / 59.5). **2명은 아직 33 ms 안에 안 들어갑니다**
  (포즈 혼자 34 ms).
- **정확도:** post F1은 CPU와 똑같습니다(관제탑 0.860 = 37/47/39, 맨까송 0.600 = 9/14/16, 얼굴·몸 점수 개수까지 같음).
  실시간 맨까송은 #384의 0.26 / 0.27에서 **0.38 / 0.55**(2회)로 올랐지만 post(0.600)보다는 아래이고, 라이브 레인이
  맡은 구간은 51-55 %에서 24-29 %로 줄었습니다(포즈가 GPU를 나눠 써서). 관제탑 실시간은 1회만 돌렸고 0.747(#384, 1회)에서 0.667로 낮았습니다(맞음 28 → 23). 두 경우 모두 클립의 92-94 %를 L2가 맡았고 확정이 16-29분 늦었습니다; 1회 대 1회라 CoreML 때문이라고 말할 수 없습니다. 두 번째 관제탑 실시간은 디스크가 3.8-5.1 GB로 내려가 돌리지 못했습니다.
- **자동 선택:** Apple silicon이면 CoreML(CPUAndGPU), NVIDIA GPU가 있으면 CUDA, 그 밖에는 CPU. `--set
  person_binding.device=cpu`로 바꿀 수 있고, `get_pipeline`·보고서·HUD에 어디서 도는지 나옵니다.
- **디스크:** CoreML 캐시가 2.0 GB입니다(LVFace 1.3 GB). 오늘 이 Mac은 빈 공간이 4.7-8.2 GB를 오가서(스왑, 다른 작업),
  실행마다 7.6 GB가 비기를 기다렸다가 돌리고, 5.1 GB 아래로 내려가면 멈추고 제 캐시를 지우게 했습니다. **그런데 관제탑 실시간 실행(16:29-17:01) 동안 그 감시가 꺼져 있어서(앞 실행이 남긴 파일 때문), 스왑이 커지며 빈 공간이 3.8 GB까지 내려갔습니다(5 GB 기준 아래). 20:25에 보고 제 캐시를 지워 5.1 GB로 돌렸습니다.**
- **#386(identity stitch)은 Main에 없어서 이 측정에 들어가지 않았습니다.** #385의 `cuda` 장치 코드는 이 브랜치에
  cherry-pick했습니다.

## 1. What changed

- **The same three ONNX files, the same weights** (SCRFD-10GF `5838f7fe…`, LVFace-B `9d834ed8…`, PersonViT-B
  `46810e4b…`); `model_id`s, enrolled references and thresholds are unchanged. Only the execution provider changes:
  ONNX Runtime CPU → ONNX Runtime CoreML (ML Program, `MLComputeUnits` CPUAndGPU).
- **An exact graph rewrite** (`gamst/providers/onnx_rewrite.py`). The CoreML EP refuses `Gather` with a scalar index
  on rank-5 data ("supports 'data' rank up to 4"); ViT attention has three per block (`qkv[0]`, `qkv[1]`, `qkv[2]` after
  a rank-5 permute): 72 in LVFace-B, 36 in PersonViT-B. As is, LVFace-B became **25 CoreML partitions** with the CPU
  between them (584 of 656 nodes on CoreML) and was *slower* on the GPU than on the CPU (85.3 ms vs 67.0 ms a call).
  Each such node is replaced by `Slice(i, i+1)` + `Squeeze` on the same axis: no arithmetic, so the output is
  bit-identical (checked on the CPU for all three models: `np.array_equal` true). After it: **1 partition, 704 of 704
  nodes**. SCRFD has none (137 of 137 nodes as is).
- **ONNX Runtime's MatMul + Add fusion off for CoreML sessions only.** It turns MatMul + Add into Gemm, whose weight the
  CoreML EP writes transposed *into the model text* (LVFace-B's compiled `model.mil` was 1.47 GB of text, its weight
  file 77 MB). Off: same output, smaller cache, faster load and call (table 2).
- **The compile cache** is the one RTMW uses (`coreml_cache` / `coreml_providers` from `rtmw_pose.py`):
  `try-it/cache/coreml/<sha16>-<units>-nofuse-<input size>`, keyed by the file's digest (`COREML_CACHE_KEY`: the
  rewritten graph is given as bytes and has no path to key on), and `clear_dead_coreml_temp()` runs first. No
  `$TMPDIR/onnxruntime-*` copy was left by any run here (checked after each).
- **Where it runs is chosen for the host** (section 6) and shown in `get_pipeline` (`notes.devices`), the report
  (`devices`) and the HUD ("모델 장치: 자세 coreml/CPUAndGPU · 얼굴 coreml/CPUAndGPU (자동) · 몸 …").

## 2. Compile time, load time, cache size and ms per call (one crop, nothing else running in the process)

Measured by `scratchpad/coreml/bench.py` / `bench4.py` (a random input, 5 warm-up calls, 40 timed calls; load average
2-10 at the time). Cold = an empty cache (convert + compile); warm = the same cache again. "CPU / wall" = the process's CPU
time over the call's wall time (CPU < 1: the work ran off the CPU).

| model, provider | cold create | warm create | ms per call mean (p95) | CPU / wall | cache on disk |
|---|---|---|---|---|---|
| SCRFD-10GF, CPU | 0.07 s | 0.03 s | 85.8 (100.7) | 4.95 | — |
| SCRFD-10GF, CoreML CPUAndGPU | 0.5 s (+2.1 s first call) | 0.05 s | **10.4 (12.2)** | 0.19 | 32 MB |
| SCRFD-10GF, CoreML ALL | 0.35 s | 0.05 s | 11.1 (13.9) | 0.19 | 32 MB |
| SCRFD-10GF, CoreML CPUOnly | 0.43 s | 0.04 s | 31.5 (35.3) | 1.42 | 32 MB |
| LVFace-B, CPU | 1.3 s | 0.8 s | 67.0 (85.1) | 4.92 | — |
| LVFace-B, CoreML CPUAndGPU, as is (25 partitions) | 138 s | 68 s | 85.3 (153.6) | 2.87 | 1.9 GB |
| LVFace-B, CoreML CPUOnly, as is (25 partitions) | 78 s | 43 s | 38.9 (47.8) | 5.11 | 1.9 GB |
| LVFace-B, CoreML CPUAndGPU, rewritten | 150 s | 47 s | 14.5 (16.7) | 0.52 | 1.9 GB |
| LVFace-B, CoreML CPUAndGPU, rewritten, no MatMul+Add fusion (**the default**) | 57-66 s | 16-18 s | **11.8** (p50 11.8) | — | **1.3 GB** |
| PersonViT-B, CPU | 0.5 s | 0.5 s | 83.5 (190.3) | 4.40 | — |
| PersonViT-B, CoreML CPUAndGPU, rewritten, no fusion (**the default**) | 5.2 s | 0.4 s | **9.4** (p50 9.4) | — | **0.65 GB** |
| PersonViT-B, CoreML ALL / CPUOnly, rewritten, with the fusion | 156 s | 37 s | — | — | 1.6 GB |

- In the equality pass (real crops, the three models in one process, section 3) the default took 14.0 / 13.0 / 11.2 ms
  a call (SCRFD / LVFace / PersonViT; CPU in the same pass: 104.5 / 82.1 / 75.0 ms on 맨까송, load average 10-25 then),
  ALL 17-22 / 18-23 / 13-14 ms, CPUOnly 35 / 31.5 / 32.6 ms.
- Loading all three from a warm cache took 49 s in the equality pass (71 s cold): the start of a run is that much
  longer than on the CPU (2 s). RTMW's own CoreML sessions take 8 s warm.

## 3. Equality before any default change

Script `scratchpad/coreml/eq.py`: every 4th frame of 맨까송 and every 12th of 관제탑, every track of Main's CPU post run
(`prof/load_*_full/dump.jsonl.gz`), the crops exactly as `PersonBinding` takes them (`head_region` for SCRFD,
`body_crop` for PersonViT), SCRFD at the run's 0.5 threshold, the face kept as `DetectedFaceEmbedder` keeps it
(score >= 0.5, eyes >= 6 px), CPU answers computed once and compared with each unit. 맨까송 1,134 crops (1,132 head
regions, 927 faces, 867 usable), 관제탑 2,772 crops (2,767 / 2,338 / 2,193). Cosines are rounded to 7 decimals.

| | CPUAndGPU (default, no fusion) | ALL (with the Neural Engine) | CPUOnly |
|---|---|---|---|
| LVFace, the same aligned crop: cosine to CPU mean / min / p1 | 1.0000000 / 1.0000000 / 1.0000000 (both clips) | same | same |
| LVFace, each unit's own SCRFD → align → LVFace chain: mean / p1 / min | 맨까송 0.9999996 / 0.9999957 / 0.9998298; 관제탑 0.9999997 / 0.9999958 / 0.9999087 | same digits | 0.9999998 / 0.9999976 / 0.9999358; 0.9999997 / 0.9999956 / 0.9999117 |
| PersonViT: cosine to CPU mean / min | 1.0000000 / 1.0000000 (both) | same | same |
| SCRFD: regions where the number of faces differs | 0 of 1,132 / 0 of 2,767 | 0 / 0 | 0 / 0 |
| SCRFD: regions where "usable face" differs | 0 / 0 | 0 / 0 | 0 / 0 |
| SCRFD: CPU faces with no match (IoU > 0.5) | 0 of 927 / 0 of 2,338 | 0 / 0 | 0 / 0 |
| SCRFD: picked face IoU min; landmark difference (mean of each face's largest); score difference | 1.0; 0.0 px 맨까송, 1e-7 px 관제탑; 0.0 | same | same |
| Binding replay: binding events equal to CPU's | **yes** (154 / 476 events, every one) | yes | yes |
| Binding replay: boxes whose "who" differs from CPU | **0 of 4,415 / 0 of 33,048** | 0 / 0 | 0 / 0 |
| Binding replay: identity per frame P / R (truth v2) | 97.08 % / 69.98 %; 99.70 % / 90.31 % (= CPU) | = CPU | = CPU |
| Binding replay: 감스트 action F1 (matched / said / truth) | 0.621 (9/13/16); 0.857 (33/38/39) (= CPU) | = CPU | = CPU |

- The chain's small differences come from SCRFD's landmarks (differences of about 1e-7 px move the alignment by a hair);
  no face count, no usable/unusable decision and no binding changed.
- **ALL gave CPUAndGPU's numbers to 7 digits**: CoreML did not put these models on the Neural Engine in fp16 (or not in a
  way that changed a digit). How CoreML split the work between GPU and ANE is not measured here (only CPU vs not-CPU).
- Replay (`gamst.eval.binding_replay`, the real `PersonBinding`, Main's settings): the evidence of the sampled frames
  only (a slack of 250 / 450 ms), so its F1 is not the run's F1 (the run's are in section 5); it compares the devices on
  the same frames.
- **Chosen: CPUAndGPU.** Equal to the CPU on every check, the fastest (SCRFD 10.4 vs 11.1 ms on ALL, LVFace and
  PersonViT 13-14 vs 18-23 ms in the same pass), fp32 on the GPU (ONNX Runtime's default `AllowLowPrecisionAccumulationOnGPU` 0, left as is), so
  it does not depend on CoreML keeping the ANE out. CPUOnly is equal too, but 3x slower and still uses the CPU cores.

## 4. Speed in the pipeline (post, stage timing)

`scripts/stage_timing/prof_run.sh NAME clip full` (Main's configuration, post), on this branch: CoreML is the host's
automatic choice; the CPU control is the same run with `--set person_binding.device=cpu`, same day. `load_*_full` are
the CPU runs of 11-30 01:55-02:12 in `realtime-post-gap-2026-11-28.md` (Main's code). One run each. The 1-minute load
average differed a lot between runs (other agents' jobs and apps), and it moves the CPU numbers most.

**Per model call inside the pipeline** (wall mean ms, CPU / wall):

| call | 관제탑 CPU (01:59, load 10.0) | 관제탑 CPU (14:52, load 15.7) | **관제탑 CoreML** (14:38, load 5.0) | 맨까송 CPU (14:36, load 8.6) | **맨까송 CoreML** (14:34, load 3.9) |
|---|---|---|---|---|---|
| SCRFD | 137.4 (4.17) | 216.6 (3.89) | **34.2 (0.29)** | 191.6 (4.28) | **34.7 (0.27)** |
| LVFace-B | 75.7 (5.32) | 128.7 (5.13) | **35.1 (0.29)** | 120.5 (5.28) | **39.4 (0.28)** |
| PersonViT-B | 121.6 (4.08) | 191.3 (3.71) | **37.8 (0.20)** | 168.9 (4.07) | **41.8 (0.19)** |
| a face job (SCRFD + align + LVFace) | 218.6 | 355.9 | **70.3** | 315.9 | **75.3** |
| RTMW-l session (≈7.6 crops) | 99.1 (0.06) | 110.1 | **114.0** | 109.7 | **111.7** |
| process CPU of the face + body workers | 2,389 s | 3,565 s | **110 s** | 543 s | **29 s** |

- In the pipeline the CoreML calls take 34-42 ms, not the 10-14 ms they take alone: they share the GPU with RTMW (whose
  session call is 111-114 ms on CoreML runs vs 99-110 ms on CPU runs). They are still 3-5x faster than on the CPU, and
  the face and body workers use 20x less CPU.

**Per frame** (ms, mean over the clip's frames; "wall" = run time / frames):

| | 관제탑 CPU 01:59 | 관제탑 CPU 14:52 | **관제탑 CoreML** | 맨까송 CPU 01:55 | 맨까송 CPU 14:36 | **맨까송 CoreML** |
|---|---|---|---|---|---|---|
| pose (YOLOX + RTMW, GPU) | 30.9 | 34.6 | 35.5 | 34.5 | 38.0 | 38.4 |
| identity wait | 23.4 | 37.4 | **7.8** | 32.3 | 41.3 | **9.5** |
| everything else (decode, pre/post, binding, rules, Store) | 11.3 | 15.3 | 11.8 | 8.2 | 10.1 | 7.6 |
| sum of stages | 65.6 | 87.3 | **55.0** | 75.0 | 89.4 | **55.5** |
| **wall per frame** (budget 33.3) | 43.4 | 59.2 | **44.3** | 52.2 | 62.5 | **45.3** |
| real-time factor (post, without start-up) | 1.30 | 1.78 | **1.33** | 1.56 | 1.87 | **1.36** |
| load average (1 min, mean) | 10.0 | 15.7 | 5.0 | 10.2 | 8.6 | 3.9 |

- **The identity wait fell 3-4x** (23-41 → 8-10 ms per frame), and the sum of stages by 16-34 ms per frame.
- **The wall did not fall on 관제탑 against the quieter CPU control** (43.4 → 44.3 ms): post is now paced by the pose
  model, which runs on the same GPU (pose 30.9 → 35.5 ms per frame; the host waited for the pose worker, not for the
  identity workers). On 맨까송 the wall fell 52.2 / 62.5 → 45.3 ms. Against the same-day CPU runs (heavier load) both
  clips fell 25-28 %; part of that is the load, which CoreML no longer competes for.
- Start-up: a CoreML run loads the identity models from the cache in about 50 s (CPU: 2 s); the wall_s files include
  it (관제탑 791 s vs run 694 s).

**Per number of people on screen** (ms per frame; pose / identity wait / sum of stages):

| people | 관제탑 frames | 관제탑 CPU 01:59 | **관제탑 CoreML** | 맨까송 frames | 맨까송 CPU 14:36 | **맨까송 CoreML** |
|---|---|---|---|---|---|---|
| 1 | 1,275 | 15.6 / 8.4 / 30.9 | **17.7 / 3.1 / 29.2** | 225 | 18.0 / 19.7 / 43.0 | **17.6 / 3.8 / 25.8** |
| 2 | 10,980 | 30.3 / 20.3 / 59.5 | **34.4 / 6.8 / 50.7** | 825 | 34.0 / 36.9 / 78.1 | **34.3 / 8.2 / 47.9** |
| 3 | 2,805 | 45.6 / 34.8 / 91.2 | **51.1 / 10.9 / 73.5** | 645 | 49.5 / 50.2 / 108.1 | **49.3 / 12.3 / 68.2** |
| 4 | 610 | 59.7 / 58.6 / 130.4 | **68.3 / 20.0 / 101.7** | 210 | 69.1 / 76.0 / 155.7 | **66.2 / 16.8 / 90.6** |

- **Two people still do not fit 33 ms.** The identity wait for two is now 7-8 ms, but the pose alone is 34 ms for two
  people (RTMW-l, about 17 ms per person on the shared GPU). One person fits (26-29 ms).
- Identity for 1-4 people now costs 3-4 / 7-8 / 11-12 / 17-20 ms per frame (CPU: 8-20 / 20-37 / 35-50 / 59-76).

## 5. Accuracy (감스트 F1 by Store-kept events, truth v2)

**Post** (every frame, waits for every score): **the same F1 as the CPU on both clips, and the same evidence**.

| clip | CPU post (Main, 11-30 01:59 / 01:55) | CPU post, this branch, `device=cpu` (14:52 / 14:36) | **CoreML post** (14:38 / 14:34) |
|---|---|---|---|
| 관제탑 search, 감스트 F1 (matched / said / truth) | 0.860 (37/47/39) | 0.860 (37/47/39) | **0.860 (37/47/39)** |
| 관제탑 everyone F1 | 0.800 | 0.800 | 0.800 |
| 관제탑 face / body embeddings, binding jobs | 1,219 / 1,411, 2,086 | 1,219 / 1,411, 2,086 | 1,219 / 1,411, 2,086 |
| 맨까송 punch, 감스트 F1 | 0.600 (9/14/16) | 0.600 (9/14/16) | **0.600 (9/14/16)** |
| 맨까송 everyone F1 | 0.571 | 0.571 | 0.571 |
| 맨까송 face / body embeddings, binding jobs | 180 / 210, 329 | 180 / 210, 329 | 180 / 210, 329 |

**Realtime** (`--realtime`, Main's defaults: the live lane does not wait for scores, L2 after 1 s), CoreML, two runs
per clip, against #384's realtime runs (CPU identity, the same code otherwise; 관제탑 0.747 is the one #384 run, a lower
bound in its own words). L1 share = the part of the clip the live lane kept (not handed to L2). Latency = when the Store
had the count minus the event's own end. The CoreML wall includes about 50 s of model loading.

| run | 감스트 F1 (m/s/t) | everyone F1 | frames lost | L1 share | L2 intervals | L1 latency p50 / max (s) | L2 latency p50 / max (s) | wall (RTF) | load avg |
|---|---|---|---|---|---|---|---|---|---|
| 맨까송 #384 `man_rt` (CPU) | 0.261 (3/7/16) | 0.513 | 0 | 55 % | 20 | 0.99 / 1.30 | 62.0 / 66.0 | 172.5 s (2.57) | — |
| 맨까송 #384 `man_rt2` (CPU, + reach-back = Main) | 0.273 (3/6/16) | 0.611 | 0 | 51 % | 22 | 0.61 / 1.15 | 26.6 / 76.2 | 170.3 s (2.53) | — |
| 맨까송 CoreML run 1 | **0.385** (5/10/16) | 0.579 | 0 | 24 % | 32 | 1.29 / 1.46 | 50.3 / 68.5 | 252.8 s (3.76) | 4.8 |
| 맨까송 CoreML run 2 | **0.552** (8/13/16) | 0.514 | 0 | 29 % | 30 | 0.82 / 1.66 | 45.3 / 59.4 | 169.8 s (2.53) | 2.5 |
| 관제탑 #384 `gwan_rt` (CPU, Main's defaults) | 0.747 (28/36/39) | 0.683 | 0 | 8 % | 185 | — (6 L1 events) | 1,311 / 1,733 | 2,290.5 s (4.38) | — |
| 관제탑 CoreML run 1 | **0.667** (23/30/39) | 0.716 | 0 | 6 % | 199 | — (5 L1 events) | 993 / 1,310 | 1,917.1 s (3.67) | 4.0 |
| 관제탑 CoreML run 2 | not run: the disk stayed below the 7.6 GB a compile needs (3.8-5.1 GB free from 17:01 to 20:25) | | | | | | | | |

- 관제탑 (one run): 0.747 → **0.667** (28 → 23 matched, 36 → 30 said). Like #384's run, almost the whole clip went to L2
  (L1 kept 6 %, 199 intervals) and the counts came 16-22 minutes late (L2 p50 993 s, max 1,310 s, vs 1,311 / 1,733 s);
  the wall was 1,917 s against 2,290 s. One run against one run of a setting whose spread between runs is large: this
  is not evidence that CoreML lowers realtime F1, nor that it raises it. Post, which has no boundaries, is equal.
- 맨까송: 감스트 F1 0.26 / 0.27 → **0.38 / 0.55** (3 → 5 and 8 of 16 matched; one punch is about 0.06 of F1, and the
  spread between two runs of one setting is large, as in #384). Post stays 0.600, so realtime is still below post.
- **The live lane kept less of the clip** (51-55 % → 24-29 %, 20-22 → 30-32 L2 intervals): in realtime the live lane's
  pose is the pace, and the identity models now share its GPU (in realtime the live lane does not wait for identity,
  so on the CPU identity did not slow it). The L2 forks wait for their own scores (#384), and those now come 3-4x
  sooner, which is the likely reason F1 rose although there were more boundaries (not separated by a run here).

## 6. Chosen automatically for the host

- `gamst.crew.setup.onnx_device(hardware)`: Apple silicon → `coreml` / `CPUAndGPU`; an NVIDIA GPU (`nvidia-smi`
  reports memory) → `cuda`; anything else → `cpu`. On this Mac: `{'device': 'coreml', 'compute_units': 'CPUAndGPU',
  'host': 'Apple silicon'}`.
- `gamst.recipes.perception_parts.identity_device` decides per run, for `vision.face_identity` (SCRFD + LVFace) and
  `vision.body_identity` (PersonViT), in this order: the item's `device` / `compute_units` (`--set
  person_binding.device=cpu`, `--set person_binding.compute_units=ALL`; units alone mean CoreML) → `"set"`; a `device`
  in the profile's role config → `"profile"`; else the host → `"auto: Apple silicon"`. The profile written by setup
  does not hold it (`gamst setup` plans show it as `runs_on`), so a profile copied to another host still chooses for
  that host.
- A host choice whose worker does not start (e.g. `cuda` without `onnxruntime-gpu` in the model's environment: #385's
  `cuda_session` refuses a silent CPU fallback) is opened again on the CPU and says so
  (`chosen: "auto: NVIDIA GPU; cuda did not start (...): cpu"`); a device the owner or the profile named is never
  replaced.
- Shown: `get_pipeline` → `notes.devices`, the report → `devices`, the HUD → one line "모델 장치: 자세 coreml/CPUAndGPU ·
  얼굴 coreml/CPUAndGPU (자동) · 몸 coreml/CPUAndGPU (자동)". From the 14:08 맨까송 run's report:
  `{'vision.pose': {'device': 'coreml', 'compute_units': 'CPUAndGPU', 'chosen': 'profile'}, 'vision.face_identity':
  {'device': 'coreml', 'compute_units': 'CPUAndGPU', 'chosen': 'auto: Apple silicon'}, 'vision.body_identity': {...
  same}}`.
- Tests: `tests/test_identity_device.py` (Mac → coreml, CUDA → cuda, Linux/Windows/Intel Mac → cpu; override, profile,
  fallback and its note; the plan's `runs_on`; the rewrite; the CoreML session's cache folder and options; the HUD line).

## 7. Disk

- The compiled identity models take **2.0 GB** in `try-it/cache/coreml` (LVFace-B 1.3 GB, PersonViT-B 0.65 GB, SCRFD
  32 MB; with the fusion on it was 1.9 + 1.6 GB). LVFace's is large because its 151 MB head (`feature.0`, a 73,728 x
  512 MatMul) and the other weights are written partly into the compiled model's text (`model.mil`), not its weight
  file; how to make ONNX Runtime write them to the weight file is not solved here.
- This Mac had 9.5 GB free at the start and 4.7-8.2 GB during the day (swap at 6.1 of 7.2 GB, other agents' runs).
  With the floor at 5 GB that left no room for the 2 GB cache most of the time: runs here waited for 7.6 GB free
  before compiling, a watchdog stopped my run and removed my caches below 5.1 GB, and the caches were removed between
  runs when the disk was low (they are rebuilt in about 60-70 s).
- **The floor was crossed once.** During the 관제탑 realtime run (16:29-17:01) free disk fell from 5.56 to 3.79 GB
  while my 2.0 GB cache was on disk (swap grew to 9.2 GB). My watchdog was not running: it checked for a stop file
  left by the chain before, and exited at once. The caches were removed when this was seen (20:25, free back to 5.1
  GB). The second 관제탑 realtime run was not started.
- The first CoreML run on 맨까송 (14:08) lost its pose worker at start while LVFace compiled in the face worker beside
  it (the RTMW worker loads alone in 8 s; no error text, the worker process ended without its exit records): runs now
  compile the identity caches in a separate step first. Not reproduced or explained further.

## Commands and files

- Code: `gamst/providers/onnx_rewrite.py` (the rewrite), `gamst/providers/person_match.py` (`onnx_session`: CoreML
  path, cache, fusion off, `COREML_DEFAULT_UNITS`), `gamst/providers/face_detect.py` (units default), 
  `gamst/crew/setup.py` (`onnx_device`, the plan's `runs_on`), `gamst/recipes/perception_parts.py` (`identity_device`,
  `_identity_embedder`, the pose device record), `gamst/recipes/__init__.py` (`notes.devices`, report `devices`),
  `gamst/views.py` (the HUD line), `tests/test_identity_device.py`.
- Measurement scripts (not in the repository, `scratchpad/coreml/`): `bench.py`, `bench4.py` (per call, cache, load),
  `eq.py` (crops of both clips: CPU reference once, then each unit), `rep.py` (binding replay with each unit's
  evidence), `precompile.py` (builds the caches before a run), `runs2.sh` (every run through `guard.sh`, waiting for
  7.6 GB free before a compile and stopping below 5.1 GB), `rt_run.sh` (#384's realtime run with this branch's code),
  `score_all.sh` (#384's `score.py`: what the Store kept), `tables.py`, `rtrow.py`.
- Runs: post `try-it/testbed/rtgap/prof/cid_{cml,cpu}_{gwan,man}_full/` (stage timing, `prof_sum.py` →
  `summary.json`), realtime `try-it/testbed/rtgap/coreml/cml_{man,gwan}_rt{1,2}.*`.
- To run on the CPU anyway: `--set person_binding.device=cpu`; other units: `--set person_binding.compute_units=ALL`.
