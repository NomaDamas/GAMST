# NVIDIA DeepStream, VSS and Holoscan compared with GAMST (2026-11-29 – 12-02)

Read 2026-11-29 – 11-30 from the primary sources listed at the end. Nothing was
run. Version numbers are the ones the pages showed on those days.

## 1. Why this document exists

The owner saw NVIDIA/DeepStream (plugins composed into pipelines) and asked
whether GAMST is the same thing. Short answer: the shared part is the plugin
pipeline pattern, which neither project owns. DeepStream does only the
"seeing" layer. The real overlaps are VSS (event → model call → MCP agent) and
Holoscan 5 (per-operator temporal contracts for multi-rate sensors).

## 2. What each one is

| | What it is | Licence (primary source) | Runs on |
|---|---|---|---|
| **DeepStream 9.2** (2026-10-19) | A runtime, not a model. GStreamer plugins for NVIDIA GPUs: hardware decode, batching many streams into one TensorRT inference, tracking (NvDCF, DeepSORT), line-crossing / ROI analytics, Kafka / MQTT output. Python via `pyservicemaker`; YAML pipelines via `ds-launch`. | Source Apache-2.0 (docs CC-BY-4.0); the runtime binaries in the release assets are under the NVIDIA SDK licence (free, not open source). | Linux + NVIDIA only (x86 dGPU, Jetson, IGX Thor, DGX Spark in a container). No macOS. |
| **VSS** (docs 3.3.0) | NVIDIA's blueprint for video agents: real-time CV (DeepStream: RT-DETR, Grounding DINO, Sparse4D), real-time embedding (Cosmos-Embed1), real-time VLM (Cosmos Reason, Qwen3-VL; continuous 60 s chunks or on demand), behaviour analytics, alert verification (CV event → 10 s clip → VLM verdict + reasoning), video storage (VIOS), a top agent and an MCP server (`get_incidents`, `get_average_speeds`, `analyze`). | Repository Apache-2.0. "NVIDIA AI Enterprise developer licence required to local host NVIDIA NIM." A VLM behind any OpenAI-compatible endpoint needs no such licence. Release images from NGC (free account + API key). | Linux + NVIDIA (Ubuntu 24.04, DGX, Jetson Thor / Orin). Docker < 29.5. |
| **Holoscan SDK 5.0** | A periodic sensor-processing runtime for physical AI. "Each operator declares a temporal contract: what triggers it, which input samples participate in an activation, and what happens when data is missing or stale." The pipeline is validated before the first operator runs (compose → compile → run). Example: 60 Hz camera + faster IMU. | Apache-2.0. | Linux + NVIDIA (Ampere or newer, CUDA 13). No macOS. |
| Roboflow Workflows | Chained vision blocks, including VLM blocks (Qwen3-VL, SmolVLM2); recommends detector first, VLM only for ambiguous cases. | Not checked. | Cloud or own hardware. |
| Savant | A framework on top of DeepStream. | Not checked. | NVIDIA. |

## 3. Layer by layer

| Layer | DeepStream | VSS | Holoscan | GAMST |
|---|---|---|---|---|
| Decode, detect, track many cameras | strongest | via DeepStream | possible | own providers, one Mac |
| Multi-rate sensor timing contract | — | — | yes (per operator, validated before start) | yes (capture clock, freshness, cutoff) |
| Audio | removed in 9.2 (speech / TTS plugins deprecated) | only through omni VLMs | not stated | VAD, ASR, diarization, direction |
| Physical quantities by physics / math | analytics rules | behaviour analytics (speed, direction) | operators | core (rotation, movement units, timing) |
| Model call on an event | — | yes (rule-triggered alert verification) | — | not used: no VLM (decision 82) |
| MCP for agents | — | yes | — | yes |
| Without NVIDIA hardware | no | no | no | yes (this Mac) |

## 4. Conclusions recorded

1. Composing plugins into pipelines is common; it is no reason for GAMST to
   exist, and as a recipe framework GAMST cannot beat VSS (owner, 2026-12-02).
2. DeepStream is a component for the "seeing" layer on NVIDIA hardware, not a
   competitor. Holoscan's temporal contract and pre-run validation are worth
   adopting as design. VSS overlaps the most; its lower components can run
   under GAMST, its agent / alert brain does not (nvidia-backends.md).
3. Open source is not a difference by itself: all three are Apache-2.0 at the
   source level. Running without NVIDIA is.
4. VSS is not used as a comparison arm (owner, 2026-11-30).

## Sources

- https://github.com/NVIDIA/DeepStream (README, `src/gst-plugins/README.md`, CHANGELOG)
- https://github.com/NVIDIA-AI-Blueprints/video-search-and-summarization (README; `docs/vss-agent/configure-vlm.mdx`)
- https://docs.nvidia.com/vss/ (3.3.0: introduction, real-time VLM, alerts, MCP pages)
- https://docs.nvidia.com/holoscan/sdk-user-guide/introduction/overview and `setup/sdk-installation`
- https://github.com/nvidia-holoscan/holoscan-sdk (licence)
- https://docs.roboflow.com/workflows/readme.md, https://github.com/insight-platform/savant
