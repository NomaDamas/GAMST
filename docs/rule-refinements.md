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

| id | default | what | evidence |
|---|---|---|---|
| `body_scale_normalizer` | on (order 10) | movement-rule lengths (`height`, `offset`, `distance` and their rates) in max(shoulder width, k x box height), k = 0.2; applies when the rule measures lengths (or the movement is not known yet) | replay, in-sample: 맨까송 0.600 -> 0.621, 0.485 -> 0.500, 0.529 -> 0.581, 0.424 -> 0.483; 관제탑 감스트 unchanged, everyone 60/90 -> 60/86 (#390). Real runs: wrap-up 2026-12-01 section 7 |
| `photo_is_person` | on (order 50) | decision 74: a person may be on two tracks at once with their own evidence; a second track needs its own face >= `concurrent_face` (0.5), never body alone; off: one person on one track (`exclusive`) | 관제탑 post: every second claim allowed 0.727, 0.5 rule 0.818, exclusive 0.828; events on the photo's track 0 (`upstream-identity-2026-11-30.md` section 10) |

### Candidates (not converted, and why)

| criterion | where | why not now |
|---|---|---|
| RTMW hand joints known only at raw score >= 3.0 | `rtmw_pose.HAND_MIN_RAW_SCORE`, `pose_exemplar.raw_score_gates` (now takes a `minimum`, and the exemplar a `hand_min_raw_score`) | part of how RTMW hands are read for every rule; "off" (hands by visibility) was not measured, so a refinement could only restate the constant |
| the upstream crop scale 1.25 | `pose.crop_scale` (RTMW, upstream boxes) | already a pose setting; 1.1 measured once on 맨까송 only (lesson 154) |
| identity layout by timing | `gamst/recipes/choices.py` | already a resolved recipe choice with the same override style (`--identity`, `--set person_binding.identity`); a second mechanism would duplicate it |
| L2 records reach the run's hook (`_hand_on`) | `gamst/pipeline.py` | pipeline mechanics (complete reports), not a criterion of a rule |

### Known limits

- Calibration from example clips (`movement_rule.calibrate`) measures in shoulder widths; a calibrated rule run with
  `body_scale_normalizer` reads its numbers in the new unit. On the owner's clips this was measured (above); a rule
  calibrated on other clips should be checked.
- `body_scale_normalizer`'s evidence is in-sample (the clips its rule was tuned on).
