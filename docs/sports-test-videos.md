# Sports test videos

63 test runs of five sports recipes, failures included, drawn by `python -m gamst.count_video`: the count, the events
on a time bar and the HUD line of each event, which is what an agent reads over MCP. All are post runs (a finished
file). Not here: `billiards` (nothing measured), realtime runs, and the 25 extra tracking clips of M3b (numbers only). The short
demo cuts, the parts and the commands are in [sports.md](sports.md#videos); the numbers and how they were measured
in [measurements/sports-2026-11-28.md](measurements/sports-2026-11-28.md); what it is worth in
[sports-direction.md](sports-direction.md).

The clips are non-commercial research footage, shown for demonstration with credit; rights stay with the dataset
authors and the original owners. Re-encoded to 720p for GitHub; the HUD is drawn at 1080p.

## Index

| category | videos | data | jump to |
|---|---|---|---|
| Racket (`racket-rally`) | 4 | OpenTTGames (Voeikov et al., CC BY-NC-SA 4.0) | [racket-rally](#racket-rally) |
| Team (`team-field`) | 9 | SportsMOT (Cui et al., annotations CC BY-NC 4.0; broadcast footage) | [team-field](#team-field) · [football](#team-football) · [basketball](#team-basketball) · [volleyball](#team-volleyball) |
| Body repetitions (`body-reps`) | 30 | RepCount-A (Hu et al., TransRAC) | [body-reps](#body-reps) · [jumping jacks](#reps-jumping-jacks) · [push-ups](#reps-push-ups) · [squats](#reps-squats) · [pull-ups](#reps-pull-ups) · [front raises](#reps-front-raises) · [pommel horse](#reps-pommel-horse) · [sit-ups](#reps-sit-ups) · [bench press](#reps-bench-press) |
| Swing (`swing`) | 16 | GolfDB (McNally et al., CC BY-NC 4.0) | [swing](#swing) · [down-the-line](#swing-down-the-line) · [face-on](#swing-face-on) |
| Rotation in the air (`body-rotation`) | 12 (4 runs × 3 parts) | FS-Jump3D (Tanaka et al., CC BY-NC-SA 4.0) | [body-rotation](#body-rotation) · [camera 7](#rotation-camera-7) · [camera 1](#rotation-camera-1) |

Each video starts at the first frame of its run. The stack names the models: `sota` is GAMST's pick,
`roboflow` and `ultralytics` are those vendors' own combinations ([sports.md §4](sports.md#4-stacks-whose-models-fill-the-parts)).

<a id="racket-rally"></a>
## Racket: `racket-rally`

OpenTTGames `test_2`, table tennis, 30 s. Ball track, every bounce and hit, rally length. 28 labelled bounces.

| run | result |
|---|---|
| [sota, post, 60 fps](#racket-post60-sota) | ball F1 0.84; bounces 19 right of 28 (F1 0.67), 6.2 ms time error |
| [roboflow, post, 60 fps](#racket-post60-roboflow) | ball F1 0.22; bounces 3 right of 28 |
| [ultralytics, post, 60 fps](#racket-post60-ultralytics) | ball F1 0.18; bounces 3 right of 28 |
| [sota, post, 120 fps](#racket-gpu-post120-sota) | ball F1 0.81; bounces 14 right of 28 (F1 0.51) |

<a id="racket-post60-sota"></a>
**sota, post, 60 fps** · ball F1 0.84; bounces 19 right of 28 (F1 0.67), 6.2 ms time error

https://github.com/user-attachments/assets/f4ac4e3c-27f9-43de-8ff7-bc2cbadb7f11

<a id="racket-post60-roboflow"></a>
**roboflow, post, 60 fps** · ball F1 0.22; bounces 3 right of 28

https://github.com/user-attachments/assets/5cbf3127-3648-437a-b6d5-fe038f291430

<a id="racket-post60-ultralytics"></a>
**ultralytics, post, 60 fps** · ball F1 0.18; bounces 3 right of 28

https://github.com/user-attachments/assets/8c520814-601a-4176-be34-37818f014b82

<a id="racket-gpu-post120-sota"></a>
**sota, post, 120 fps** · ball F1 0.81; bounces 14 right of 28 (F1 0.51)

https://github.com/user-attachments/assets/cb12313a-e984-45c2-8db0-9ecba2704e5e

<a id="team-field"></a>
## Team: `team-field`

SportsMOT, three clips at 25 fps, post. Tracked players with team colours and estimated possession changes.
MOTA / IDF1 / ID switches against the labelled tracks; possession is not labelled in SportsMOT and is not scored.

<a id="team-football"></a>
### Football (`v_gQNyhv8y0QY_c013`)

**roboflow** · MOTA 0.83 / IDF1 0.72 / 40 ID switches

https://github.com/user-attachments/assets/8bdb8217-8d66-4cc7-a9a0-f87d31dc738a

**sota** · MOTA 0.80 / IDF1 0.67 / 56 ID switches

https://github.com/user-attachments/assets/e26a5c0c-902f-464a-a61f-6dd445f9c00e

**ultralytics** · MOTA 0.79 / IDF1 0.71 / 181 ID switches

https://github.com/user-attachments/assets/ea3972bd-ff42-45e5-8bd1-5c4bfb4d2b68

<a id="team-basketball"></a>
### Basketball (`v_-6Os86HzwCs_c009`)

**roboflow** · MOTA 0.62 / IDF1 0.52 / 29 ID switches

https://github.com/user-attachments/assets/d961d719-0267-4c12-9f83-890b4c4eae91

**sota** · MOTA 0.58 / IDF1 0.53 / 28 ID switches

https://github.com/user-attachments/assets/2bea0e74-9d6c-4802-91e5-42380176f7ef

**ultralytics** · MOTA 0.48 / IDF1 0.45 / 179 ID switches

https://github.com/user-attachments/assets/432833c7-5d57-4555-9824-530bbc30a0c1

<a id="team-volleyball"></a>
### Volleyball (`v_ApPxnw_Jffg_c016`)

**roboflow** · MOTA 0.35 / IDF1 0.55 / 15 ID switches

https://github.com/user-attachments/assets/ef53ff66-4b10-4148-8fd0-c3e1fe5999ec

**sota** · MOTA 0.30 / IDF1 0.49 / 18 ID switches

https://github.com/user-attachments/assets/d156486e-032c-4e77-84a2-8f1aedc5bd93

**ultralytics** · MOTA 0.17 / IDF1 0.49 / 192 ID switches

https://github.com/user-attachments/assets/0be15bb9-d36a-40ba-98b9-acf4e5f2e56a

<a id="body-reps"></a>
## Body repetitions: `body-reps`

RepCount-A test videos. The first two labelled repetitions are the demonstration; the ones after them are counted.
Jumping jacks are exact; other standing exercises vary by video (squats 16 of 15 and 1 of 12, push-ups 4 of 4 and 0 of
55); lying ones (sit-ups, bench press) fail because the pose of a lying body differs too much between two repetitions ([measurements, M2](measurements/sports-2026-11-28.md)).

| exercise | clip | true | sota | ultralytics |
|---|---|---|---|---|
| [jumping jacks](#reps-jumping-jacks) | `train1615` | 8 | 8 | 8 |
| [jumping jacks](#reps-jumping-jacks) | `stu5_23` | 50 | 50 | 50 |
| [push-ups](#reps-push-ups) | `stu8_42` | 4 | 4 | 4 |
| [push-ups](#reps-push-ups) | `stu9_52` | 55 | 0 | 0 |
| [squats](#reps-squats) | `stu6_63` | 15 | 16 | 14 |
| [squats](#reps-squats) | `stu9_64` | 12 | 1 | 6 |
| [pull-ups](#reps-pull-ups) | `stu10_36` | 27 | 33 | 7 |
| [pull-ups](#reps-pull-ups) | `stu2_39` | 4 | 0 | 0 |
| [front raises](#reps-front-raises) | `stu10_17` | 9 | 5 | 6 |
| [front raises](#reps-front-raises) | `stu10_24` | 12 | 0 | 0 |
| [pommel horse](#reps-pommel-horse) | `stu13_30` | 27 | 14 | 0 |
| [pommel horse](#reps-pommel-horse) | `stu13_31` | 39 | 0 | 0 |
| [sit-ups](#reps-sit-ups) | `stu3_53` | 9 | 0 | 0 |
| [sit-ups](#reps-sit-ups) | `train3344` | 12 | 0 | 0 |
| [bench press](#reps-bench-press) | `stu7_4` | 6 | 0 | 1 |

<a id="reps-jumping-jacks"></a>
### Jumping jacks

**`train1615` · sota** · counted 8 of 8

https://github.com/user-attachments/assets/54f55f49-9254-41e2-b6f4-82372d41c873

**`train1615` · ultralytics** · counted 8 of 8

https://github.com/user-attachments/assets/42d63aa8-fecc-4a97-b7ee-6759fcf43d10

**`stu5_23` · sota** · counted 50 of 50

https://github.com/user-attachments/assets/35e8071d-ccda-4be1-837b-11682233c541

**`stu5_23` · ultralytics** · counted 50 of 50

https://github.com/user-attachments/assets/c6e481fc-b6a3-44c9-a68f-5d1b02c86d91

<a id="reps-push-ups"></a>
### Push-ups

**`stu8_42` · sota** · counted 4 of 4

https://github.com/user-attachments/assets/0429757c-e7b7-4c4a-a368-65544ffeeb14

**`stu8_42` · ultralytics** · counted 4 of 4

https://github.com/user-attachments/assets/1149800c-a18b-44d6-b34d-27f1289eca15

**`stu9_52` · sota** · counted 0 of 55

https://github.com/user-attachments/assets/68f2b512-6fd5-40aa-9602-379150c06e6c

**`stu9_52` · ultralytics** · counted 0 of 55

https://github.com/user-attachments/assets/5777f11d-3b1c-4f68-a2fe-eea392024962

<a id="reps-squats"></a>
### Squats

**`stu6_63` · sota** · counted 16 of 15

https://github.com/user-attachments/assets/959e24b9-2c68-4f7b-8508-2256efd54b56

**`stu6_63` · ultralytics** · counted 14 of 15

https://github.com/user-attachments/assets/7f4a4610-335f-4a68-874f-7a3d063575da

**`stu9_64` · sota** · counted 1 of 12

https://github.com/user-attachments/assets/fc601b2a-01d8-4d1d-b73c-80a5fabeecf5

**`stu9_64` · ultralytics** · counted 6 of 12

https://github.com/user-attachments/assets/e72d2c5b-d246-476e-9858-ebd4762854d9

<a id="reps-pull-ups"></a>
### Pull-ups

**`stu10_36` · sota** · counted 33 of 27

https://github.com/user-attachments/assets/bdd8ac31-1d33-4fb7-9f61-e2caedbc1bb5

**`stu10_36` · ultralytics** · counted 7 of 27

https://github.com/user-attachments/assets/adc7369a-6497-4abb-a827-8347b5384628

**`stu2_39` · sota** · counted 0 of 4

https://github.com/user-attachments/assets/bfbc5019-1f26-4a67-8bba-c3a5cbb6683c

**`stu2_39` · ultralytics** · counted 0 of 4

https://github.com/user-attachments/assets/d0e69e6a-6c15-45a2-8564-3cf58edcf361

<a id="reps-front-raises"></a>
### Front raises

**`stu10_17` · sota** · counted 5 of 9

https://github.com/user-attachments/assets/af853733-eaee-4463-9044-1a47965bd547

**`stu10_17` · ultralytics** · counted 6 of 9

https://github.com/user-attachments/assets/6c99ef2f-65fb-4531-947f-d4d2893da4a6

**`stu10_24` · sota** · counted 0 of 12

https://github.com/user-attachments/assets/239b8465-f8df-4982-805b-f08497c35424

**`stu10_24` · ultralytics** · counted 0 of 12

https://github.com/user-attachments/assets/dc7b78f5-f386-4bf7-bc1b-219a1227e1f6

<a id="reps-pommel-horse"></a>
### Pommel horse

**`stu13_30` · sota** · counted 14 of 27

https://github.com/user-attachments/assets/5c27941f-f5a2-4acf-b2c8-0c902d8a2265

**`stu13_30` · ultralytics** · counted 0 of 27

https://github.com/user-attachments/assets/23b3e9b3-745f-4d1e-b8b5-c9337bc93945

**`stu13_31` · sota** · counted 0 of 39

https://github.com/user-attachments/assets/e7c4cdb0-2934-4715-977a-69b25cf9e6b1

**`stu13_31` · ultralytics** · counted 0 of 39

https://github.com/user-attachments/assets/30902a90-b1d0-4182-bdf6-f921e202ab7a

<a id="reps-sit-ups"></a>
### Sit-ups

**`stu3_53` · sota** · counted 0 of 9

https://github.com/user-attachments/assets/1bcf9298-4150-49f4-b1c9-b2c908a7c5df

**`stu3_53` · ultralytics** · counted 0 of 9

https://github.com/user-attachments/assets/1c63b623-6ebb-48fd-9598-d051c059ea77

**`train3344` · sota** · counted 0 of 12

https://github.com/user-attachments/assets/1a6b1b40-e2f5-4b02-bd84-220394dada8d

**`train3344` · ultralytics** · counted 0 of 12

https://github.com/user-attachments/assets/e6cf263d-04d0-47ab-b6fe-e67d2160063d

<a id="reps-bench-press"></a>
### Bench press

**`stu7_4` · sota** · counted 0 of 6

https://github.com/user-attachments/assets/00117656-7a59-4f0e-b549-643886863a40

**`stu7_4` · ultralytics** · counted 1 of 6

https://github.com/user-attachments/assets/f4f18ebd-bef7-4d63-a011-3ad8457e4c99

<a id="swing"></a>
## Swing: `swing`

GolfDB, silent 160 px clips joined per golfer and view, five swings each after a two-swing demonstration.
Counted / right of 5.

<a id="swing-down-the-line"></a>
### Down the line

**Brooke Henderson · sota** · counted 5, right 5 of 5

https://github.com/user-attachments/assets/4d3a925e-22e2-4fa6-93fe-4a1990233e7b

**Brooke Henderson · ultralytics** · counted 1, right 0 of 5

https://github.com/user-attachments/assets/f2770b8d-9d25-4aeb-9084-e09344dc4799

**Lexi Thompson · sota** · counted 5, right 5 of 5

https://github.com/user-attachments/assets/5898e324-e966-4f5b-a438-e803f2f8e16f

**Lexi Thompson · ultralytics** · counted 0, right 0 of 5

https://github.com/user-attachments/assets/bf60a933-f8e5-40ec-a4bb-cb82a21423d5

**Rory Mcilroy · sota** · counted 3, right 3 of 5

https://github.com/user-attachments/assets/0f6a101e-60c1-4a6e-be58-8abf71e15f55

**Rory Mcilroy · ultralytics** · counted 6, right 4 of 5

https://github.com/user-attachments/assets/33c412d6-e702-4633-bd30-94a21de0393d

**Michelle Wie · sota** · counted 3, right 2 of 5

https://github.com/user-attachments/assets/5fe3e97a-b474-43ee-9264-997e6f21ef80

**Michelle Wie · ultralytics** · counted 2, right 2 of 5

https://github.com/user-attachments/assets/3a05e037-5926-4d08-a10e-d94d0e89f22c

**Lydia Ko · sota** · counted 2, right 2 of 5

https://github.com/user-attachments/assets/18a841e4-6e68-4764-be38-ce33f63835be

**Lydia Ko · ultralytics** · counted 2, right 1 of 5

https://github.com/user-attachments/assets/b4e18364-69a0-4fef-8263-4715552e3610

<a id="swing-face-on"></a>
### Face on

**Brooke Henderson · sota** · counted 4, right 4 of 5

https://github.com/user-attachments/assets/f8b9c6ef-d52e-4eed-b57b-e00e68e03f31

**Brooke Henderson · ultralytics** · counted 0, right 0 of 5

https://github.com/user-attachments/assets/87bad1f4-bd90-49e2-b79f-29fdfcedef62

**Michelle Wie · sota** · counted 3, right 3 of 5

https://github.com/user-attachments/assets/d88f6cc3-6646-4717-85ca-e3e1f3bab93e

**Michelle Wie · ultralytics** · counted 0, right 0 of 5

https://github.com/user-attachments/assets/09e629a5-2d17-44cb-b92e-9736e5ee2fb9

**Lydia Ko · sota** · counted 1, right 1 of 5

https://github.com/user-attachments/assets/726b7461-34fe-46d2-bf41-181b60d7a80d

**Lydia Ko · ultralytics** · counted 0, right 0 of 5

https://github.com/user-attachments/assets/d73e1335-4eba-41c5-b1d6-86a8efa489c4

<a id="body-rotation"></a>
## Rotation in the air: `body-rotation` (experimental)

FS-Jump3D skater A, 60 jumps, 5 min per camera, turns counted from the shoulder line and checked against the motion
capture. Camera 7 is usable, camera 1 is not; the extra jumps came from perspective drift read as flight (bounded
afterwards, not re-measured). Each run is split into three 100 s parts.

<a id="rotation-camera-7"></a>
### Camera 7

**sota** · 87 % of jumps within half a turn, 72 extra jumps

Part 1 (0-100 s)

https://github.com/user-attachments/assets/7543e7b0-deb7-4240-9151-90bf0e760e26

Part 2 (100-200 s)

https://github.com/user-attachments/assets/59412abb-ee27-4318-b4ed-eea48e427d60

Part 3 (200-300 s)

https://github.com/user-attachments/assets/72ad10a4-9351-4af0-88a6-858e01dccee5

**ultralytics** · 88 % of jumps within half a turn, 78 extra jumps

Part 1 (0-100 s)

https://github.com/user-attachments/assets/ad5e1bbf-7d18-4472-9b62-10d98913ff04

Part 2 (100-200 s)

https://github.com/user-attachments/assets/4347cec1-1851-40ae-ba0c-2aec985d766b

Part 3 (200-300 s)

https://github.com/user-attachments/assets/6e8bc42a-9ef8-424d-8a1d-8cc7543d258f

<a id="rotation-camera-1"></a>
### Camera 1

**sota** · 2 % of jumps within half a turn, 87 extra jumps

Part 1 (0-100 s)

https://github.com/user-attachments/assets/907b610c-37c7-4020-a197-cf53db26f8ab

Part 2 (100-200 s)

https://github.com/user-attachments/assets/c1c19618-30e0-42ab-b8bf-400178bec63b

Part 3 (200-300 s)

https://github.com/user-attachments/assets/1cdd135e-8b8f-40ed-9500-761fd071b2f2

**ultralytics** · 0 % of jumps within half a turn, 30 extra jumps

Part 1 (0-100 s)

https://github.com/user-attachments/assets/1619a190-4e14-4920-a7c0-619c3b1e15f9

Part 2 (100-200 s)

https://github.com/user-attachments/assets/da2283da-5328-4038-a57a-83f639dc24ed

Part 3 (200-300 s)

https://github.com/user-attachments/assets/419b1f9b-9e7c-481c-89b0-5f5f8d36433a
