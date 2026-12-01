"""Where who each person is is decided, by timing: post -> ``lanes`` (each pose lane detects, tracks and binds), realtime
-> ``upstream`` (one person-track lane per input decides once; every pose lane crops its boxes and keeps its track ids).

Each layout measured better at one timing and worse at the other, so it is not one default: post measured better with
each lane binding (감스트 F1 관제탑 0.860 vs 0.818, 맨까송 0.600 vs 0.485 upstream); realtime measured better with the
upstream lane, equal to its own post (맨까송 0.485 / 0.485 vs 0.261 / 0.273 lanes). Converted from the automatic rule of
:func:`gamst.recipes.choices.identity_layout` (``LAYOUT_BY_TIMING``): behaviour unchanged. The rule writes the layout on
the person binding item (``identity``); :func:`gamst.recipes.choices.resolve` places it (``gamst.recipes.with_identity``)
and reports it as the ``identity`` choice. A layout already chosen (``--identity``, ``--set person_binding.identity=``,
the recipe file) wins: the rule does not apply then. Off: each pose lane binds (``lanes``, the path before the upstream
lane). ``--set refine.identity_layout_by_timing.post=upstream`` changes one timing's layout.
"""
from . import Refinement, items, with_items

LAYOUTS = ('upstream', 'lanes')
BINDING, POSE = 'person-binding', 'rtmw-pose'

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
OFF = 'lanes'       # the path before the upstream lane: each pose lane binds


def binding(recipe):
    return next(iter(items(recipe, BINDING)), None)


def movable(recipe):
    """Whether the recipe has who-each-person-is to place: an RTMW pose whose joints a person binding reads."""
    found, pose = binding(recipe), next(iter(items(recipe, POSE)), None)
    return found is not None and pose is not None and bool(
        set(found.get('consumes', ())) & ({pose['name']} | set(pose.get('emits', ()))))


def chosen(recipe):
    """The layout already chosen on the binding (the recipe file, ``--set`` or the ``--identity`` flag), or None."""
    given = (binding(recipe) or {}).get('identity')
    return None if given in (None, 'auto') else given


def applies_when(recipe, context):
    timing = context.get('timing')
    if not movable(recipe) or chosen(recipe) is not None or timing not in LAYOUT_BY_TIMING:
        return None
    return f'a person binding reads an RTMW pose at timing {timing}: where who each person is is decided goes by ' \
           'timing (each layout measured better at one timing)'


def _set(recipe, layout):
    if layout not in LAYOUTS:
        raise ValueError(f"refine.identity_layout_by_timing: a layout is {' or '.join(LAYOUTS)}, not {layout!r}")
    first = binding(recipe)
    return with_items(recipe, lambda item: dict(item, identity=layout)
                      if item == first and item.get('identity') in (None, 'auto') else None)


def transform(recipe, params, context):
    return _set(recipe, params[context['timing']])


def when_off(recipe, context):
    return _set(recipe, OFF)


REFINEMENT = Refinement(
    id='identity_layout_by_timing',
    about='where who each person is is decided goes by timing: post -> lanes (each pose lane binds), realtime -> '
          'upstream (one person-track lane, every pose lane inherits its tracks); a layout already chosen wins',
    applies_when=applies_when, transform=transform, when_off=when_off,
    params={timing: layout for timing, (layout, _) in LAYOUT_BY_TIMING.items()}, default_on=True, order=5,
    converted_from='gamst.recipes.choices.identity_layout automatic rule LAYOUT_BY_TIMING (post -> lanes, realtime -> '
                   'upstream)',
    evidence=dict(doc='docs/measurements/upstream-identity-2026-11-30.md section 10; '
                      'docs/wrapup-2026-12-01-identity-realtime-final.md', in_sample=True,
                  numbers='post: 감스트 F1 관제탑 0.860 (lanes) vs 0.818 (upstream), 맨까송 0.600 vs 0.485; realtime: '
                          '맨까송 0.485 / 0.485 (upstream) vs 0.261 / 0.273 (lanes, #384), 관제탑 0.828 / 0.818 (upstream) '
                          'vs 0.747 (lanes, #384, a lower bound)'))
