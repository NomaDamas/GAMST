# Burned-in subtitles as timestamped text (`hardsub` recipe)

## 한국어 요약

**무엇을 하나.** 영상에 박혀 나오는 자막(hard subtitle)을 시간이 찍힌 줄(line)로 뽑습니다. 각 줄은 시작·끝 시각, 글자,
신뢰도(confidence), 자막 띠(band), 근거 프레임 시각을 가집니다. 로컬 CPU에서 돌고 API 비용은 0원입니다.

```
영상 -> 자막 띠 찾기 -> 바뀜 감지(gate) -> 바뀐 때만 OCR(PP-OCRv5 한국어) -> 줄 합치기 -> 사건(event) + SRT / WebVTT / JSONL
```

**어떻게 돌리나.**

```bash
gamst recipe setup hardsub                                   # rapidocr + onnxruntime 별도 환경, 가중치 sha256 고정
gamst recipe run hardsub --video 영상.mp4 --out 영상 --headless   # 영상.srt, 영상.vtt, 영상.jsonl
gamst recipe run hardsub --video 영상.mp4 --out 영상 --set hardsub.region=bottom   # 띠를 직접 지정
```

MCP에서는 `compose_recipe`에 `"what": {"subtitles": true}`를 주면 됩니다. 줄은 기록(record)이라 `count_events`
(`vision.hardsub`, `subtitle.line`)와 `get_timeline`으로 다시 물을 수 있습니다.

**측정 (Claude가 만든 기준, 사장님 승인 아님, in-sample).**

| 클립 | 기준 줄 | 찾음 (recall) | 맞은 비율 (precision) | 글자 그대로 (exact) | CER (찾은 줄) | 시작 오차 평균 | RTF (이 Mac) |
|---|---|---|---|---|---|---|---|
| 맨까송 가사 | 24 | 1.00 | 0.92 | 0.75 | 0.070 | 0.06 s | 1.08–1.71 (띠 찾기 + 실행) |
| 맨까송 전체 (제목·효과 자막 포함) | 33 | 0.82 | 0.93 | 0.68 | 0.061 | 0.06 s | 위와 같음 |
| 관제탑 마지막 18 s | 6 | 0.67 | 1.00 | 0.67 | 0.000 | 0.03 s | 0.81 |
| 피파 억까 (자막 없음) | 0 | - | 거짓 줄 0개 | - | - | - | 1.41 (띠 찾기만) |

- OCR 호출 (맨까송, 10 fps 672 프레임): gate를 켜면 검출(detection) 309번·인식(recognition) 874번, 모든 프레임에 OCR을
  하면 672번·1,783번. 검출 54%, 인식 51% 절약, 실행 시간 34–54 s 대 72 s. 가사 정확도는 같음(recall 1.00, exact 0.75).
- 레시피로 실행(`gamst recipe run hardsub`, Pipeline 통과)한 결과: 맨까송 가사 24줄 모두 찾고 잘못 찾은 줄 0개
  (recall 1.00, precision 1.00, exact 0.75), 실행 전체 141 s (모델 로딩·띠 찾기 포함, RTF 2.1).
- MCP `compose_recipe`(`what.subtitles`)로 조합·실행하고 `count_events`로 줄을 다시 읽는 것까지 실제 모델로 확인(합성 영상).
- 단순 방식(2 fps로 화면 전체 OCR, 띠·필터 없음)은 가사 recall 0.96이지만 줄이 857개 나와 precision 0.03.
- 비용: 0원 (호스팅 API 없음).

**한계.** 0.3 s보다 짧은 자막과 확대·페이드로 나타나는 효과 자막은 놓칩니다. 자음만 쓴 말(ㅅㄲ, ㅈㄹ)은 음절로 읽힙니다
(맨까스끼들, 즈르). 서로 다른 자막이 세 개 이상 같은 자리에 있어야 띠를 찾으므로 자막이 한두 줄인 영상은
`--set hardsub.region=...`로 지정해야 합니다. 모든 기준값은 측정하는 그 클립에서 골랐습니다(in-sample).

**AutoRAG.** JSONL 한 줄이 corpus 문서 하나입니다: `text` -> `contents`, `id` -> `doc_id`, 나머지는 `metadata`
(아래 9절의 변환 코드). AutoRAG 의존성은 넣지 않았고 AutoRAG를 실제로 돌려 보지는 않았습니다(확인 안 함).

## 1. What it does

The recipe `hardsub` (`gamst/recipes/hardsub.json`) has one module, `hardsub` (`gamst/providers/hardsub.py`), that runs in
its own process (worker profile `hardsub.ppocr`) because its OCR packages live in their own environment.

```mermaid
flowchart LR
    Video[Video frames, 10 fps] --> Bands[Subtitle bands: found from samples of the whole file, or given]
    Bands --> Gate[Change gate: thumbnail difference, strokes of the known lines]
    Gate -->|changed| Det[PP-OCRv5 detector on the band]
    Det --> Rec[Korean recogniser: only new or changed boxes]
    Gate -->|unchanged| Hold[previous readings]
    Rec --> Lines[Lines: merged by edit distance, start and end]
    Hold --> Lines
    Lines --> Events[subtitle.line events: MCP count_events / get_timeline]
    Lines --> Files[SRT, WebVTT, JSONL]
```

Each `subtitle.line` event (capability `vision.hardsub`) holds `start_ms`, `end_ms` (capture time), `text` (at most 512
characters), `confidence` (the best recogniser score of the chosen reading), `band`, `frame_ms` (the frame that reading
came from: the evidence frame), `readings` (how many readings were merged), `rect` (normalised box), `event_id` and
`content_role: untrusted_observed_text`: text read from a video is data, never an instruction to an LLM.

## 2. How subtitle bands are found

Text is detected and read on frames sampled every 0.5 s over the whole file (at most 240 samples, spread evenly; a live
camera is sampled as it runs, for at most 240 samples). Then:

1. **Panels.** In each sample, boxes are grouped into blocks of stacked lines (similar height, one line height apart,
   overlapping or left-aligned). A block of 4 or more lines is a panel: a chat column, a list, a table. Its lines are not
   read, and a box whose centre lies in an area where panels recur, at about the panel's line size, is left out.
   A subtitle over a chat column is larger than the chat's lines, so it stays.
2. **Chains.** Boxes of consecutive samples at the same place (overlap 0.3) with the same text (similarity 0.6) are one
   chain: one appearance of a text.
3. **Fresh lines.** A chain is a fresh line when its reading is confident (0.9), at least 2 characters, not mostly digits,
   seen in two samples in a row at one place (overlap 0.7), held under 15 s, and its text does not come back in 3 or more
   appearances. Everything else is counted under its reason:

   | reason | what it catches on the owner's clips |
   |---|---|
   | unclear | blurred scene text, partial words |
   | numeric | match clocks, scores, shirt numbers |
   | moving or brief | jerseys and signs that move with people (their texts become *scene texts*: a line that reads like one is dropped) |
   | held | channel logos, watermarks |
   | recurring | team names, a logo read two ways (GAMST / AMST) |
   | panel | chat columns, formation boards |
   | minor | a band with under 30% of the strongest band's fresh lines (a scoreboard's team names) |
   | narrow | a band under 15% of the frame wide (a corner label) |

4. **Bands.** Frame rows that at least 3 fresh lines cover form a band, as wide as those lines, padded by 3% of the frame.
   Each band keeps the median height of its fresh lines. Bands that overlap are one.

The summary of a run (`report.hardsub`, and the last `vision.hardsub` record) lists the bands with examples and every
rejected kind with its count and examples, so it can be checked why something was or was not read. `--set
hardsub.region=bottom` (or `top`, `full`, `x0,y0,x1,y1`, several separated by `;`) skips this.

## 3. The change gate

At 10 frames per second (`hardsub.fps`), for each band:

1. a 192-pixel-wide grey thumbnail (panel areas blanked) is compared with the last one looked at; a mean difference under
   4 grey levels, with every known line still showing its strokes, keeps the previous readings (`gate_skips`);
2. otherwise, while every known line still shows the same strokes (Canny edge map of its box, agreement 0.9), the
   detector looks again only every 0.5 s (`held`): a new line beside a held one is found up to 0.5 s late;
3. otherwise the detector runs on the band and every box is recognised (`recognitions`): each reading is a vote for its
   line. With `--set hardsub.reuse=true` a box that overlaps a box of the previous state by 0.85 with the same strokes keeps
   its text instead (`reused`): fewer reads, but a misread first reading then stands (section 7). Boxes on one text row are
   joined (the detector splits words with wide spaces), and a box without strokes (faded out) ends its line.

## 4. The recogniser

PP-OCRv5 through RapidOCR 3.10.0 and ONNX Runtime 1.23.2 on the CPU (2 threads), the same integration as
[ocr-context.md](ocr-context.md), with these ONNX exports (registry role `vision.hardsub`, `gamst/crew/registry.py`):

| file | size | SHA256 | role |
|---|---|---|---|
| `ch_PP-OCRv5_det_mobile.onnx` | 4,819,576 | `4d97c44a…ae78ae` | detector (candidate `ppocr.v5_korean_mobile`, default) |
| `ch_PP-OCRv5_det_server.onnx` | 88,118,768 | `0f8846b1…7e4cad` | detector (candidate `ppocr.v5_korean_server`) |
| `korean_PP-OCRv5_rec_mobile.onnx` | 13,488,748 | `cd6e2ea5…25773c9b` | Korean + English recogniser, dictionary embedded |

The URLs and SHA256 are those of RapidOCR 3.10.0's `default_models.yaml` (modelscope `RapidAI/RapidOCR`, tag v3.10.0);
the files were downloaded and their SHA256 checked on 2026-12-01. Weights and code are Apache-2.0 (PaddleOCR, RapidOCR).
**There is no Korean server recogniser**: PP-OCRv5's server recogniser covers Chinese, English and Japanese, and PP-OCRv6's
multilingual recognisers do not list Korean (RapidOCR 3.10.0 `model_routes`). The server *detector* was measured with the
Korean mobile recogniser (section 7).

## 5. Lines

Readings of a band are matched to its open lines: the same row (half the height shared, overlapping horizontally) and
the same text (normalised edit similarity 0.7 on the text without spaces; 0.5 when the box is the same; or one text a
prefix of the other, for text revealed letter by letter). A line not seen for 600 ms has ended, at the first frame it was
missing (shorter detector flicker is bridged; the end time is still the first missing frame). Its text is the reading with the largest summed confidence (a vote weighted by the recogniser's score); its
`confidence` is that reading's best score and `frame_ms` the frame of it. A line is left out when it lasted under 0.3 s
(`short`), its confidence is under 0.7 (`unclear`), its box left where it appeared in over half its frames (`moving`), it is
mostly digits (`numeric`), it reads like a scene text of discovery (`scene_text`), or it is under 0.6 of the band's
subtitle height (`small`). `report.hardsub.dropped` counts each.

## 6. Output

- Records: `vision.hardsub` with `events` (the lines that ended at that frame), `bands` (once, when known) and, at the end,
  `summary` (bands, rejected kinds, gate and discovery counts, dropped lines).
- `--out PATH` writes `PATH.srt`, `PATH.vtt` and `PATH.jsonl`, times from the start of the video (the run's
  `pipeline.input_start`: position = `position_ms + t - start_ms`). A JSONL row:

```json
{"id": "hardsub-3f2a9c0d1e7b4a55", "start": 20.12, "end": 23.724, "text": "억까를해봐도", "source_video": "clip.mp4",
 "frame_ts": 20.32, "confidence": 0.9984, "band": "band0"}
```

`id` is a hash of the file name, the start and the text, so a re-run gives the same id for the same line.

## 7. Measured

**Reference.** There is no ground truth, so Claude made one by looking at timestamped contact sheets (every 0.25 s) and
reading each caption: [ground-truth/hardsub-2026-12-01/reference.json](ground-truth/hardsub-2026-12-01/reference.json),
marked "Claude-made reference, not owner-approved", text and times only (no frames: broadcast footage). Changes of the
맨까송 lyrics and title card were placed on the frame with the largest grey change in the caption area inside that 0.25 s;
fades and zooms keep the sheet time (about ±0.15 s). What counts as a caption: lyrics, the title card and effect captions;
not the broadcast's own overlays (chat, scoreboards, logos) or text in the scene (jerseys, posters). Of the seven TestBed
clips, only 맨까송 (33 lines) and the end of 관제탑 (6 lines) have edited captions; 피파 억까 is the negative clip (none);
해병대, 뽀또, 인디깅 and 홍명보 have chat columns and logos only and were used to check band discovery with the final code:
no band on any of the four (discovery 10-51 s each). On the whole 522 s of 관제탑, discovery found the caption band
(x 0.09-0.30, y 0.76-0.84, examples 향수를뿌릴때도, 인싸되는법) and one false band at the top (y 0.15-0.26: a sponsor
overlay, 브라보넷), in 118 s.

**Scorer.** `gamst/eval/hardsub.py`: one-to-one matching of lines whose times overlap and whose texts are at least 0.5
alike; recall, precision, exact match (text without spaces equal), CER of matched lines (`cer_matched`) and with missed
lines counted as deleted (`cer_all`), start and end errors. The two "Siuuu" effect captions count for recall and timing
only (their number of u's could not be read for sure).

**Default settings** (mobile detector, discovery every 0.5 s, detector input at least 720 px on the short side, every
detected box read, 2 threads; Apple M2 Pro, macOS; RTF = wall time / video length, discovery included). The same
settings were run twice on 맨까송 with the same lines and calls; wall time differed (RTF 1.08 and 1.71: discovery 38 s and 61
s, the run 34 s and 54 s) with the load of this Mac, so speed is given as that range.

| clip | ref | found | recall | precision | exact | CER found / all | start err mean / max | end err mean / max | RTF |
|---|---|---|---|---|---|---|---|---|---|
| 맨까송, all captions | 33 | 29 | 0.818 | 0.931 | 0.677 | 0.061 / 0.185 | 0.058 / 0.70 s | 0.077 / 1.40 s | 1.08–1.71 |
| 맨까송, lyrics only | 24 | | 1.000 | 0.923 | 0.750 | 0.070 / 0.070 | | | |
| 관제탑 504-522.4 s | 6 | 4 | 0.667 | 1.000 | 0.667 | 0.000 / 0.129 | 0.025 / 0.10 s | 0.05 / 0.10 s | 0.81 |
| 피파 억까 | 0 | 0 | | | | | | | 1.41 (no band: discovery only) |

What was missed or misread on 맨까송: the title "맨까송" and "가습기,김바쏘(w.감스트)" (their band, with the "Siuuu" effects,
had 6 fresh lines against 23: left out as minor), the two 0.2 s effects (짜스!!, 컴온!!) and the two animated "Siuuu";
jamo read as syllables (맨까ㅅㄲ들 -> 맨까스까들 / 맨까스끼들, ㅈㄹ -> ㄹ / 즈르), "아~" read as 아", 렜 -> 렸. Two lines
were split where the first readings of a caption were misread (땐까스까들 for 0.7 s, then 맨까스까들; 이겨도즈르저도 지르 after
2.2 s): each split counts once as matched and once as extra, and gives the largest start and end errors (0.70 s, 1.40 s).
On 관제탑 the two "찰칵" of the last 0.6 s were dropped as short (the clip ends).

**Through the recipe** (`gamst recipe run hardsub --video 맨까송 --out ... --headless`: the Pipeline feeds the worker frames
at 10 fps on the capture clock, and `--out` writes the files; the numbers above come from `run_file`, the same step on the
file without a Pipeline): 27 lines, lyrics 24 of 24 found with no extra line (recall 1.000, precision 1.000, exact 0.750,
CER 0.084), all captions recall 0.818, precision 1.000; start error mean 0.028 s, max 0.067 s; 308 detections and 842
recognitions on 671 frames. Wall time 141 s for the 67 s clip (RTF 2.1, with process start, model loading and discovery;
the run itself 69 s). The frames the Pipeline samples differ by a frame or two from `run_file`'s, which is why the two
split lines of the table above did not happen here.

**Over MCP** (a scripted client calling `MCPServer.call_tool` with the real models, on a 12 s synthetic video with four
rendered English lines, since composing writes the recipe into the clips folder and the TestBed is read-only):
`compose_recipe {"inputs": {"video": "synthetic.mp4"}, "what": {"subtitles": true}, "start": true, "wait": true}` composed
the one-module recipe, ran it and wrote the SRT, WebVTT and JSONL beside it; `count_events {capability_id: vision.hardsub,
event: subtitle.line}` returned 4 lines with their texts and times; the SRT read 00:00:01,000 --> 00:00:03,000 FIRST LINE,
and so on, equal to the rendered times.

**Other settings** (one run each; the first four rows ran with `reuse` on, an earlier default: a detected box whose strokes
were unchanged kept its text):

| setting | 맨까송 lyrics recall / precision / exact | 맨까송 RTF | 관제탑 recall | 피파 lines | note |
|---|---|---|---|---|---|
| default (reuse off) | 1.000 / 0.923 / 0.750 | 1.08–1.71 | 0.667 | 0 | |
| reuse on | 0.958 / 0.958 / 0.708 | 1.23 | 0.667 | 0 | a misread first reading was kept (땐까스까들 for a whole caption) |
| reuse on, discovery every 1 s | 0.958 / 0.920 / 0.708 | 0.85 | 0.667 | 0 | discovery half as long; one more extra line |
| reuse on, detector at native size | 0.958 / 0.697 / 0.750 | 0.66 | 0.667 | 0 | a scoreboard band was kept: precision falls |
| reuse on, 4 ONNX threads | 0.958 / 0.958 / 0.708 | 1.07 | 0.667 | 0 | no clear gain over 2 threads |
| server detector | not finished | > 8 | 0.667 (exact 0.50) | not run | 관제탑 RTF 8.26; 맨까송 stopped after 41 CPU minutes |

The server detector took 2.87 s for a full 640x360 frame scaled to 720 px (mobile: 0.155 s) and 1.16 s for a band (mobile:
0.059 s), about 19 times slower, and on 관제탑 it read the same lines with one more misread. It is registered
(`ppocr.v5_korean_server`) but not the default.

**OCR calls saved (맨까송, 672 frames at 10 fps; the same bands):**

| | detections | recognitions | run time (without discovery) | lyrics recall / precision / exact |
|---|---|---|---|---|
| gate on (default) | 309 (46%) | 874 (49%) | 34.3 s, 53.6 s (two runs) | 1.000 / 0.923 / 0.750 |
| OCR on every frame (gate off) | 672 | 1,783 | 71.5 s | 1.000 / 1.000 / 0.750 |

The gate skipped 133 frames (unchanged thumbnail and strokes) and held 230 (only the background moved; the detector looked
again every 0.5 s). With the gate off the two split lines did not happen (precision 1.000): more readings per caption
outvoted the misread first ones. Timing errors were the same (start mean 0.03 s).

**Naive OCR at 2 fps (맨까송):** every frame at 2 fps, full-frame detection and recognition of every box (135 detections, 1,829
recognitions, 51 s, RTF 0.76), consecutive equal readings merged into lines, no bands and no filters: 857 lines, of which
29 match the reference (all captions recall 0.879, precision 0.034; lyrics recall 0.958, exact 0.750, CER 0.060); start
error mean 0.33 s, max 2.37 s (half a 0.5 s step on average). It reads the lyrics about as well, but buries them in chat,
jerseys and logos, and its times are 10 times coarser.

**Cost:** 0 — no hosted call; everything runs on the CPU of this Mac.

## 8. Limits

- In-sample: every threshold was chosen on these clips (lesson 173). The reference is Claude's, not the owner's.
- One row of text is one line: a two-row caption is two lines, each with its own times.
- Missed: captions shorter than 0.3 s; text animated in (zoom, fade) until it settles; a band with fewer than 3 different
  fresh lines (a clip with one or two captions needs `hardsub.region`); a band much weaker than the strongest (title cards
  and effects outside the lyric band).
- Jamo-only words (ㅅㄲ, ㅈㄹ) and tildes are read as syllables or dropped by the recogniser.
- A new line beside a held one is found up to 0.5 s late (`recheck_ms`).
- A live camera: bands are found from its first 240 samples (2 minutes at 0.5 s); captions before a band is found are not
  read, and the bands are fixed after that.
- Frames above 1920 x 1080 are scaled down before the worker reads them.

## 9. AutoRAG

The JSONL is one document per line. AutoRAG's corpus is a parquet file with `doc_id`, `contents` and `metadata`
(AutoRAG documentation; AutoRAG is not a dependency of GAMST and was not run here):

```python
import datetime, json, pandas as pd
rows = [json.loads(line) for line in open('clip.jsonl', encoding='utf-8')]
pd.DataFrame({
    'doc_id': [row['id'] for row in rows],
    'contents': [row['text'] for row in rows],
    'metadata': [{'source_video': row['source_video'], 'start': row['start'], 'end': row['end'],
                  'frame_ts': row['frame_ts'], 'confidence': row['confidence'],
                  'last_modified_datetime': datetime.datetime.now()} for row in rows],
}).to_parquet('corpus.parquet', index=False)
```

A retrieved line gives back `source_video` and `start` / `end`, so an answer can cite the moment in the video. Lines are
short; to retrieve by topic rather than by phrase, join neighbouring lines into windows (for example 30 s) before
writing `contents`, keeping the first `start` and the last `end`.

## 10. Optional: an ASR cross-check (not built)

When speech and caption say the same thing (lyrics, dialogue subtitles), a local recogniser's words in the line's time
window could correct OCR typos: replace a reading by the ASR phrase when their character similarity is high (for example
0.7) but not equal, and mark the line `corrected_by: asr`. It is not implemented: GAMST's local Korean recognisers
(faster-whisper small, Qwen3-ASR) would add a model and a second source of errors, and on 맨까송 the misreads are jamo
spellings (ㅅㄲ) that a recogniser would not write either. It would be a `with: ["asr_check"]` module, off by default.

## Appendix: running the measurement

```bash
# the reference: docs/ground-truth/hardsub-2026-12-01/reference.json
gamst recipe run hardsub --video "감스트 맨까송 - 맨가대(가습기X김바쏘).mp4" --out mankka --headless
python -m gamst.eval.hardsub docs/ground-truth/hardsub-2026-12-01/reference.json \
    "감스트 맨까송 - 맨가대(가습기X김바쏘).mp4" mankka.jsonl --kinds lyric
```
