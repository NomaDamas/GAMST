# Lessons learned (sports recipes, from 2026-11-27)

Keep adding to this file. Each lesson says what happened, the evidence, and what we do now.

1. **An MIT toolkit can ship AGPL weights.** roboflow/sports is MIT, but its soccer models are YOLOv8 `.pt` files trained
   with ultralytics (downloaded by `setup.sh`). Evidence: research 2026-11-27 in `docs/handoff-sports-recipes.md`.
   Now: check code licence and weight licence separately; port only the MIT logic onto RF-DETR (Apache-2.0).
2. **A vendor "sub-5 ms" names no model, input size or hardware.** The Ultralytics sports page gives one generic number.
   Now: any latency we compare is measured on this Mac with the model, input size and device written next to it.
3. **Check the disk before planning downloads.** The data volume had 3.9 GiB free (100% used) on 2026-11-27.
   Now: state file size and free space before asking the owner to approve a download.

## Implementation (2026-11-28)

4. **A stack must install its realtime fallback too.** A realtime run may switch to `choose.fallback` after the start
   benchmark; plain setup installed only the item's own candidate. Evidence: `setup racket-rally --stack ultralytics
   --timing realtime --dry-run` now plans `yolo26m.pt` and `yolo26s.pt`. Now: setup passes over both timings and the
   fallbacks.
5. **Check what setup would install for every stack, not only that the recipe loads.** The trackers module ran BoT-SORT
   but its role candidate defaulted to `gamst.ocsort`, so setup would not have installed `trackers`. Evidence: the
   `roles()` printout per stack and timing. Now: `tests/test_sports.py` loads every stack × timing and checks `roles`.
6. **Verify the wiring assumption in the real Pipeline before building on it.** The sports modules route by the
   producer's module name (`frame.sensor.sensor_id`); a Pipeline + Store test (detect → ball → contacts → rally, then
   `count_events`) confirmed it: 1 hit, 1 bounce, 1 rally.
7. **Copy links and numbers from the source, not from memory.** The TrackNetV3 checkpoint link and the YOLO26 digests
   were taken from the README and the GitHub release API; the checkpoint turned out to be a zip
   (`TrackNetV3_ckpts.zip`), not the `.pt` file.
8. **Run the suite the way CI does.** `pytest tests` fails at collection (`from tests.x import` without a package);
   CI runs `python -m unittest discover -s tests`.
9. **An independent review found 13 defects that 39 green synthetic tests did not.** Examples: Ultralytics'
   `model.track` hides detections whose track is not confirmed, so a fast ball would never reach the ball module;
   the record-speed bound refused 30 fps badminton, the frame rate of TrackNetV3's own data; a long pass that flew
   loose was never counted; one missed detection ended a billiards shot; a 60-frame median stalled realtime for
   about 500 ms. Evidence: the review report and the fixes in this branch (tests added for each). Now: an unanchored
   review runs before every sports PR, and synthetic tests include missed detections and long gaps.
10. **`str.replace` replaces every occurrence.** A fix meant for `check_config` also landed in a constructor with the
    same line and broke the module. Now: edits by script assert `count(old) == 1`.

## GCP stage (2026-11-28)

11. **Check the cut against the source before scoring anything.** The first scores put every stack's ball 60-70 px
    off; shifting by three source frames made it 9 px. GAMST and the labels were right (a frame extracted by index
    showed the ball on the label; OpenCV's frame times were exact); `ffmpeg -ss 0 -r 60` had picked source frame
    2k - 3 for clip frame k (pixel comparison). Now: `scripts/sports_bench.py` cuts by frame number and refuses a cut
    whose probed frames do not match their source frames.
12. **One profile entry per role lost the other stacks' models.** Setting up a second stack overwrote the first
    stack's detector in `profile.json`, so its run said "not set up". Now: setup also keeps every candidate by name
    (`candidates`), which `recipes.installed` already read.
13. **A registry flag can silently block setup.** `automatic=False` (copied from RTMW) made setup refuse YOLO26 and
    SigLIP although their weights were pinned. Now: only an unpinned model (TrackNetV3, Google Drive zip) is manual,
    prepared with `--set ballmodel.config=...`, which setup leaves out.
14. **The physics check refused a frame rate on its own data, as designed.** Table tennis at 30 fps: 3.6 frames
    between the fastest two contacts; the bench runs at 60 and 120 fps instead.
15. **The ball part decides a racket recipe.** Same clip, same computation parts: a COCO detector finds the table-tennis
    ball in one labelled frame in ten (ball F1 0.18-0.22); TrackNetV3 in 79 % (F1 0.84), bounces 3 -> 19 of 28. Now: a
    stack's ball part is compared first; a generic detector is not a ball tracker.
16. **Realtime is a property of the machine, and GAMST says so.** On 8 vCPUs every stack processed 5-6 % of a 120 fps
    stream; the run declared the rest as gaps and was marked incomplete. Now: realtime numbers name the machine; a
    realtime claim for racket sports needs a GPU measurement.
17. **Two tries to get a usable recording.** Shell functions do not cross `script`/`asciinema`; `agg` needs a newer glibc
    than Ubuntu 22.04; headless output has no live events. Now: the recorded script is a file, the cast is rendered with
    pyte + PIL, and the live view reads the run's Store read-only.
18. **Wait for an end marker, never for a word.** A wait loop that matched "error" in pip's output rebooted the GPU VM in
    the middle of the CUDA torch install. Now: scripts print one exact end line (`TORCH-FIX-END`) and the next step
    checks the result (CUDA available in every environment) before it starts.
19. **CUDA torch needs its libraries.** `--force-reinstall --no-deps` swapped the CPU wheel for the CUDA one without the
    `nvidia-*` packages, so `libtorch_global_deps.so` was missing. Now: reinstall with dependencies.
20. **A cloud credit can be shared with other work.** A floor on the remaining credit of a billing account cannot be kept
    by one project's runs alone; report the bench project's own cost and the account's remaining credit separately.

## Optimization (2026-11-30)

21. **Measure where the milliseconds go before optimizing.** The models were not the main cost: PIL resizing a 1080p
    frame took 38.8 of TrackNetV3's 56 ms, CPU conversion 17 of RF-DETR's 36 ms, BoT-SORT's motion compensation 21.8 of
    YOLO26-m's 30 ms. Now: per-part timings first (`model_speed.py`, then each stage alone).
22. **Make the same model faster, automatically, and say how it ran.** `gamst.accel` chooses fp16 + compile / TensorRT
    on CUDA, MPS on a Mac, CPU otherwise, falls back when an engine cannot be built, and every record carries the
    runtime. Parity was checked for each change (RF-DETR boxes within 1 px; GPU resize within 0.12 grey levels).
23. **A model alone is not a lane.** YOLO26-m measured 8.4 ms in isolation and 18 ms as a lane; RF-DETR 16 ms alone and
    38 ms sharing the T4 with TrackNetV3. Realtime is decided by the lanes together on one device.
24. **`pgrep -f` matches its own ssh command.** A status check reported a finished run as running. Now: check the
    run's own end marker or its metrics file.
25. **Check the credit before and after each paid run, not only at milestones.** The remaining credit went below the
    owner's floor during the RepCount runs; it was read only afterwards (billing posts late and other projects share
    the account). Now: read the credit before starting a run and stop when the margin is below one hour of the VM.
26. **onnxruntime-gpu can fall back to the CPU silently.** RTMW chose `cuda` but its sessions ran on the CPU (160 ms per
    frame) until `ort.preload_dlls()` loaded the pip-installed CUDA libraries (26.6 ms). Now: the adapter checks the
    session's provider and reports `cpu` when CUDA did not load.
27. **Look for a public mirror before an account or an NDA.** SportsMOT (Codalab sign-up) and SoccerNet tracking
    (thought to need the NDA) were both public on Hugging Face; the Codalab verification mail never arrived. Now: check
    the dataset's Hugging Face / GitHub README first.
28. **Archives made on a Mac carry `._` files**, which broke frame numbering (`._000001.jpg`). Now: the bench skips
    dot files.
29. **`pkill -f NAME` over ssh kills the ssh command itself** (its command line contains NAME), again (lesson of
    `pgrep -f`). Now: stop runs from a script file on the VM.

## Swing and jump benchmarks (2026-12-01)

30. **A long run's Store keeps only its newest records.** The Store's default is 5,000 records and a pose run commits
    several per frame, so the first scoring of the spin bench saw 10 of 132 jumps (4 matched) and the swing bench 18
    of 26 matches; the numbers looked like a weak recipe, not a cut. Now: runs that are scored raise `--max-records`,
    the benches read every event from the headless log, and `count_video --log` draws from it. Compare the report's
    `counts` with what was scored.
31. **Check the truth before scoring against it.** The first FS-Jump3D truth gave 1.4 s of flight and no turns: the
    capture's floor drifts 0.2 m across the rink, so a fixed floor height was wrong. Now: the flight is found around
    the pelvis peak with a local floor, and the truth is checked for plausibility (doubles 1.8-2.3 turns, 0.4-0.55 s
    in the air) before any run.
32. **A Spot VM stops mid-run, several times a day.** Three preemptions on 2026-11-30/12-01. Now: benches keep each
    finished group or camera and skip it on the next start; the wait loop reports an unreachable VM; the VM is
    restarted with a new address and the same script.
33. **One camera is not a measurement of a view-dependent recipe.** body-rotation was right within half a turn on 87 %
    of jumps from one camera and on 2 % from another of the same rink. Now: two or more views are measured and both
    are reported.
34. **The billing page lags by hours; an estimate from it is not a margin.** A reading taken before the video renders
    and the copy off the VM looked safe; two hours later the budget was under the owner's floor (data transfer and
    earlier runs posted late). The VM was stopped at once and not started again. Now: count the margin from the last
    reading minus everything run since, at list prices, and stop well before the floor.
35. **Keep what is needed to re-score before the last run, not after.** The event logs of the swing and spin runs and
    the joints of the spin runs stayed on the VM, and cannot be fetched now without spending. Now: the bench output
    folders (logs, reports, a joint trace) are copied with the summaries at the end of each run.
36. **"Set up by one command" is only true on an empty machine.** Five of 13 recipes were blocked by `automatic=False`
    (zip files, a conversion, a Google Drive link) and nobody noticed, because the development Mac already had the
    files. Running setup with an empty home, only Python 3.10 and a bare PATH found three more gaps the tests had not:
    no certificates in python.org's Python, no ffprobe, and torch's device name written for an ONNX model. Now: a test
    checks every recipe and stack, and setup changes are tried in such an empty home.
