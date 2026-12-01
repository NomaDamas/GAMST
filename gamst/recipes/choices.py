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
  the owner's truth v2: the rule refinement ``identity_layout_by_timing`` (:data:`LAYOUT_BY_TIMING`), so it is turned
  off or changed like every other (``--set refine.identity_layout_by_timing=off`` -> ``lanes``,
  ``refine.identity_layout_by_timing.post=upstream``). Override: ``--identity``, ``--set person_binding.identity=...``
  (both win over the rule).
- ``identity_device``: where the identity models (SCRFD, LVFace, PersonViT) run: CoreML on Apple silicon, CUDA with an
  NVIDIA GPU, else the CPU (same weights; :func:`gamst.recipes.perception_parts.identity_device`). Override:
  ``--set person_binding.device=...`` / ``compute_units``, or the setup profile's role config.
- ``refinements``: measured criteria added to the recipe's rules and modules when they apply (rule skills,
  :mod:`gamst.rules.refinements`: the identity layout by timing, the body-scale length unit of movement rules, the
  RTMW hand-joint raw-score gate, the upstream crop scale, decision 74's photo rule).
  Override: ``--set refine.<id>=off|on``, ``--set refine.<id>.<param>=VALUE``.
- ``resources``: how much of this machine GAMST may take (:mod:`gamst.resources`): ``cpu_share``, ``nice``,
  ``l2_nice``. Override: ``--cpu-share`` / ``--nice`` / ``--l2-nice``, or the recipe's ``"resources"`` (compose's
  ``resources``).

Precedence of every choice: a flag, then ``set`` / the recipe file, then the automatic rule.
"""
from __future__ import annotations

# who each person is is placed by timing: a rule refinement since 2026-12-01 (gamst/rules/refinements/
# identity_layout_by_timing.py, the measured table and the reasons); this module reports it as the ``identity`` choice
from ..rules.refinements.identity_layout_by_timing import LAYOUT_BY_TIMING, LAYOUTS, movable as _movable  # noqa: E402
from ..rules.refinements.identity_layout_by_timing import binding as _binding  # noqa: E402

TIMING_RULE = 'identity_layout_by_timing'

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


def _place(recipe, timing, *, flag=None, refine_settings=(), movement=None):
    """``(recipe, layout choice or None, added, skipped)``: the rule refinements added (:func:`refine`) and where who each
    person is is decided, as ``{choice: 'identity', chose, by, why}`` (None: the recipe has nothing to place, no RTMW
    pose read by a person binding). Precedence: the ``--identity`` flag, then ``person_binding.identity`` (the recipe or
    ``--set``), then the rule refinement ``identity_layout_by_timing`` (by timing; off: ``lanes``). The flag is written
    on the binding first, so every refinement after it (the upstream crop) sees the layout the run will have."""
    movable = _movable(recipe)
    given = (_binding(recipe) or {}).get('identity') if movable else None
    by = why = None
    if movable and flag not in (None, 'auto'):
        by, why = 'flag', f'--identity {flag}'
        first = _binding(recipe)
        recipe = dict(recipe, modules=[dict(item, identity=flag) if item is first else item
                                       for item in recipe['modules']])
    elif movable and given not in (None, 'auto'):
        by, why = 'set', f'person_binding.identity={given} (the recipe or --set)'
    elif movable and timing not in LAYOUT_BY_TIMING:
        raise SystemExit(f'timing is realtime or post, not {timing!r}')
    recipe, added, skipped = refine(recipe, timing, refine_settings=refine_settings, movement=movement)
    if not movable:
        return recipe, None, added, skipped
    layout = (_binding(recipe) or {}).get('identity')
    if by is None:
        rule = next((item for item in added if item['id'] == TIMING_RULE), None)
        if rule is None:
            by, why = f'off: refine.{TIMING_RULE}=off', 'the timing rule is off: each pose lane binds (the path before ' \
                                                          'the upstream lane)'
        elif rule['by'] == 'default':
            by, why = f'auto: timing={timing}', LAYOUT_BY_TIMING[timing][1]
        else:
            by, why = 'set', f'refine.{TIMING_RULE}.{timing}={layout}'
    if layout not in LAYOUTS:
        raise SystemExit(f"identity is {' or '.join(('auto',) + LAYOUTS)}, not {layout!r}")
    return recipe, dict(choice='identity', chose=layout, by=by, why=why), added, skipped


def identity_layout(recipe, timing, flag=None):
    """``{choice: 'identity', chose, by, why}`` of a recipe at ``timing`` (``post`` | ``realtime``), or None when the
    recipe has nothing to place (no RTMW pose read by a person binding): :func:`_place` with the default refinements."""
    return _place(recipe, timing, flag=flag)[1]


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
    """The recipe as it runs at ``timing``: rule refinements added (:func:`refine`; among them where who each person is
    is decided, by timing), who-each-person-is placed (:func:`gamst.recipes.with_identity`) and every choice listed in
    ``recipe["resolved"]``. ``identity``: the ``--identity`` flag (None or ``auto``: the recipe's setting, else by
    timing); ``refine_settings``: the ``refine.*`` settings; ``movement``: the movement file (path or dict) the run
    counts, when known."""
    from . import with_identity
    device = identity_device(recipe)
    recipe, layout_choice, added, skipped = _place(recipe, timing, flag=identity, refine_settings=refine_settings,
                                                   movement=movement)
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
    device = identity_device(recipe)
    _, layout_choice, added, skipped = _place(recipe, timing, refine_settings=refine_settings, movement=movement)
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
