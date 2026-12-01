# Sports recipes: what they are worth, and where to go (2026-12-07)

The owner's question: does this work have a practical meaning, is it a real problem, and why did no direction or
solution become visible? This is the implementer's review, written at the close of PR #377. The code is merged as it
is; this page decides what happens next.

## Facts (what exists, what was measured)

GAMST: a perception SDK whose thesis is "keep high-frequency perception (tracking, counting, timing) out of the LLM;
light models + physics/math commit timestamped events to a Store; the LLM reads bounded evidence over MCP (count_events,
watches). No VLM polling of frames."

Built in PR #377 (about three weeks of agent work on a GCP promotional credit):
- 6 recipes: racket-rally (ball, hit/bounce, rallies), team-field (player tracking, estimated possession/pass), body-reps
  (repetitions after a 2-rep demonstration, form comparison), swing (swings after a 2-swing demonstration), body-rotation
  (turns in the air from shoulder-line sign changes), billiards.
- Generic parts (ball-track, contacts, rally, possession, occupancy, team-split, form, body-spin, object-motion), three
  vendor "stacks" (ultralytics / roboflow / "sota") x two timings (realtime / post) = 36 configurations.
- Measured on public datasets (GCP T4, post):
  - racket (OpenTTGames, 30 s table tennis): sota ball F1 0.84, bounce F1 0.67; others 0.18-0.22; no stack realtime on CPU.
  - reps (RepCount-A, 15 videos): demonstrated MAE 0.61 / OBO 0.27; zero-shot periodic 0.35 / 0.53 (dataset authors'
    TransRAC 0.44 / 0.29). Jumping jacks perfect (50/50); lying exercises (sit-ups, bench) fail (0).
  - team (SportsMOT 15 clips + SoccerNet 10): MOTA 0.62-0.86, IDF1 0.47-0.74 (RF-DETR + ByteTrack best).
    Possession/pass never scored (no labels obtained; SN-BAS access came at the end, budget gone).
  - swing (GolfDB, 40 swings, silent 160 px clips): sota precision 0.96, recall 0.63; ultralytics 0.64 / 0.18.
  - rotation (FS-Jump3D, 60 jumps vs mocap): camera 7: 87 % within half a turn; camera 1: 2 %. 30-87 false jumps
    (perspective drift read as flight; fixed afterwards with physics bounds, not re-measured).
  - billiards: nothing measured (no labelled data).
- 63 evidence videos + 5 promo videos, local only (non-commercial datasets).
- No measurement of the thesis itself: never compared "LLM + GAMST evidence" against "VLM on frames" on sports questions.
- No real user, no owner footage, no acceptance criterion stated by anyone who would use it.

## Critique

1. **No user question.** The plan started from a structure (recipe x stack x timing) and a list of sports, not from a
   person who needs an answer. Success was "measured on an available dataset", so the datasets chose the problems.
2. **Breadth over depth.** 36 configurations, none brought to a usable level. Every measurement ends in a caveat
   (one camera, silent clips, lying exercises, 160 px, possession unscored).
3. **The vendor stack axis is engineering, not value.** "ultralytics vs roboflow vs sota" answers "which models", a
   question no user asks. It tripled the work and the GPU bill.
4. **The thesis was never tested.** GAMST's claim is that an LLM answers better from bounded evidence than from frames.
   No sports experiment checks that. Without it the sports work is a set of CV pipelines that already exist as products
   (Hudl/Second Spectrum/Hawk-Eye for teams, fitness apps for reps, launch monitors and swing apps for golf, figure
   skating judging tools), mostly better.
5. **Accuracy-first pushed toward heavy models that need a GPU**, while the realistic setting (a phone at a gym, a coach
   with a tablet) is on-device and realtime. Realtime only worked for one person on a Mac.
6. **Failure modes are systematic, not tuning.** Demonstration-distance thresholds, 2D shoulder-line turns, and ground
   lines from ankles are brittle by construction (view, scale, posture). More tuning will not make them general.

## Why no solution was visible

- The goal was a capability catalogue ("analyse sports"), so there was no stopping rule and no single number to move.
- Data access and budget decided the order of work (what could be downloaded), not value.
- The agent optimised for the owner's process rules (measure everything, accuracy first, three stacks) and completed
  them faithfully, which looks like progress while the "who uses this and why" question stayed unasked.
- The LLM side of the thesis (MCP questions) was taken as given and never exercised with sports.

## Direction (recommended order)

A. **Test the thesis first (cheap, decisive):** a small benchmark of questions about sports videos whose answers are
   counts and times ("how many reps after the warm-up", "when did the 3rd swing end", "longest rally") — GAMST evidence
   + LLM vs a frontier VLM on the frames vs a VLM given GAMST evidence. VLMs are known to be weak at counting and
   timing; if GAMST wins clearly, that is the value proposition; if not, stop sports.
B. **One wedge, not six sports:** "count and log any movement you demonstrate twice, readable by your AI coach" —
   body-reps + swing on the exemplar matcher, on a phone, with an acceptance test on the owner's own footage
   (e.g. >= 95 % of reps counted on 3 exercises the owner picks). Fix recall (demonstration variance), lying postures.
C. **Freeze the rest as examples:** team-field, body-rotation, billiards and racket stay as documented recipes and
   generic parts; no further GPU money until A says sports evidence helps an LLM.

## Decision for now

- Sports work stops at the merged implementation: no more GPU runs, datasets or tuning for sports.
- The next sports step, if any, is experiment A, and it is decided by its kill criterion: if GAMST evidence + an LLM is
  not clearly better than a VLM on the frames for count and time questions, sports stays a set of examples.
- Measurements, lessons and the handoff stay as the record: docs/measurements/sports-2026-11-28.md,
  docs/lessons-sports-2026-11-27.md, docs/handoff-sports-recipes.md.
