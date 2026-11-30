"""How a recipe runs here and now, resolved in one place (owner, 2026-12-01: wrap the capabilities into recipes, in a
general way, chosen automatically rather than by hand flags).

A recipe says what to count. How it runs on this machine and at this timing is a set of choices that GAMST resolves by
itself, by the same rules for ``gamst recipe run``, ``compose_recipe`` / ``validate_request`` (MCP), the HUD's setup
step and the setup plan (``gamst recipe setup --dry-run``, ``gamst recipe show``). Each resolved choice is
``{choice, chose, by, why}``: ``by`` is who decided (``flag``: a command-line option; ``set``: ``--set MODULE.KEY`` or
compose's ``set``, saved in the recipe file; ``recipe``: the recipe file's own value; ``auto``: the rule below), and
``why`` is the reason, with the measurement where one decided it. ``get_pipeline`` (``notes.resolved``), the report
(``resolved``) and the HUD (one line) show them.

The choices (:data:`OPTIONS`):

- ``identity``: where who each person is is decided. ``lanes``: each pose lane detects, tracks and binds (an L2
  interval takes over by box overlap); ``upstream``: one person-track lane per input decides once and every pose lane
  (L1 and each L2 interval) crops its boxes and keeps its track ids. Automatic by timing, by what measured better on
  the owner's truth v2 (:data:`LAYOUT_BY_TIMING`). Override: ``--identity``, ``--set person_binding.identity=...``.
- ``identity_device``: where the identity models (SCRFD, LVFace, PersonViT) run: CoreML on Apple silicon, CUDA with an
  NVIDIA GPU, else the CPU (same weights; :func:`gamst.recipes.perception_parts.identity_device`). Override:
  ``--set person_binding.device=...`` / ``compute_units``, or the setup profile's role config.
- ``refinements``: measured criteria added to the recipe's rules and modules when they apply (rule skills,
  :mod:`gamst.rules.refinements`: e.g. the body-scale length unit of movement rules, decision 74's photo rule).
  Override: ``--set refine.<id>=off|on``, ``--set refine.<id>.<param>=VALUE``.
- ``resources``: how much of this machine GAMST may take (:mod:`gamst.resources`): ``cpu_share``, ``nice``,
  ``l2_nice``. Override: ``--cpu-share`` / ``--nice`` / ``--l2-nice``, or the recipe's ``"resources"`` (compose's
  ``resources``).

Precedence of every choice: a flag, then ``set`` / the recipe file, then the automatic rule.
"""
from __future__ import annotations

LAYOUTS = ('upstream', 'lanes')

# timing -> (layout, why): measured on the owner's truth v2 (감스트 F1 of what the Store kept; 0.5 s), the same models
# and settings; docs/measurements/upstream-identity-2026-11-30.md §10 and docs/wrapup-2026-12-01-identity-realtime-final.md
LAYOUT_BY_TIMING = {
    'post': ('lanes', 'post measured better with each lane binding (one uninterrupted lane, nothing to hand over): '
                      '감스트 F1 관제탑 0.860 vs 0.818, 맨까송 0.600 vs 0.485 (upstream)'),
    'realtime': ('upstream', 'realtime measured better with one upstream person-track lane, and equal to its own post: '
                             '맨까송 0.485 / 0.485 vs 0.261 / 0.273 (lanes, #384) and 0.385 / 0.552 (lanes + CoreML, #388); '
                             '관제탑 0.828 / 0.818 vs 0.747 (#384, a lower bound) and 0.667 (#388, 1 run); no identity lost '
                             'across L1/L2 boundaries (every lane keeps the same track ids). Ends paired by (track, start), '
                             'docs/measurements/counting-gaps-analysis-2026-12-01.md'),
}

OPTIONS = {
    'identity': dict(set='person_binding.identity', flag='--identity', values=('auto',) + LAYOUTS, default='auto',
                     about='where who each person is is decided: lanes (each pose lane binds) or upstream (one '
                           'person-track lane per input, every pose lane inherits its tracks); auto: by timing, '
                           'post -> lanes, realtime -> upstream (measured)'),
    'identity_device': dict(set='person_binding.device', flag=None, values=('auto', 'coreml', 'cuda', 'cpu'),
                            default='auto',
                            about='where the face and body identity models run: auto picks CoreML on Apple silicon, '
                                  'CUDA with an NVIDIA GPU, else the CPU (same weights, embeddings measured equal)'),
    'resources': dict(set='recipe "resources" {cpu_share, nice, l2_nice}', flag='--cpu-share / --nice / --l2-nice',
                      values=None, default=dict(cpu_share=1., nice=0, l2_nice=10),
                      about='how much of this machine GAMST may take: the CPU share of the CPU model workers, their OS '
                            'priority, and the priority of L2 (correction) workers'),
}

KOREAN_LAYOUT = dict(upstream='위쪽 한 레인', lanes='레인마다')
RESOURCE_KEYS = dict(cpu_share=(float, .01, 1.), nice=(int, 0, 20), l2_nice=(int, 0, 20))


def _binding(recipe):
    return next((item for item in recipe.get('modules', ()) if item.get('use') == 'person-binding'), None)


def _movable(recipe):
    """Whether the recipe has who-each-person-is to place: an RTMW pose whose joints a person binding reads."""
    binding = _binding(recipe)
    pose = next((item for item in recipe.get('modules', ()) if item.get('use') == 'rtmw-pose'), None)
    return binding is not None and pose is not None and bool(
        set(binding.get('consumes', ())) & ({pose['name']} | set(pose.get('emits', ()))))


def identity_layout(recipe, timing, flag=None):
    """``{choice: 'identity', chose, by, why}`` of a recipe at ``timing`` (``post`` | ``realtime``), or None when the
    recipe has nothing to place (no RTMW pose read by a person binding)."""
    if not _movable(recipe):
        return None
    given = (_binding(recipe) or {}).get('identity')
    if flag not in (None, 'auto'):
        layout, by, why = flag, 'flag', f'--identity {flag}'
    elif given not in (None, 'auto'):
        layout, by, why = given, 'set', f'person_binding.identity={given} (the recipe or --set)'
    else:
        if timing not in LAYOUT_BY_TIMING:
            raise SystemExit(f'timing is realtime or post, not {timing!r}')
        layout, why = LAYOUT_BY_TIMING[timing]
        by = f'auto: timing={timing}'
    if layout not in LAYOUTS:
        raise SystemExit(f"identity is {' or '.join(('auto',) + LAYOUTS)}, not {layout!r}")
    return dict(choice='identity', chose=layout, by=by, why=why)


def _onnx_device(hardware=None):
    from ..crew.setup import onnx_device
    return onnx_device(hardware)


_HOST = {}


def _host_device():
    """This host's identity device, looked up once per process (the HUD's setup step validates on every change)."""
    if 'device' not in _HOST:
        _HOST['device'] = _onnx_device()
    return _HOST['device']


def identity_device(recipe, hardware=None):
    """Where the identity models will run, as planned before any worker starts: the binding item's ``device`` /
    ``compute_units`` (``set``), else this host (``auto``). A device in the setup profile's role config wins at run
    time; the run reports what really started (``devices``)."""
    binding = _binding(recipe)
    if binding is None:
        return None
    if 'device' in binding or 'compute_units' in binding:
        device = binding.get('device', 'coreml')
        units = binding.get('compute_units')
        return dict(choice='identity_device', chose=device + (f'/{units}' if units else ''), by='set',
                    why='person_binding.device / compute_units (the recipe or --set)')
    found = _host_device() if hardware is None else _onnx_device(hardware)
    units = found.get('compute_units')
    return dict(choice='identity_device', chose=found['device'] + (f'/{units}' if units else ''),
                by=f"auto: {found['host']}",
                why='the same weights on the fastest device of this host: CoreML on Apple silicon (embeddings equal '
                    'to the CPU, cosine 1.0000000; post F1 equal), CUDA with an NVIDIA GPU, else the CPU; a profile '
                    'device wins, and a host device that does not start falls back to the CPU')


def check_resources(value):
    """``{cpu_share, nice, l2_nice}`` checked (a subset is fine), or a ValueError naming what is wrong."""
    if value is None:
        return {}
    if not isinstance(value, dict) or set(value) - set(RESOURCE_KEYS):
        raise ValueError(f"resources: an object of {', '.join(RESOURCE_KEYS)}")
    checked = {}
    for key, raw in value.items():
        kind, low, high = RESOURCE_KEYS[key]
        if isinstance(raw, bool) or not isinstance(raw, (int, float)) or kind is int and int(raw) != raw:
            raise ValueError(f'resources.{key}: a number from {low} to {high}')
        number = kind(raw)
        if not low <= number <= high:
            raise ValueError(f'resources.{key}: a number from {low} to {high}')
        checked[key] = number
    return checked


def resources(recipe, flags=None):
    """``(values, choice)``: the budget a run applies (:func:`gamst.resources.apply`): each of ``cpu_share``, ``nice``,
    ``l2_nice`` from its flag, else the recipe's ``"resources"``, else what is set (the environment, the defaults)."""
    from .. import resources as budget
    flags = {key: value for key, value in (flags or {}).items() if value is not None}
    try:
        own = check_resources(recipe.get('resources'))
    except ValueError as error:
        raise SystemExit(f'{recipe.get("name")}: {error}') from None
    values = {**budget.settings(), **own, **flags}
    by = 'flag' if flags else 'recipe' if own else 'default'
    return values, dict(choice='resources', chose={key: values[key] for key in RESOURCE_KEYS}, by=by,
                        why='the owner\'s computer is also the owner\'s own: CPU model threads, nice of every worker, '
                            'nice of L2 workers (gamst/resources.py)')


def _movement(movement):
    """The movement file's dict (a path, a dict or None)."""
    if movement is None or isinstance(movement, dict):
        return movement
    import json
    from pathlib import Path
    try:
        return json.loads(Path(movement).read_text())
    except (OSError, ValueError):
        return None


def refine(recipe, timing, *, refine_settings=(), movement=None):
    """``(recipe, added, skipped)``: the rule refinements that apply, added (:func:`gamst.rules.refinements.augment`).
    A wrong ``refine.*`` setting or two conflicting refinements: SystemExit with the sentence."""
    from ..rules.refinements import augment
    try:
        return augment(recipe, dict(timing=timing, movement=_movement(movement), inputs=recipe.get('inputs', ())),
                       refine_settings)
    except ValueError as error:
        raise SystemExit(str(error)) from None


def refinement_choice(added):
    return dict(choice='refinements', chose=[item['id'] for item in added], by='auto',
                why='; '.join(f"{item['id']}: {item['why']}" + (' (in-sample)' if item.get('in_sample') else '')
                              for item in added) or 'none applies')


def resolve(recipe, timing, *, identity=None, refine_settings=(), movement=None):
    """The recipe as it runs at ``timing``: rule refinements added (:func:`refine`), who-each-person-is placed
    (:func:`gamst.recipes.with_identity`) and every choice listed in ``recipe["resolved"]``. ``identity``: the
    ``--identity`` flag (None or ``auto``: the recipe's setting, else by timing); ``refine_settings``: the
    ``refine.*`` settings; ``movement``: the movement file (path or dict) the run counts, when known."""
    from . import with_identity
    layout_choice = identity_layout(recipe, timing, identity)
    device = identity_device(recipe)
    recipe, added, skipped = refine(recipe, timing, refine_settings=refine_settings, movement=movement)
    chosen = [choice for choice in (layout_choice, device) if choice is not None] + [refinement_choice(added)]
    layout = layout_choice['chose'] if layout_choice else None
    binding = _binding(recipe)
    if binding is not None and 'identity' in binding:     # a choice of the recipe, not a setting of a module
        recipe = dict(recipe, modules=[{key: value for key, value in item.items() if key != 'identity'}
                                       if item is binding else item for item in recipe['modules']])
    if layout is not None:
        recipe = with_identity(recipe, layout)
    recipe = dict(recipe, refinements=added, refinements_skipped=skipped, resolved=chosen)
    return dict(recipe, identity=layout) if layout else recipe


def preview(recipe, timing, *, resources_given=None, refine_settings=(), movement=None):
    """What :func:`resolve` (and the run's budget) will choose for ``recipe`` at ``timing``, without running it: the
    choices ``compose_recipe`` and ``validate_request`` return and the HUD's setup step shows, and the refinements."""
    layout_choice, device = identity_layout(recipe, timing), identity_device(recipe)
    _, added, skipped = refine(recipe, timing, refine_settings=refine_settings, movement=movement)
    found = [choice for choice in (layout_choice, device) if choice is not None] + [refinement_choice(added)]
    if resources_given is not None:
        recipe = dict(recipe, resources=resources_given)
    return found + [resources(recipe)[1]], dict(added=added, skipped=skipped)


def rules(recipe):
    """The setup plan's view (``gamst recipe setup --dry-run``, ``show``): every option with its one-line description,
    what the recipe sets, and how ``auto`` resolves (identity: per timing; the device: on this host); every rule
    refinement with its description, parameters, evidence and default."""
    from ..rules.refinements import available
    binding = _binding(recipe) or {}
    found = {}
    for name, option in OPTIONS.items():
        entry = dict(about=option['about'], values=option['values'], default=option['default'], set_by=option['set'])
        if option['flag']:
            entry['flag'] = option['flag']
        found[name] = entry
    found['identity'].update(applies=_movable(recipe), recipe=binding.get('identity', 'auto'),
                             auto={timing: dict(chose=layout, why=why) for timing, (layout, why) in
                                   LAYOUT_BY_TIMING.items()})
    device = identity_device(recipe)
    if device is not None:
        found['identity_device'].update(runs_on=device['chose'], by=device['by'])
    found['resources']['recipe'] = recipe.get('resources') or {}
    found['refinements'] = dict(about='measured criteria added when they apply (gamst/rules/refinements/); '
                                      '--set refine.<id>=off|on, refine.<id>.<param>=VALUE',
                                available=available())
    return found


def hud_line(choices):
    """``(korean, english)`` of the identity choice for the HUD, or None."""
    choice = next((item for item in choices or () if item.get('choice') == 'identity'), None)
    if choice is None:
        return None
    how = str(choice.get('by') or '')
    auto = how.startswith('auto')
    reason_ko = ('post 측정이 더 정확' if choice['chose'] == 'lanes' else '실시간 측정이 더 정확') if auto else '지정'
    return (f"누구인지 {KOREAN_LAYOUT.get(choice['chose'], choice['chose'])} · {'자동: ' if auto else ''}{reason_ko}",
            f"identity: {choice['chose']} ({how})")
