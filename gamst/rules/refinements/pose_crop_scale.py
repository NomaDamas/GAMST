"""The crop of an upstream box: grown by ``scale`` (1.25) about its centre, on every frame alike, before RTMW reads it.

With the upstream person-track lane (``identity_layout_by_timing``: realtime) the pose lane neither detects nor tracks:
it crops the lane's boxes. A box the tracker moved between detections lags a moving limb, so the crop is grown as the
detector's own path grew the box around the last keypoints (``track_box``), and grown alike on every frame: a crop that
changed size at each detection made the joints jump every 0.5 s (lesson 145). Converted from the pose module's built-in
default (``pose.crop_scale``, :data:`gamst.providers.rtmw_pose.UPSTREAM_BOX_SCALE` = 1.25): behaviour unchanged.
Off: the box as the upstream lane gives it (1.0). An explicit ``--set pose.crop_scale=`` wins.

Measured once on 맨까송 post (upstream; 감스트 matched / said, truth 16): 1.25 -> 8 / 17 (F1 0.485), 1.1 -> 9 / 18
(0.529), 1.0 -> 7 / 17 (0.424); 관제탑 not run, so the default stays 1.25 (lesson 154). In-sample.
"""
from . import Refinement, items, with_items
from .identity_layout_by_timing import POSE, binding, movable

OFF = 1.


def _upstream(recipe):
    """Whether the RTMW pose crops upstream boxes: the recipe is placed upstream already (the pose item reads a track
    table), or its binding's layout says upstream (set, or by ``identity_layout_by_timing`` before this one)."""
    if any(item.get('tracks') or item.get('upstream_boxes') for item in items(recipe, POSE)):
        return True
    return movable(recipe) and (binding(recipe) or {}).get('identity') == 'upstream'


def applies_when(recipe, context):
    if not items(recipe, POSE) or not _upstream(recipe):
        return None
    return 'the RTMW pose crops the upstream person-track lane\'s boxes: each crop is grown about its centre, alike on ' \
           'every frame'


def _scale(value):
    scale = float(value)
    if not 1. <= scale <= 2.:
        raise ValueError(f'refine.pose_crop_scale.scale is 1..2, not {value!r}')
    return scale


def transform(recipe, params, context):
    scale = _scale(params['scale'])
    return with_items(recipe, lambda item: dict(item, crop_scale=scale)
                      if item.get('use') == POSE and 'crop_scale' not in item else None)


def when_off(recipe, context):
    return with_items(recipe, lambda item: dict(item, crop_scale=OFF)
                      if item.get('use') == POSE and 'crop_scale' not in item else None)


REFINEMENT = Refinement(
    id='pose_crop_scale',
    about='the RTMW pose grows each upstream box by scale about its centre before reading it, alike on every frame, '
          'so a limb the box lags stays in the crop',
    applies_when=applies_when, transform=transform, when_off=when_off, params=dict(scale=1.25), default_on=True,
    order=30, converted_from='pose.crop_scale default 1.25 (rtmw_pose.UPSTREAM_BOX_SCALE) on the upstream path',
    evidence=dict(doc='docs/measurements/upstream-identity-2026-11-30.md (round 2, "Against the target"); lessons 145, '
                      '154', in_sample=True,
                  numbers='맨까송 post, upstream, 감스트 matched / said (truth 16), one run each: 1.25 -> 8 / 17 (F1 0.485), '
                          '1.1 -> 9 / 18 (0.529), 1.0 -> 7 / 17 (0.424); 관제탑 not run'))
