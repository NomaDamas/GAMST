"""The length unit of a movement rule: max(shoulder width, k x the person's box height), not the shoulder width alone.

A rule's ``height`` / ``offset`` / ``distance`` (and their rates) are divided by the shoulder width. When a person turns
sideways the shoulders nearly overlap, the width falls towards 0 and every length and speed blows up: on 맨까송 the
punch rule fired on 감스트's own non-punch movements (28-45 s). With the floor the unit stays a body length.
Measured (replay of recorded runs, docs/measurements/counting-gaps-analysis-2026-12-01.md, #390; in-sample: the
owner's two clips the rule was tuned on).
"""
from . import Refinement, items, measures, with_items

LENGTHS = {'height', 'offset', 'distance'}


def _counters(recipe):
    return [item for item in items(recipe, 'exemplar') if item.get('source') in ('rtmw', 'sapiens2', None)]


def applies_when(recipe, context):
    if not _counters(recipe):
        return None
    movement = context.get('movement')
    rule = movement.get('rule') if isinstance(movement, dict) else None
    if rule is None:
        return ('a movement counted from body joints; a rule given later divides its lengths by this unit' if
                movement is None else None)
    used = measures(rule) & LENGTHS
    if not used:
        return None
    return f"the movement rule measures {', '.join(sorted(used))} in body lengths (the shoulder width alone collapses " \
           'when a person turns sideways)'


def transform(recipe, params, context):
    k = float(params['k'])
    return with_items(recipe, lambda item: dict(item, length_unit=dict(kind='body_scale', k=k))
                      if item in _counters(recipe) and 'length_unit' not in item else None)


REFINEMENT = Refinement(
    id='body_scale_normalizer',
    about='a movement rule\'s lengths are divided by max(shoulder width, k x the person\'s box height), so a person '
          'turned sideways does not make lengths and speeds blow up',
    applies_when=applies_when, transform=transform, params=dict(k=.2), default_on=True, order=10,
    evidence=dict(doc='docs/measurements/counting-gaps-analysis-2026-12-01.md', in_sample=True,
                  numbers='replay, 감스트 F1 on 맨까송: old post 0.600 -> 0.621, new post 0.485 -> 0.500, crop 1.1 '
                          '0.529 -> 0.581, 0.424 -> 0.483; 관제탑 post: 감스트 unchanged, everyone 60/90 -> 60/86 '
                          '(fewer false events)'))
