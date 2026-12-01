"""Body turns about the vertical axis and time in the air, from 2D joints (figure skating, diving, gymnastics, dance).

A person turning about the vertical axis shows the camera a shoulder line whose signed width (right shoulder x minus
left shoulder x, hips averaged in) changes sign every half turn: facing, side, back, side, facing. Counting the sign
changes with hysteresis (``min_width`` of the torso height on each side) counts half turns; two make a turn. The
direction of a turn cannot be told from 2D joints alone, so it is not reported.

Time in the air: the ankles leave the ground line (the lowest ankle position of the last ``ground_ms``) by more than
``lift`` torso heights; the ground line is kept as it was at take-off until the ankles come back within half of
that (landing); a jump has a start, an end, its airtime and the turns counted during it.

Physics bounds (FS-Jump3D, docs/measurements M5: a ground line over 1.5 s let a skater gliding away from the camera
look airborne for 1.3-2.8 s, and the turns on the ice in that span were counted): a person leaving the ground with
take-off speed v is in the air 2v / g, under ``max_air_ms`` (1 s, a 1.2 m rise) for any jump from the floor, so a
longer "flight" is perspective, not a jump, and is dropped; a side that does not hold for half of a half turn at
``max_rev_s`` (turns per second, the recipe's sampling bound) is pose jitter (left and right swapped for a frame or
two), not a turn.

This is **experimental**: measured once on FS-Jump3D (docs/measurements/sports-2026-11-28.md, M5: one camera right
within half a turn on 87 % of jumps, another on 2 %), before the physics bounds above. It reads the
joints input of a pose module (the derived input ``pose_joints`` or ``target_joints``) by the pose's own keypoint set (RTMW, YOLO26-pose,
Sapiens2, MediaPipe), or by ``mapping`` (``"coco"``, ``"mediapipe"``) when given. Sampling: a turn shows two
sign changes, so ``gamst recipe check`` requires ``fps >= 4 x max_rev_s`` (rotation sampling with symmetry 2).
"""
from __future__ import annotations

import threading

from ..capabilities import CapabilitySpec, OutputField

COCO = dict(left_shoulder=5, right_shoulder=6, left_hip=11, right_hip=12, left_ankle=15, right_ankle=16)
MEDIAPIPE = dict(left_shoulder=11, right_shoulder=12, left_hip=23, right_hip=24, left_ankle=27, right_ankle=28)
MAPPINGS = dict(coco=COCO, mediapipe=MEDIAPIPE)


def _points(pose, mapping, min_visibility):
    if mapping is None:     # the pose's own keypoint set decides (RTMW, YOLO26-pose, Sapiens2, MediaPipe)
        from .pose_exemplar import keypoint_reading
        mapping, min_visibility = keypoint_reading(pose)
    landmarks = pose.get('landmarks') or ()
    found = {}
    for name, index in mapping.items():
        if index < len(landmarks):
            point = landmarks[index]
            if point.get('visibility', 1.) >= min_visibility:
                found[name] = (float(point['x']), float(point['y']))
    return found


class BodySpin:
    def __init__(self, *, mapping=None, min_visibility=.3, min_width=.15, lift=.25, ground_ms=500, min_air_ms=120,
                 max_air_ms=1000, max_rev_s=6., aspect=1., trace=None, capability_id='sports.spin'):
        self.mapping = None if mapping is None else MAPPINGS[mapping] if isinstance(mapping, str) else dict(mapping)
        self.min_visibility, self.min_width, self.lift = float(min_visibility), float(min_width), float(lift)
        self.ground_ms, self.min_air_ms, self.max_air_ms = int(ground_ms), int(min_air_ms), int(max_air_ms)
        self.min_half_ms = 1000. / (2 * float(max_rev_s)) if max_rev_s else 0.
        self.aspect = float(aspect)     # image width / height when the poses do not say
        # diagnostics for a local benchmark only: the joints this module read, one JSON line per frame, to replay
        # changes of this module without the pose model (scripts/sports_spin_replay.py); never in the Store
        self._trace = open(trace, 'a') if trace else None
        self._lock = threading.RLock()
        self.spec = CapabilitySpec(
            capability_id, capability_id, 'video', 'gamst.sports_spin', f'1.{min_width}-{lift}',
            (OutputField('turns', 'number'), OutputField('airborne', 'boolean'), OutputField('jumps', 'integer'),
             OutputField('events', 'array')),
            'frame', stateful=True, freshness_ms=1000, interpretation='estimate', devices=('cpu',), license='Apache-2.0')
        self.reset()

    def reset(self):
        with self._lock:
            self._side = 0              # sign of the last confident shoulder width
            self._half_turns = 0
            self._pending = None        # (other side, since ms) not yet held long enough to count
            self._ankles = []           # (ms, lowest ankle y) for the ground line
            self._air = None            # (start_ms, half turns at start, ground line at take-off)
            self._jumps = 0

    def process(self, frame):
        from ..private_payload import poses_of
        with self._lock:
            poses = poses_of(frame.data)
            if not poses:
                return None
            pose = max((pose for pose in poses if isinstance(pose, dict)), default=None,
                       key=lambda pose: ((pose.get('bbox') or {}).get('width', 0) * (pose.get('bbox') or {}).get('height', 0)))
            points = {} if pose is None else _points(pose, self.mapping, self.min_visibility)
            aspect = (float(pose.get('image_width') or 1) / float(pose.get('image_height') or 1)) \
                if pose is not None and pose.get('image_width') and pose.get('image_height') else self.aspect
            if self._trace is not None:
                import json
                self._trace.write(json.dumps(dict(ms=frame.timestamp_ms, aspect=round(aspect, 5), points={
                    name: [round(v, 5) for v in point] for name, point in points.items()})) + '\n')
                self._trace.flush()
            return self.step(frame.timestamp_ms, points, aspect)

    def step(self, at, points, aspect):
        """One frame's joints (name -> (x, y), 0..1) and image aspect: the record, or None when the torso is not seen."""
        with self._lock:
            need = ('left_shoulder', 'right_shoulder', 'left_hip', 'right_hip')
            if not all(name in points for name in need):
                return None
            events = []
            shoulders_y = (points['left_shoulder'][1] + points['right_shoulder'][1]) / 2
            hips_y = (points['left_hip'][1] + points['right_hip'][1]) / 2
            # in pixels: x is normalised by the image width and y by its height (a landscape frame would otherwise
            # shrink the width against the torso by height / width)
            torso = max(1e-6, abs(hips_y - shoulders_y))
            width = aspect * ((points['right_shoulder'][0] - points['left_shoulder'][0]) +
                              (points['right_hip'][0] - points['left_hip'][0])) / (2 * torso)
            side = 1 if width > self.min_width else -1 if width < -self.min_width else 0
            if side and self._side and side != self._side:
                # the new side must hold for half of the shortest half turn: a pose that swaps left and right for a
                # frame or two flips the sign and back, which is not a turn
                if self._pending is None or self._pending[0] != side:
                    self._pending = (side, at)
                if at - self._pending[1] >= self.min_half_ms / 2:
                    self._half_turns += 1
                    events.append(dict(event='spin.half_turn', index=self._half_turns, timestamp_ms=at))
                    self._side, self._pending = side, None
            elif side:
                self._side, self._pending = side, None
            ankles = [points[name][1] for name in ('left_ankle', 'right_ankle') if name in points]
            if ankles:
                lowest = max(ankles)        # image y grows downward: the lower ankle has the larger y
                if self._air is None:
                    self._ankles = [(ms, y) for ms, y in self._ankles if at - ms <= self.ground_ms] + [(at, lowest)]
                    ground = max(y for _, y in self._ankles)
                    if ground - lowest > self.lift * torso:
                        self._air = (at, self._half_turns, ground)
                else:
                    start, turns_at, ground = self._air
                    if at - start > self.max_air_ms:        # longer than any jump from the floor: perspective
                        self._air, self._ankles = None, [(at, lowest)]
                    elif ground - lowest <= self.lift * torso / 2:      # landed
                        self._air, self._ankles = None, [(at, lowest)]
                        if at - start >= self.min_air_ms:
                            self._jumps += 1
                            events.append(dict(event='spin.jump', index=self._jumps, start_ms=start, end_ms=at,
                                               timestamp_ms=at, airtime_ms=at - start,
                                               turns=(self._half_turns - turns_at) / 2))
            return self.spec.validate(dict(turns=self._half_turns / 2, airborne=self._air is not None,
                                           jumps=self._jumps, events=events))
