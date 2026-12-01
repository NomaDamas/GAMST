"""An RTMW hand joint is known only at a raw keypoint score of ``min_raw`` (3.0) or more, not by the 0..1 visibility.

RTMW's scores are SimCC maxima, not probabilities: hands not in view score about 1.6-6.7 raw, so the clipped 0..1 value
(1) passed nearly all of them. ``hand_open`` and every hand joint of a movement rule read through this gate. Converted
from the exemplar's built-in default (:data:`gamst.providers.rtmw_pose.HAND_MIN_RAW_SCORE` = 3.0, which
``pose_exemplar.raw_score_gates`` used when nothing was set): behaviour unchanged. Off: hands are read by their
visibility, as the body (0.3; the reading before the gate) — not measured on a count, only on the crops below. An
explicit ``--set exemplar.hand_min_raw_score=`` wins.

Measured on the owner's 맨까송 clip (80 hand crops labelled by eye, docs/measurements/testbed-2026-11-26.md "Hand joints
and hand_open"): ``hand_open`` known with the raw gate 3.0 for 9 / 9 fists, 27 / 28 open hands and 18 / 43 crops with no
clear hand (25 dropped), against 9 / 28 / 43 with the 0.3 visibility gate. In-sample (one clip; the sample is stratified
by value, so the rates describe the sample, not the clip).
"""
from . import Refinement, items, leaves, with_items

OFF = False     # no raw gate: hand joints by visibility, as the body


def _counters(recipe):
    """Exemplar counters that may read RTMW joints (MediaPipe has no hand joints; Sapiens2's are gated by its own
    score)."""
    return [item for item in items(recipe, 'exemplar') if item.get('source') in ('rtmw', None)]


def reads_hands(rule):
    """Whether a movement rule reads hand points: ``hand_open``, or a relation of hand joints (``rate`` looked
    through)."""
    from ...providers.movement_rule import HAND_MEASURES
    from ...providers.pose_exemplar import HAND_JOINTS
    for step in (rule or {}).get('steps', ()) if isinstance(rule, dict) else ():
        for leaf in leaves(step.get('when') or {}):
            measure = leaf['measure']
            while isinstance(measure, dict) and len(measure) == 1 and 'rate' in measure:
                measure = measure['rate']
            for kind, argument in (measure.items() if isinstance(measure, dict) else ()):
                if kind in HAND_MEASURES or isinstance(argument, (list, tuple)) and any(
                        name in HAND_JOINTS for name in argument):
                    return True
    return False


def applies_when(recipe, context):
    if not _counters(recipe):
        return None
    movement = context.get('movement')
    rule = movement.get('rule') if isinstance(movement, dict) else None
    if rule is None:
        return ('a movement counted from body joints; a rule given later that reads hands reads them through this gate'
                if movement is None else None)
    if not reads_hands(rule):
        return None
    return 'the movement rule reads hand points (hand_open or hand joints): RTMW\'s hand joints are known by their raw ' \
           'score, not the clipped visibility'


def _set(recipe, value):
    targets = _counters(recipe)
    return with_items(recipe, lambda item: dict(item, hand_min_raw_score=value)
                      if item in targets and 'hand_min_raw_score' not in item else None)


def transform(recipe, params, context):
    least = params['min_raw']
    if isinstance(least, bool) or not isinstance(least, (int, float)):
        raise ValueError(f'refine.hand_score_gate.min_raw is a number, not {least!r}')
    return _set(recipe, float(least))


def when_off(recipe, context):
    return _set(recipe, OFF)


REFINEMENT = Refinement(
    id='hand_score_gate',
    about='an RTMW hand joint (hand_open, hand joints of a rule) is known only at raw score >= min_raw, not by the '
          'clipped 0..1 visibility that passes hands out of view',
    applies_when=applies_when, transform=transform, when_off=when_off, params=dict(min_raw=3.), default_on=True,
    order=20, converted_from='rtmw_pose.HAND_MIN_RAW_SCORE = 3.0 (the exemplar\'s hand gate when nothing was set)',
    evidence=dict(doc='docs/measurements/testbed-2026-11-26.md ("Hand joints and hand_open", "Raw-score gate")',
                  in_sample=True,
                  numbers='맨까송, 80 hand crops labelled by eye: hand_open known at raw >= 3.0 for 9/9 fists, 27/28 open '
                          'hands, 18/43 crops without a clear hand (0.3 visibility gate: 9/9, 28/28, 43/43); off '
                          '(visibility) not measured on a count'))
