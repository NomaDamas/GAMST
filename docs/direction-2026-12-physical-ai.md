# GAMST direction: physical-AI context without a VLM (2026-12-02)

Status: owner statements of 2026-11-29 – 12-02, written down with the analysis
that led to them. Decisions are in [decision-log-2026-11-26.md](decision-log-2026-11-26.md)
(80-83). The NVIDIA comparison is in [landscape-nvidia-2026-12.md](landscape-nvidia-2026-12.md),
the Linux design in [nvidia-backends.md](nvidia-backends.md). Nothing in this
document is measured unless a number and its source are given.

## 1. One sentence (owner, 2026-12-02)

> 가벼운 모델과 물리·수학으로 맥락을 만들고, LLM은 그 결과를 MCP로 읽는다.
> VLM은 쓰지 않는다. 정확도 우선(SOTA).

Light models plus physics and mathematics build the context; the LLM reads
that result through MCP. No VLM. Accuracy first (the most accurate usable model).

## 2. Problem definition

| | |
|---|---|
| **Who** | Someone who wants an LLM agent (Claude Code, a travel app, a companion) to keep watching a camera, microphone or sensor and answer or act on what physically happened. |
| **Problem** | Asking a VLM to look at frames is expensive, slow and samples time: an event between two calls is lost, and a stale frame is answered as if current (context loss). Running a VLM continuously costs more the longer it watches. |
| **What GAMST does** | Watches continuously with light, accurate perception models, computes physical quantities (position, speed, rotation, contact, counts, timing) with physics and mathematics, keeps them as timestamped state with evidence, and lets the LLM read them through MCP when it asks. |
| **What GAMST does not do** | It does not ask a VLM what the scene means. It is not a controller (no steering, no motor commands). It is not a video search / video RAG product. |
| **Why it can be cheaper** | No model call per frame or per window; the LLM is called only when the application or the user asks. Not yet measured against a VLM baseline. |

"Continuous observation" (계속 보는 것) is the product. Which model
combination observes best is itself observed continuously: a combination is
replaced only when measurement on the owner's clips says the other one is more
accurate (see section 5).

## 3. Niche: physical AI, multimodal

Realtime observation of physical quantities across modalities is physical AI.
Video analysis alone is not the niche: video search, video RAG and video
summarization are already served by optimized products (NVIDIA VSS, section
4 of the landscape document). GAMST's field stays multimodal: vision, sound and
physical sensors on one capture clock.

| Fits | Does not fit |
|---|---|
| Counting and timing a person's movements and words (existing work) | Captioning a single camera |
| Rotation, trajectory, impact and contact of objects (Coin Halo) | Searching or summarizing stored video archives |
| An agent that answers "where is the cup now, since when" from tracks | One-off transcription |
| A travel app describing what is around the user from tracked objects | Anything that needs a VLM to decide meaning |

**Autonomous driving** (asked 2026-12-02: can GAMST do it alone?). No. Driving
needs a control and planning stack, a certified sensor suite and safety
validation; GAMST is a context layer for an LLM, not a controller. At most it
could supply timestamped physical context to such a stack (Alpamayo2 Edge,
#333, stays a planned perception provider).

## 4. Where GAMST does not compete

- **Pipeline / recipe framework as such.** Composing plugins into a pipeline is
  a common pattern (GStreamer, DeepStream, Holoscan, MediaPipe graphs,
  Roboflow Workflows). Owner, 2026-12-02: as a recipe framework GAMST cannot
  beat VSS, whose storage and message buses are already optimized. Recipes stay
  as the way users describe what to watch, not as the product's reason to exist.
- **Throughput on NVIDIA hardware.** DeepStream does that better; GAMST uses it
  (nvidia-backends.md).
- **VSS as a comparison arm.** Owner, 2026-11-30: no reason to compare. Not used.

## 5. Common abstraction and automatic model choice

- **Local models composed automatically.** `compose_recipe` and the recipe
  choices (`gamst/recipes/choices.py`, decision 75) already pick models per host
  and timing. The same recipe runs on Mac (GAMST's own providers) and on Linux
  NVIDIA (DeepStream / Holoscan components, nvidia-backends.md).
- **Keep watching which combination is best.** Model combinations are
  re-measured on the owner's labelled clips; a combination is promoted only
  when it is more accurate (the idea of DeepStream's `nvinfereval` A/B
  promotion gate, implemented in GAMST for every platform; #397).
- **Physics and mathematics first.** Quantities that physics or geometry can
  compute (ellipse ratio for rotation, body-scale normalization for movement
  length) are computed, not asked of a model. Simulation (MuJoCo) can provide
  exact physical ground truth for these computations (#400).

## 6. GAMST inside Claude Code

Putting GAMST in Claude Code lets the agent watch in real time: Claude Code
reads GAMST's MCP context (`get_context`, Watches, `compose_recipe`) while the
user works, and GAMST's capabilities are packaged as skills (vision and
multimodal skills: "watch this camera and count X", "tell me when Y stops").
The rule refinements (decision 78) are already skill-shaped; this extends the
packaging to the agent side. Interactive question answering uses tracked
objects: the LLM receives positions, tracks and their capture times instead of
frames, and generalizes semantically from those (#398, #399).

## 7. Open questions for the owner

1. **#133 / #355 and the small-VLM plan.** Decision 2026-11-27 called the small
   VLM plan (#133) needed; the 2026-12-02 sentence says no VLM. Until the owner
   decides, #133 and #355 stay open and the semantic module stays off by default.
2. **Open source and platforms.** Asked 2026-11-30, not decided. Analysis: all
   three NVIDIA stacks are Apache-2.0 at the source level too, so open source
   alone is not a difference; the difference is running without NVIDIA (Mac,
   Windows, phones). Recommended: claim only measured platforms (today: this
   Mac), next Linux + NVIDIA, others after measurement.
3. **First user.** Which of the "Fits" rows is sold first.
4. **Defense (recorded only, owner 2026-12-02).** The owner named defense,
   including defensive weapons, as a target market for a US Department of
   Defense contract ("방어 무기로 국방에 대해서도 넣어야 해", "기록만 해놓으라고").
   Recorded as the owner's statement only; no design or issue exists for it in
   these documents. Weapon functions (guidance, targeting, interception) were
   not designed in this work. Non-weapon defense uses that fit this direction:
   equipment maintenance from vibration / sound / temperature, training
   feedback (movement counts and timing), search and rescue tracks, facility
   and worker safety events, logistics counts.

## 8. Issues opened for this direction

| # | Issue |
|---|---|
| #394 | Direction and the owner's open questions (this document) |
| #395 | Epic: NVIDIA backends under GAMST ([nvidia-backends.md](nvidia-backends.md)) |
| #396 | Recipes: per-module temporal contracts validated before a run starts |
| #397 | Keep measuring model combinations; promote only on a measured accuracy gain |
| #398 | GAMST inside Claude Code: realtime observation over MCP and skills |
| #399 | Interactive Q&A over tracked objects through MCP |
| #400 | MuJoCo simulated scenes as exact physical ground truth |
