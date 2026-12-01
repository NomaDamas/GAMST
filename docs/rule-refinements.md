# Rule refinements ("rule skills")

## 한국어 요약

- **무엇:** 측정으로 찾은 기준(예: 몸을 옆으로 돌려도 길이·속도가 터지지 않는 길이 단위)을 규칙 하나·recipe 하나에 손으로
  넣지 않고, **작은 선언 단위(refinement)** 로 `gamst/rules/refinements/`에 둡니다. 파일 하나가 하나의 "규칙 스킬"입니다.
- **자동 보강:** recipe를 만들거나 확인하거나 돌릴 때(`compose_recipe`, `validate_request`, HUD 설정 단계, 설정 계획,
  `gamst recipe run`) GAMST가 목록을 보고 **적용되고 켜져 있는 것**을 순서대로 recipe에 더하고, 무엇을 왜 더했는지 적습니다
  (보고서 `refinements`, `get_pipeline`의 `notes.refinements`, compose/validate 답의 `refinements.added / skipped / available`).
- **조합:** 여러 개가 순서(`order`)대로 적용되고, 서로 충돌한다고 선언한 둘이 함께 켜지면 어느 것을 끄라고 말하며 거부합니다.
- **사람·에이전트가 바꾸기:** `--set refine.<id>=off|on`, `--set refine.<id>.<param>=값` (MCP compose의 `set`도 같음).
- **첫 refinement `body_scale_normalizer` (기본 켬):** 규칙의 길이 단위를 어깨너비 대신 max(어깨너비, 0.2 × 사람 상자 높이)로.
  재생(replay) 측정: 맨까송 감스트 F1 0.600 → 0.621(옛 post), 0.485 → 0.500(upstream post); 관제탑 감스트 변화 없음, 모두의 가짜
  사건 감소. **in-sample**(규칙을 맞춘 두 클립에서 잰 것). 실제 실행 확인은 `docs/wrapup-2026-12-01-identity-realtime-final.md` 7절.
- **바꿔 넣은 기존 기준 `photo_is_person` (결정 74):** 동작은 그대로(`exclusive=false`, `concurrent_face=0.5`). 끄면 한 사람 한 트랙.
- **2026-12-01 나머지 기준도 모두 옮김 (동작 그대로, 기본 켬):**
  - `identity_layout_by_timing`: 누구인지 정하는 곳을 타이밍으로(post → lanes, realtime → upstream). `--identity`와
    `--set person_binding.identity=`가 여전히 이깁니다. 끄면 lanes(레인마다). `choices.resolve`가 여전히 단 하나의 입구입니다.
  - `hand_score_gate`: RTMW 손 관절은 raw 점수 3.0 이상일 때만 보임(`hand_open`, 손 관절 규칙). 끄면 몸처럼 visibility로.
  - `pose_crop_scale`: upstream 상자를 1.25배로 키워 자름(upstream일 때만). 끄면 상자 그대로(1.0).
- **옮기지 않은 것 하나:** `_hand_on`(L2 기록을 실행의 hook에 넘김). 모듈 설정이 아니라 파이프라인이 기록을 넘기는 방식이고,
  "끔"은 다른 기준이 아니라 #384의 불완전한 보고서 버그를 되살리는 것이라 그대로 둡니다(아래 표).
- **확인:** 플래그 없이 만든 recipe 세 가지(동작, 사람+동작, 말)가 이전과 같은 모듈 설정으로 풀림(골든 테스트), 실제 실행
  관제탑 0.871 (37/46/39), 맨까송 0.710 (11/15/16)으로 Main과 사건 단위까지 같음.

## Why

The owner (2026-12-01): "이런 기준들을 gamst에게 프로세스로 넣을 때 자동으로 recipe에 보강할 수 있도록, 그리고 조합할 수
있도록 skill처럼 넣든가 해서 Generalization 추상화해." The punch rule of 맨까송 counted 감스트's own non-punch movements
because the rule divides lengths by the shoulder width, which collapses when a person turns sideways
(`docs/measurements/counting-gaps-analysis-2026-12-01.md`). The fix is general (any rule that measures lengths), so it is
not written into one rule file: it is a refinement that GAMST adds wherever it applies.

## The concept

A refinement (`gamst.rules.refinements.Refinement`) is a small declared unit:

| field | what |
|---|---|
| `id` | its name, used in `--set refine.<id>...` |
| `about` | one line |
| `applies_when(recipe, context)` | the reason it applies (one line), or None. `context`: `timing`, `movement` (the movement file's dict, None when not known yet), `inputs` |
| `transform(recipe, params, context)` | the recipe with the module items' settings it sets (each part reads its own) |
| `when_off(recipe, context)` | optional: what "off" sets when it applies (None: nothing, the parts' defaults) |
| `params` | parameters and their defaults |
| `evidence` | `doc`, `numbers`, `in_sample` |
| `default_on` | on unless turned off |
| `order` | lower first |
| `conflicts` | ids that may not be on together with it |
| `converted_from` | the hard-coded criterion it replaced, behaviour unchanged |

`gamst.rules.refinements.augment(recipe, context, settings)` applies every refinement that applies and is on, in
`order`, and returns what was added (`{id, why, params, by, in_sample}`) and skipped (`{id, why}`). It is called from
one place, `gamst.recipes.choices` (`resolve` for a run, `preview` for compose / validate / the HUD's setup step,
`rules` for the setup plan), next to the other choices of how a recipe runs here (identity layout by timing, identity
device, budget). A composed recipe keeps `refine.*` settings under `"refine"`; the run applies them again by the same
rules.

## How to add one (a new rule skill)

1. Add `gamst/rules/refinements/<id>.py` that defines `REFINEMENT = Refinement(...)`. The registry loads every module of
   the package that defines one; nothing else is registered by hand.
2. `applies_when` reads the recipe (its module items, `gamst.rules.refinements.items(recipe, 'exemplar')`) and the
   context (`measures(movement['rule'])` lists the measure kinds a rule uses, `rate` looked through). Return a one-line
   reason.
3. `transform` only sets module item keys (`with_items(recipe, change)`); the part that builds the module reads them
   (for example `gamst/recipes/parts.py` passes `length_unit` to the exemplar counter). Never overwrite a key the owner
   set (`setdefault`, or check the key first).
4. State the evidence: the measurement doc, the numbers, and whether they are in-sample. Default on only when it was
   measured better or equal on every clip it was measured on.
5. Test it in `tests/test_rule_refinements.py`: when it applies and when not, what it sets, off, a parameter.

## The list

| id | default | converted from | what | evidence |
|---|---|---|---|---|
| `identity_layout_by_timing` | on (order 5) | `choices.identity_layout`'s automatic rule (`LAYOUT_BY_TIMING`) | where who each person is is decided: post -> `lanes`, realtime -> `upstream`; params `post`, `realtime`; applies when a person binding reads an RTMW pose and no layout is chosen yet; off: `lanes`. `--identity` and `--set person_binding.identity=` win (the flag is written on the binding before any refinement runs, so later ones see the run's layout). Reported as the `identity` choice (`by: auto: timing=...`, as before) | post 관제탑 0.860 vs 0.818, 맨까송 0.600 vs 0.485 (lanes vs upstream); realtime 맨까송 0.485 / 0.485 vs 0.261 / 0.273, 관제탑 0.828 / 0.818 vs 0.747 (`upstream-identity-2026-11-30.md` section 10), in-sample |
| `body_scale_normalizer` | on (order 10) | (new) | movement-rule lengths (`height`, `offset`, `distance` and their rates) in max(shoulder width, k x box height), k = 0.2; applies when the rule measures lengths (or the movement is not known yet) | replay, in-sample: 맨까송 0.600 -> 0.621, 0.485 -> 0.500, 0.529 -> 0.581, 0.424 -> 0.483; 관제탑 감스트 unchanged, everyone 60/90 -> 60/86 (#390). Real runs: wrap-up 2026-12-01 section 7 |
| `hand_score_gate` | on (order 20) | `rtmw_pose.HAND_MIN_RAW_SCORE` = 3.0, the exemplar's gate when nothing was set | an RTMW hand joint is known only at raw score >= `min_raw` (3.0), not by the clipped 0..1 visibility; sets `exemplar.hand_min_raw_score`; applies to exemplar counters that may read RTMW joints when the rule reads hands (`hand_open`, a hand joint, through `rate`) or the movement is not known yet; off: `false`, hands by visibility as the body | 맨까송, 80 hand crops labelled by eye: `hand_open` known at 3.0 for 9/9 fists, 27/28 open hands, 18/43 crops without a clear hand (0.3 visibility: 9, 28, 43) (`testbed-2026-11-26.md`), in-sample; off not measured on a count |
| `pose_crop_scale` | on (order 30, after the layout) | `pose.crop_scale` default 1.25 (`rtmw_pose.UPSTREAM_BOX_SCALE`) | the RTMW pose grows each upstream box by `scale` about its centre, alike on every frame; sets `pose.crop_scale`; applies only when the pose crops upstream boxes (the layout is `upstream`); off: 1.0, the box as it is | 맨까송 post, upstream, one run each: 1.25 -> 8/17 (0.485), 1.1 -> 9/18 (0.529), 1.0 -> 7/17 (0.424); 관제탑 not run (lesson 154), in-sample |
| `photo_is_person` | on (order 50) | `person_binding` defaults `exclusive=False`, `concurrent_face=0.5` | decision 74: a person may be on two tracks at once with their own evidence; a second track needs its own face >= `concurrent_face` (0.5), never body alone; off: one person on one track (`exclusive`) | 관제탑 post: every second claim allowed 0.727, 0.5 rule 0.818, exclusive 0.828; events on the photo's track 0 (`upstream-identity-2026-11-30.md` section 10) |

No two of them declare a conflict; the order matters once: `pose_crop_scale` reads the layout `identity_layout_by_timing`
(or a flag, or `--set`) chose before it, so with the timing rule off a realtime run is `lanes` and nothing is cropped.

### Converted without changing behaviour: how it was checked

- Each converted refinement writes, on by default, exactly the value the part used when the key was absent (3.0, 1.25,
  the timing table, `exclusive=false` / `concurrent_face=0.5`); an explicit `--set MODULE.KEY` always wins.
- Golden test (`tests/test_rule_refinements_converted.py`, fixture `tests/fixtures/resolved_recipes_main_7f7ab3d.json`
  written by the same function on Main 7f7ab3d): three composed recipes (a movement; a person and a movement; words),
  post and realtime, no flags, through `gamst recipe run`'s own path. The modules, their order, the inputs, the
  identity layout and its `{chose, by, why}`, and the pose fallback's lanes recipe are the same; every module's
  effective settings (its keys, with the parts' built-in defaults filled in) are equal. The only keys now written out
  are `exemplar.hand_min_raw_score: 3.0` and, on the upstream path only, `pose.crop_scale: 1.25`.
- Real runs (guard, post, the default recipe, truth v2, `gamst.eval.multi_person`, 2026-12-01): 관제탑 0.871 (37/46/39),
  맨까송 0.710 (11/15/16), Main's numbers (`docs/wrapup-2026-12-01-identity-realtime-final.md`). Every counted event is
  identical to Main's runs of the same settings (97 and 24 events: start, end, track, who).

### Not converted, and why

| criterion | where | why it stays |
|---|---|---|
| L2 records reach the run's hook (`_hand_on`, from #386) | `gamst/pipeline.py` (`Pipeline._hand_on`; the L1 path is `_run_item`) | It is not a module setting: the Pipeline, not a module, decides where a committed record goes, and a module does not know whether it runs in L1 or in an L2 fork. L1 records go to the same hook unconditionally; `_hand_on` only makes L2 do the same. Expressing it as a setting would need a new pipeline switch (a behaviour path that does not exist today), and its "off" is not another criterion but #384's bug back: the report held 1,343 of 2,015 binding events and 관제탑 realtime read 0.747 instead of the Store's numbers. It changes nothing in the Store or the counts, only whether the application's hook (report, view) sees what the Store has. |

### Known limits

- Calibration from example clips (`movement_rule.calibrate`) measures in shoulder widths; a calibrated rule run with
  `body_scale_normalizer` reads its numbers in the new unit. On the owner's clips this was measured (above); a rule
  calibrated on other clips should be checked.
- `body_scale_normalizer`'s evidence is in-sample (the clips its rule was tuned on); so is every converted refinement's.
- Paths that do not run a recipe through `choices.resolve` read hands with the built-in gate 3.0 and are not reached by
  `refine.hand_score_gate`: the joints a demonstration records for calibration (`gamst/recipes/movement.py`,
  `_JointsTap`) and the replay of recorded poses (`gamst/eval/pose_dump.py`). With the refinement on (the default) this
  is the same value; turned off, a run reads hands by visibility while a calibration demonstration still gates them.
