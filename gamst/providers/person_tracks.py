"""The upstream person-track lane: who each person is, found once per input, before any pose or count lane.

Owner, 2026-11-30: identity must not be lost across L1/L2 lanes; box overlap between lanes is no proof that two boxes
are one person; detect the person upstream, keep the target continuously, and let every lane below inherit it as it is.

Before (``--identity lanes``, the old path): each pose lane (L1 and every L2 interval) ran its own detector, tracker and
person binding; an L2 interval took over who a track was by box overlap at the cut. Now (``--identity upstream``, the
default for the person-action recipe):

    camera ──> person_tracks (ONE lane per input, never split)
                 person detector at a cadence (YOLOX-m, the pose model's own detector) + a motion tracker on every frame
                 + who each track is (face + whole-body appearance, :class:`gamst.providers.person_binding.PersonBinding`)
                 writes {track_id, box} of every frame into the run's TrackTable, and person.bound / person.unbound
                 records (``vision.person_binding``)
           └─> pose (L1, and L2 intervals when L1 falls behind): crops exactly the TrackTable's boxes of that frame,
                 keeps their track_id (no detector, no tracker, no binding of its own) ─> channels ─> count

So an L2 interval counts the same track ids as L1 and post, and who did it is what the one upstream binding says, with
no matching and no handover. A pose lane is the same function of (frame, its boxes) in every lane.

**Boxes.** On a detection frame the boxes are the detector's (at most ``max_poses``, as the pose model's own detector
gave them); in between, each box of the frame before moves with the image: the median of the optical flow of a grid of
points in it, each point checked forward and backward (median flow, Kalal et al. 2010; OpenCV pyramidal Lucas-Kanade).
A box whose points cannot be followed is dropped until the next detection; a frame with no box detects at once (as the
pose model did with nobody in view). Track ids: the OC-SORT tracker over those boxes, frame by frame (as before over the
pose model's boxes). The tracker runs on every frame; nothing here waits for a model except a detection and, while the
lane is not behind, the face and body scores it asked for.

**Who.** :class:`PersonTracks` is a :class:`PersonBinding` over box-only poses: the body crop is the box; the face is
looked for in the box's upper part (:func:`box_head_region`; the face model's detector picks the face nearest the box's
middle, ``pick='upper'``). Everything else is the binding's own (thresholds, retroactive first binding, scene cuts,
one person on one track at a time, reach-back, anonymous persons, enrolment while it runs).

**Keeping up (realtime).** The lane measures how far behind its input it is (the input's newest frame minus this
frame). Below ``wait_below_ms`` each frame waits for the scores it asked for (as post does: none is replaced or dropped);
above it, scores are decided on when they come back. Above ``slow_above_ms`` faces and bodies are looked at half as
often; above ``detect_slow_above_ms`` the detector runs half as often. Every frame still gets its boxes: the tracker
always runs. ``status()`` says how many frames ran in each state.

**Fallback (the owner's rule, 2026-11-30).** Only if this lane itself falls more than its ``catch_up.lag_ms`` behind is it
cut, like a pose lane: it jumps to its newest frame, and a catch-up worker (a fork of it, the same models) works off the
frames it skipped. That worker starts ``catch_up_lead_ms`` (2.5 s) before the last frame before the cut on which an
enrolled person was confirmed by face (:meth:`catch_up_from`), so it re-derives who each track is from that same
evidence; it writes tracks only for the skipped frames (the backlog), and the pose lanes wait for them. The start is
capped at ``catch_up_cap_ms`` (15 s) before the cut: evidence older than that is not read again, so a person last
confirmed earlier is found again only by the faces of those 15 s (or later). A person nobody confirmed in that window
starts the worker at the cap.

Post (``--timing post``) runs this same lane over every frame in order, waiting for every score, so realtime and post
share how identity is decided by construction; they differ only where the realtime lane did not wait.
"""
from __future__ import annotations

import asyncio
import threading
import time
from collections import deque

from .person_binding import CAPABILITY, PersonBinding, UNKNOWN

TABLE_KEEP_MS = 30 * 60 * 1000     # frames of tracks kept for pose lanes that are behind (an L2 interval reads its own)
TABLE_WAIT_S = 120.                # a reader waits at most this long for a frame (a lane given up never writes again)
FLOW_WIDTH = 640                   # optical flow on the frame scaled to at most this width
FLOW_GRID = 8                      # points per side of the grid in each box
FLOW_MIN_POINTS = 6                # fewer good points: the box is not followed (until the next detection)
FLOW_MAX_FB_PX = 2.                # forward-backward error of a good point, in pixels of the scaled frame
FLOW_SIZE_BOUND = (.9, 1.1)        # a moved box's width and height stay within this of its last detection's
CONTINUE_OVERLAP = .7              # a new detection continues a lost track: the narrower box this much inside the other
CONTINUE_VERTICAL = .6             # ... their vertical extents overlapping this much (of the union)


# ---------------------------------------------------------------- the boxes of every frame, shared by every lane

class TrackTable:
    """``{track_id, box}`` of every frame of one input, written by the upstream lane, read by every pose lane (L1, each
    L2 interval, post). A frame not written yet is waited for; a frame the live lane passed without writing it (it
    failed there) is None (no persons), unless a catch-up worker holds it (:meth:`hold`)."""

    def __init__(self, keep_ms=TABLE_KEEP_MS, wait_s=TABLE_WAIT_S):
        self.keep_ms, self.wait_s, self.frames, self.waiters = int(keep_ms), float(wait_s), {}, {}
        self.newest, self.holds, self.ended, self.owners = None, [], False, []
        self.counts = dict(written=0, read=0, waited=0, wait_ms=0., missing=0, pruned=0, filled_late=0, failed=0,
                           timeouts=0)
        self._writes = 0
        self._lock = threading.RLock()      # written on the upstream lane's thread, read on the Pipeline's

    def put(self, ts, entries, *, live=True):
        with self._lock:
            self._put(int(ts), entries, live)

    def _put(self, ts, entries, live):
        self.frames[ts] = tuple(entries)
        self.counts['written'] += 1
        if not live:
            self.counts['filled_late'] += 1
        else:
            self.newest = ts if self.newest is None else max(self.newest, ts)
        self._wake()
        self._writes += 1
        if self._writes % 512 == 0 and self.newest is not None:
            cutoff = self.newest - self.keep_ms
            old = [key for key in self.frames if key < cutoff]
            for key in old:
                del self.frames[key]
            self.counts['pruned'] += len(old)

    def failed(self, ts):
        """The live lane failed on frame ``ts``: it has no tracks (readers are not left waiting for it)."""
        with self._lock:
            self.counts['failed'] += 1
            self.newest = int(ts) if self.newest is None else max(self.newest, int(ts))
            self._wake()

    def hold(self, low, high):
        """A catch-up worker will write ``[low, high]``: readers wait for it there."""
        with self._lock:
            self.holds.append((int(low), int(high)))

    def release(self, low, high):
        """The worker is done (or failed): what it did not write is None."""
        with self._lock:
            if (int(low), int(high)) in self.holds:
                self.holds.remove((int(low), int(high)))
            self._wake()

    def end(self):
        """The input ended: nothing more will be written."""
        with self._lock:
            self.ended = True
            self._wake()

    def _settled(self, ts):
        if ts in self.frames:
            return True
        if any(low <= ts <= high for low, high in self.holds):
            return False
        return self.ended or self.newest is not None and ts <= self.newest

    def _wake(self):
        for ts in [key for key in self.waiters if self._settled(key)]:
            value = self.frames.get(ts)
            if value is None:
                self.counts['missing'] += 1
            from ..lane_thread import settle
            for future in self.waiters.pop(ts):
                settle(future, value)       # a reader's future, on the reader's loop

    async def get(self, ts):
        """The entries of frame ``ts`` (a tuple of dicts), waited for; None when that frame has no tracks at all."""
        ts = int(ts)
        with self._lock:
            self.counts['read'] += 1
            if ts in self.frames:
                return self.frames[ts]
            if self._settled(ts):
                self.counts['missing'] += 1
                return None
            future = asyncio.get_running_loop().create_future()
            self.waiters.setdefault(ts, []).append(future)
        started = time.monotonic()
        try:
            value = await asyncio.wait_for(asyncio.shield(future), self.wait_s)
        except asyncio.TimeoutError:      # the lane that writes it is gone (given up, switched off): no tracks
            self.counts['timeouts'] += 1
            value = None
        self.counts['waited'] += 1
        self.counts['wait_ms'] += 1000 * (time.monotonic() - started)
        return value

    def who(self, track, ts):
        """``(who, person_id)`` of a track at ``ts`` as the upstream binding knows it now (retroactive bindings
        included), else (``unknown``, None). Readers of the Store resolve it again from the stored bindings."""
        for owner in self.owners:
            bindings = owner.bindings
            state = bindings.tracks.get(track)
            if state is not None and state.get('who') is not None and (state.get('from_ms') or 0) <= ts:
                return bindings.name(state['who']), state['who'] if state['who'] in bindings.names else None
            for item in reversed(list(bindings.closed)):
                if item['track_id'] == track and item['from_ms'] <= ts <= item['to_ms']:
                    return bindings.name(item['who']), item['who'] if item['who'] in bindings.names else None
        return UNKNOWN, None

    def status(self):
        return dict(self.counts, frames=len(self.frames), newest_ms=self.newest, holds=[list(item) for item in self.holds],
                    wait_ms=round(self.counts['wait_ms']))


# ---------------------------------------------------------------- boxes between detections

class FlowBoxes:
    """Each box of the frame before, moved to this frame by the median optical flow of a grid of points in it (median
    flow: points kept only when followed forward and back to within ``FLOW_MAX_FB_PX``; the box scales by the median
    change of distances between them). Deterministic: the same frames give the same boxes in every lane."""

    def __init__(self, width=FLOW_WIDTH, grid=FLOW_GRID, min_points=FLOW_MIN_POINTS, max_fb_px=FLOW_MAX_FB_PX):
        self.width, self.grid, self.min_points, self.max_fb_px = int(width), int(grid), int(min_points), float(max_fb_px)
        self.previous = None
        self.counts = dict(steps=0, followed=0, lost=0)

    def reset(self):
        self.previous = None

    def see(self, image):
        """This frame, scaled and gray (the reference of the next :meth:`move`); returns it."""
        import cv2
        height, width = image.shape[:2]
        scale = min(1., self.width / max(width, 1))
        small = image if scale >= 1 else cv2.resize(image, (max(1, round(width * scale)), max(1, round(height * scale))),
                                                    interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY) if small.ndim == 3 else small
        return gray

    def move(self, previous, current, boxes):
        """``boxes`` (normalized x0, y0, x1, y1) of ``previous`` -> where they are in ``current`` (None for a box that
        cannot be followed)."""
        import cv2
        import numpy as np
        self.counts['steps'] += 1
        height, width = current.shape[:2]
        points, owners = [], []
        for index, (x0, y0, x1, y1) in enumerate(boxes):
            px0, py0, px1, py1 = x0 * width, y0 * height, x1 * width, y1 * height
            mx, my = .1 * (px1 - px0), .1 * (py1 - py0)
            if px1 - px0 < 4 or py1 - py0 < 4:
                continue
            xs = np.linspace(px0 + mx, px1 - mx, self.grid)
            ys = np.linspace(py0 + my, py1 - my, self.grid)
            grid = np.stack(np.meshgrid(xs, ys), -1).reshape(-1, 2)
            points.append(grid)
            owners += [index] * len(grid)
        moved = [None] * len(boxes)
        if not points:
            return moved
        start = np.concatenate(points).astype(np.float32).reshape(-1, 1, 2)
        params = dict(winSize=(15, 15), maxLevel=3, criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 20, .03))
        forward, ok1, _ = cv2.calcOpticalFlowPyrLK(previous, current, start, None, **params)
        back, ok2, _ = cv2.calcOpticalFlowPyrLK(current, previous, forward, None, **params)
        error = np.linalg.norm(start - back, axis=2).reshape(-1)
        good = (ok1.reshape(-1) == 1) & (ok2.reshape(-1) == 1) & (error <= self.max_fb_px)
        owners = np.asarray(owners)
        for index, (x0, y0, x1, y1) in enumerate(boxes):
            mine = np.flatnonzero((owners == index) & good)
            if len(mine) < self.min_points:
                self.counts['lost'] += 1
                continue
            a, b = start[mine, 0], forward[mine, 0]
            dx, dy = np.median(b[:, 0] - a[:, 0]), np.median(b[:, 1] - a[:, 1])
            pairs = np.stack(np.triu_indices(len(mine), 1), -1)
            if len(pairs) > 256:
                pairs = pairs[np.linspace(0, len(pairs) - 1, 256).astype(int)]
            before = np.linalg.norm(a[pairs[:, 0]] - a[pairs[:, 1]], axis=1)
            after = np.linalg.norm(b[pairs[:, 0]] - b[pairs[:, 1]], axis=1)
            usable = before > 1.
            scale = float(np.median(after[usable] / before[usable])) if usable.any() else 1.
            scale = min(1.1, max(.9, scale))
            cx, cy = (x0 + x1) / 2 * width + dx, (y0 + y1) / 2 * height + dy
            half_w, half_h = (x1 - x0) * width * scale / 2, (y1 - y0) * height * scale / 2
            box = (max(0., (cx - half_w) / width), max(0., (cy - half_h) / height),
                   min(1., (cx + half_w) / width), min(1., (cy + half_h) / height))
            if (box[2] - box[0]) * width < 4 or (box[3] - box[1]) * height < 4:
                self.counts['lost'] += 1
                continue
            moved[index] = box
            self.counts['followed'] += 1
        return moved


def head_cost(face, bbox):
    """How well a face (its centre, normalized x, y of the frame) sits where a person box's head would be: None when it
    cannot be that box's (outside its width, or not in its upper part), else the distance from the box's head point
    (its middle, a fifth of the way down its upper part) over the box's size. A face goes to the box it sits best in."""
    x, y, w, h = (float(bbox[key]) for key in ('x', 'y', 'width', 'height'))
    upper = min(h, max(w, .35 * h))
    fx, fy = face
    if not (x - .05 * w <= fx <= x + 1.05 * w and y - .1 * h <= fy <= y + .6 * upper) or w <= 0 or upper <= 0:
        return None
    return abs(fx - (x + w / 2)) / w + abs(fy - (y + .2 * upper)) / upper


def bounded(box, size, bound=FLOW_SIZE_BOUND):
    """A moved box whose width and height stay within ``bound`` of its last detection's ``size`` (about its centre): the
    flow's per-frame scale compounds over the frames between detections (1.1 a frame is 4x in 15 frames), and a box grown
    over a neighbour lost its track at the next detection (lesson 150)."""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    width = min(max(box[2] - box[0], size[0] * bound[0]), size[0] * bound[1])
    height = min(max(box[3] - box[1], size[1] * bound[0]), size[1] * bound[1])
    return (max(0., cx - width / 2), max(0., cy - height / 2), min(1., cx + width / 2), min(1., cy + height / 2))


def continues(new, old, *, overlap=CONTINUE_OVERLAP, vertical=CONTINUE_VERTICAL):
    """Whether a new detection (normalized x0, y0, x1, y1) can be a lost track's person whose box changed shape (arms
    spread: wide, then narrow): the narrower box lies at least ``overlap`` of its width inside the wider one, its centre
    inside it, and their vertical extents overlap at least ``vertical``. The whole box's IoU is not asked (a wide and a
    narrow box of one body overlap little). Returns the cost (centre distance over the narrower width), or None."""
    narrow, wide = (new, old) if new[2] - new[0] <= old[2] - old[0] else (old, new)
    width = narrow[2] - narrow[0]
    if width <= 0:
        return None
    inside = max(0., min(narrow[2], wide[2]) - max(narrow[0], wide[0])) / width
    centre = (narrow[0] + narrow[2]) / 2
    union = max(new[3], old[3]) - min(new[1], old[1])
    shared = max(0., min(new[3], old[3]) - max(new[1], old[1]))
    if inside < overlap or not wide[0] <= centre <= wide[2] or not union or shared / union < vertical:
        return None
    return abs(centre - (wide[0] + wide[2]) / 2) / width


def box_head_region(image, bbox, *, max_px=640, min_px=24):
    """The upper part of a person box, for a face detector that picks the face nearest where the box's head would be
    (``face_detect.pick_upper``): the box's width (5 % more each side) and, from 5 % of the box height above its top, as
    tall as the box is wide (at most the box). (region, its origin and scale in the frame's pixels); None for a box
    smaller than ``min_px``."""
    import cv2
    import numpy as np
    height, width = image.shape[:2]
    x, y, w, h = (float(bbox[key]) for key in ('x', 'y', 'width', 'height'))
    bw, bh = w * width, h * height
    if bw < min_px or bh < min_px:
        return None
    x0, x1 = int(round(x * width - .05 * bw)), int(round((x + w) * width + .05 * bw))
    y0 = int(round(y * height - .05 * bh))
    y1 = int(round(y * height + min(bh, max(bw, .35 * bh))))
    cx0, cy0, cx1, cy1 = max(0, x0), max(0, y0), min(width, x1), min(height, y1)
    if cx1 - cx0 < min_px or cy1 - cy0 < min_px:
        return None
    region = np.zeros((y1 - y0, x1 - x0, 3), image.dtype)
    region[cy0 - y0:cy1 - y0, cx0 - x0:cx1 - x0] = image[cy0:cy1, cx0:cx1]
    side = max(region.shape[:2])
    if side > max_px:
        scale = max_px / side
        region = cv2.resize(region, (max(1, round(region.shape[1] * scale)), max(1, round(region.shape[0] * scale))),
                            interpolation=cv2.INTER_AREA)
    return region, (x0, y0, x1, y1), (width, height)


class _BoxRegion:
    """A face crop of a box region: what the face worker is given, which face it picks (``upper``), and the check that
    the face it found is this box's, not a face another box of the frame holds better (:func:`head_cost`: a person in
    front of someone, or of a poster, never takes their face)."""
    __slots__ = ('image', 'place', 'size', 'bbox', 'others', 'owner')
    pick = 'upper'

    def __init__(self, image, place, size, bbox, others, owner=None):
        self.image, self.place, self.size, self.bbox, self.others, self.owner = image, place, size, bbox, others, owner

    def accept(self, face_box):
        if not face_box:
            return False
        x0, y0, x1, y1 = self.place
        cx = (x0 + (face_box[0] + face_box[2]) / 2 * (x1 - x0)) / self.size[0]
        cy = (y0 + (face_box[1] + face_box[3]) / 2 * (y1 - y0)) / self.size[1]
        mine = head_cost((cx, cy), self.bbox)
        better = [cost for cost in (head_cost((cx, cy), other) for other in self.others) if cost is not None]
        kept = mine is not None and all(mine <= cost for cost in better)
        if self.owner is not None:
            key = 'faces_kept' if kept else 'faces_of_another_box'
            self.owner.counts[key] = self.owner.counts.get(key, 0) + 1
        return kept


# ---------------------------------------------------------------- the module

def _box(bbox):
    return (bbox['x'], bbox['y'], bbox['x'] + bbox['width'], bbox['y'] + bbox['height'])


def _bbox(box):
    x0, y0, x1, y1 = (float(value) for value in box)
    return dict(x=x0, y=y0, width=x1 - x0, height=y1 - y0)


class PersonTracks(PersonBinding):
    """Pipeline module: camera frames in; per frame the tracks (written to :attr:`table`) and ``vision.person_binding``
    records out (who each track is, as :class:`PersonBinding` says, with each track's ``bbox``)."""

    name = 'person_tracks'
    events_by_lane = True
    can_fork = True

    def __init__(self, face=None, body=None, *, detector=None, det_every_ms=500, max_poses=4, adaptive=True,
                 wait_below_ms=300, slow_above_ms=1000, detect_slow_above_ms=2000, catch_up_lead_ms=2500,
                 catch_up_cap_ms=15000, table=None, flow=None, thread=None, **options):
        """``detector``: a client with ``detect(image, ts)`` -> normalized boxes (``RemoteRTMW`` of a ``detector_only``
        worker); None: no person is ever found. ``options``: :class:`PersonBinding`'s. ``adaptive`` (realtime): the
        waits and cadences follow how far behind the lane is (module docstring); ``wait_for_scores`` (post) waits on
        every frame whatever the lag."""
        self.detector, self.det_every_ms, self.max_poses = detector, int(det_every_ms), int(max_poses)
        self.adaptive, self.wait_below_ms = bool(adaptive), int(wait_below_ms)
        self.slow_above_ms, self.detect_slow_above_ms = int(slow_above_ms), int(detect_slow_above_ms)
        self.catch_up_lead_ms, self.catch_up_cap_ms = int(catch_up_lead_ms), int(catch_up_cap_ms)
        self.table = table if table is not None else TrackTable()
        self.flow = flow or FlowBoxes()
        self._upstream = dict(det_every_ms=det_every_ms, max_poses=max_poses, adaptive=adaptive,
                              wait_below_ms=wait_below_ms, slow_above_ms=slow_above_ms,
                              detect_slow_above_ms=detect_slow_above_ms, catch_up_lead_ms=catch_up_lead_ms,
                              catch_up_cap_ms=catch_up_cap_ms)
        self._always_wait = bool(options.get('wait_for_scores', False))
        self._base = None
        self.lane_counts = dict(frames=0, detections=0, waited=0, not_waited=0, slow_scoring=0, slow_detection=0,
                                max_lag_ms=0, busy_ms=0., lag_ms=deque(maxlen=4096), first_ms=None, last_ms=None,
                                jumps=0, detect_ms=0., flow_ms=0., track_ms=0., binding_ms=0., scores_wait_ms=0.)
        self._pipeline, self._owned, self._stream = None, None, None
        self.thread = thread    # a LaneThread: this lane (and its workers) on an event loop of its own
        self._face_confirmed = {}        # person id -> the last frame a face confirmed them (catch_up_from)
        super().__init__(face, body, **options)
        self._base = dict(face_every_ms=self.face_every_ms, body_every_ms=self.body_every_ms,
                          confirm_every_ms=self.confirm_every_ms)
        # the binding's own capability and contract (vision.person_binding: every reader of who stays as it is; a run
        # that falls back to the old path registers the same one); each track entry also carries its box and whether
        # the detector found it on this frame
        if face is not None and getattr(face, 'face_input', 'region') != 'region':
            self.counts['no_face_detector'] = 1     # a face is found in a box only by a face model with a detector
        self.table.owners.append(self)

    # ------------------------------------------------------------------ the Pipeline

    def bind(self, pipeline):
        self._pipeline = pipeline
        super().bind(pipeline)

    def reset(self):
        super().reset()
        from ..tracking import create_tracker
        self.tracker = create_tracker('ocsort')
        self._boxes_now, self._detected_ms, self._gray = [], None, None
        self._sizes, self._last_emitted, self._seen_ids = [], {}, set()
        self.flow.reset()

    def fork(self):
        """A catch-up worker of this lane (the fallback): the same models and registry of persons, a fresh tracker and
        binding state, its own track ids, and the frames it owns (:meth:`owns`) only written to the table."""
        twin = type(self)(self.face, self.body, detector=self.detector, table=self.table,
                          **dict(self._args, wait_for_scores=True), **dict(self._upstream, adaptive=False))
        twin._shares_models, twin._forked, twin.scorer = True, True, self.scorer
        twin.persons, twin.names, twin._ids, twin._values = self.persons, self.names, self._ids, self._values
        twin.bindings.names = self.names
        twin._pipeline = self._pipeline
        twin.thread = self.thread
        return twin

    def snapshot(self):
        """At a cut: nothing to hand over by boxes (owner: overlap is no proof). Who each track is is re-derived by the
        worker from the evidence before the cut (:meth:`catch_up_from`)."""
        return dict(at_ms=self._last_ms)

    def restore(self, state):
        return None

    def owns(self, low, high):
        """(A fork) the frames ``[low, high]`` are its: their tracks go to the table; its pre-roll is evidence only."""
        self._owned = (int(low), int(high))
        self._stream = f'l2.{low}'

    def skipped(self, start_ms, end_ms):
        """(The live lane) it jumps over ``[start_ms, end_ms]``: a catch-up worker writes those frames' tracks; this
        lane starts its boxes again at the next frame (they were of a frame long ago)."""
        self.table.hold(start_ms, end_ms)
        self._boxes_now, self._detected_ms, self._gray = [], None, None
        self.flow.reset()
        self.lane_counts['jumps'] += 1

    def caught_up(self, start_ms, end_ms):
        self.table.release(start_ms, end_ms)

    def catch_up_from(self, start_ms):
        """Where the catch-up of a cut at ``start_ms`` starts (the owner's rule): ``catch_up_lead_ms`` before the last
        frame before the cut on which an enrolled person (named: a person reference) was confirmed by face; of several,
        the earliest such frame; never before ``start_ms - catch_up_cap_ms``; nobody confirmed in that window: the
        cap."""
        floor = start_ms - self.catch_up_cap_ms
        named = [person.key for person in self.persons if person.name]
        seen = [self._face_confirmed.get(key) for key in named]
        seen = [at for at in seen if at is not None and floor <= at <= start_ms]
        if not seen or len(seen) < len(named):
            return floor
        return max(floor, min(seen) - self.catch_up_lead_ms)

    # ------------------------------------------------------------------ crops

    def _crops(self, pose, image, face, body):
        found = [None, None]
        if face and self.face is not None and pose.get('bbox') and getattr(self.face, 'face_input', 'region') == 'region':
            others = [item['bbox'] for item in getattr(self, '_frame_poses', ()) if item is not pose and item.get('bbox')]
            region = box_head_region(image, pose['bbox'])
            found[0] = None if region is None else _BoxRegion(*region, pose['bbox'], others, self)
        if body and self.body is not None and pose.get('bbox'):
            from .person_match import body_crop
            found[1] = body_crop(image, pose['bbox'])
        return found

    def _assign(self, candidates, ts, events):
        super()._assign(candidates, ts, events)
        for track, (_, scores) in candidates.items():      # a face of this frame confirmed who the track is
            person = self.bindings.who(track)
            face = scores.get('new_face') or {}
            if person is not None and (face.get(person) or -1.) >= self.face_threshold:
                self._face_confirmed[person] = max(self._face_confirmed.get(person, -1), scores.get('face_seen_ms', ts))

    # ------------------------------------------------------------------ frames

    def _lag(self, frame):
        pipeline, sensor = self._pipeline, frame.sensor
        entry = pipeline.inputs.get(getattr(sensor, 'sensor_id', None)) if pipeline is not None else None
        newest = entry.get('last_ms') if entry else None
        return None if newest is None else max(0, newest - frame.timestamp_ms)

    def _policy(self, frame):
        """(wait for scores, slow scoring, slow detection) for this frame, from how far behind the lane is."""
        lag = self._lag(frame) if self.adaptive and not getattr(self, '_forked', False) else None
        if lag is not None:
            self.lane_counts['lag_ms'].append(lag)
            self.lane_counts['max_lag_ms'] = max(self.lane_counts['max_lag_ms'], lag)
        if self._always_wait or lag is None:
            return self._always_wait or getattr(self, '_forked', False), False, False
        return lag < self.wait_below_ms, lag >= self.slow_above_ms, lag >= self.detect_slow_above_ms

    def _pace(self, slow):
        factor = 2 if slow else 1
        self.face_every_ms = self._base['face_every_ms'] * factor
        self.body_every_ms = self._base['body_every_ms'] * factor
        self.confirm_every_ms = self._base['confirm_every_ms'] * factor

    async def _find(self, image, ts, slow_detection):
        """This frame's boxes (normalized x0, y0, x1, y1) and whether the detector found them."""
        every = self.det_every_ms * (2 if slow_detection else 1)
        gray = self.flow.see(image)
        previous, self._gray = self._gray, gray
        due = not self._boxes_now or self._detected_ms is None or not every or ts - self._detected_ms >= every \
            or ts < self._detected_ms or previous is None
        if due:
            started = time.monotonic()
            found = await self.detector.detect(image, ts) if self.detector is not None else []
            self.lane_counts['detect_ms'] += 1000 * (time.monotonic() - started)
            self._detected_ms = ts
            self.lane_counts['detections'] += 1
            boxes = [tuple(float(value) for value in box) for box in found][:self.max_poses]
            self._boxes_now = boxes
            self._sizes = [(box[2] - box[0], box[3] - box[1]) for box in boxes]
            return boxes, True
        started = time.monotonic()
        moved, sizes = [], []
        for box, size in zip(self.flow.move(previous, gray, self._boxes_now), self._sizes):
            if box is not None:
                moved.append(bounded(box, size))
                sizes.append(size)
        self.lane_counts['flow_ms'] += 1000 * (time.monotonic() - started)
        self._boxes_now, self._sizes = moved, sizes
        return moved, False

    async def _associate(self, boxes, ts, subject, image=None, detected=False):
        """Track ids of this frame's boxes (OC-SORT, as pose.associate): a box the tracker is unsure of has none. On a
        detection frame a new id for a box that continues a track lost on this very frame (its shape changed:
        :func:`continues`, one to one, unambiguous, and the appearance not against it) takes that track's id instead."""
        stream = f'{subject}:body' + (f':{self._stream}' if self._stream else '')
        normalized = [_bbox(box) for box in boxes]
        tracks = self.tracker.update(normalized, ts, stream_id=stream)
        if detected and self._last_emitted:
            tracks = await self._continue_shapes(tracks, stream, image)
        visible = {track['track_id']: _box(track['bbox']) for track in tracks if track['visible']}
        self._seen_ids |= set(visible)
        self._last_emitted = visible
        found = []
        for box, bbox in zip(boxes, normalized):
            candidates = [track for track in tracks if track['visible'] and track['bbox'] == bbox]
            unique = sum(other == bbox for other in normalized) == 1
            track = candidates[0] if unique and len(candidates) == 1 and \
                candidates[0]['association_quality'] != 'uncertain' else None
            found.append((track['track_id'] if track else None, box, bbox))
        return found

    async def process(self, frame):
        """One camera frame: its boxes and track ids (written to the table), then who each track is."""
        if frame.modality != 'video' or not hasattr(frame.data, 'shape'):
            return None
        if self.thread is not None and not self.thread.here():
            return await self.thread.run(self.process(frame))
        try:
            return await self._process(frame)
        except Exception:
            if not getattr(self, '_forked', False) and frame.timestamp_ms not in self.table.frames:
                self.table.failed(frame.timestamp_ms)
            raise

    async def _process(self, frame):
        started = time.monotonic()
        ts, image = frame.timestamp_ms, frame.data
        counts = self.lane_counts
        counts['frames'] += 1
        counts['first_ms'] = ts if counts['first_ms'] is None else min(counts['first_ms'], ts)
        counts['last_ms'] = ts if counts['last_ms'] is None else max(counts['last_ms'], ts)
        wait, slow_scoring, slow_detection = self._policy(frame)
        counts['waited' if wait else 'not_waited'] += 1
        counts['slow_scoring'] += slow_scoring
        counts['slow_detection'] += slow_detection
        self._pace(slow_scoring)
        self.wait_for_scores = wait
        if self._cuts is not None:      # every camera frame: a 32 x 18 thumbnail (scene_cut.py)
            cut = self._cuts.feed(ts, image)
            if cut is not None:
                self._pending_cuts.append(cut)
        boxes, detected = await self._find(image, ts, slow_detection)
        started = time.monotonic()
        tracked = await self._associate(boxes, ts, frame.subject_id, image, detected)
        counts['track_ms'] += 1000 * (time.monotonic() - started)
        poses = [dict(frame_pose_index=index, bbox=bbox, keypoint_set='box', landmarks=[], track_id=track,
                      image_width=int(image.shape[1]), image_height=int(image.shape[0]))
                 for index, (track, _, bbox) in enumerate(tracked)]
        mine = self._owned is None or self._owned[0] <= ts <= self._owned[1]
        if mine:
            self.table.put(ts, [dict(track_id=track, box=tuple(round(float(value), 6) for value in box), detected=detected)
                                for track, box, _ in tracked], live=not getattr(self, '_forked', False))
        self._frame_poses = poses       # a face another box holds better is not this track's (_BoxRegion)
        started = time.monotonic()
        value = await self._frame(ts, poses, image)
        counts['binding_ms'] += 1000 * (time.monotonic() - started)
        boxes_of = {track: bbox for track, _, bbox in tracked if track}
        for entry in value.get('tracks') or ():
            if entry.get('track_id') in boxes_of:
                entry['bbox'] = {key: round(number, 5) for key, number in boxes_of[entry['track_id']].items()}
                entry['detected'] = detected
        counts['busy_ms'] += 1000 * (time.monotonic() - started)
        return value

    async def _continue_shapes(self, tracks, stream, image):
        """Renames a new OC-SORT track to the lost track its box continues (see :meth:`_associate`)."""
        visible = {track['track_id']: _box(track['bbox']) for track in tracks if track['visible']}
        new = [key for key in visible if key not in self._seen_ids]
        lost = [key for key in self._last_emitted if key not in visible]
        pairs = [(cost, fresh, old) for fresh in new for old in lost
                 if (cost := continues(visible[fresh], self._last_emitted[old])) is not None]
        renames = {}
        for cost, fresh, old in sorted(pairs):
            rivals = [item for item in pairs if (item[1] == fresh) != (item[2] == old)]
            if fresh in renames or old in renames.values() or len(rivals):
                if rivals:
                    self.counts['shape_ambiguous'] = self.counts.get('shape_ambiguous', 0) + 1
                continue
            if not await self._looks_alike(old, visible[fresh], image):
                self.counts['shape_appearance_differs'] = self.counts.get('shape_appearance_differs', 0) + 1
                continue
            renames[fresh] = old
        if not renames:
            return tracks
        state = self.tracker._streams.get(stream) or {}
        for fresh, old in renames.items():
            moved = (state.get('tracks') or {}).pop(fresh, None)
            if moved is not None:
                state['tracks'].pop(old, None)
                moved.track_id = old
                state['tracks'][old] = moved
            self.counts['shape_continuations'] = self.counts.get('shape_continuations', 0) + 1
        return [dict(track, track_id=renames.get(track['track_id'], track['track_id'])) for track in tracks
                if track['track_id'] not in renames.values() or track['track_id'] in visible]

    async def _looks_alike(self, old, box, image):
        """The new box's whole-body appearance against the lost track's recent look (``_watch_look``): not clearly
        someone else (at least ``switch_threshold``). No look kept, or no body model: geometry decides."""
        look = (self._scores.get(old) or {}).get('look')
        if not look or self.body is None or image is None:
            return True
        from .person_match import body_crop
        from .speaker_verify import centroid, cosine, embed
        crop = body_crop(image, _bbox(box))
        if crop is None:
            return True
        try:
            embedding = await embed(self.body, crop)
        except ValueError:
            return True
        return cosine(embedding, centroid(look)) >= self.switch_threshold

    async def collect(self, seconds, *, every_ms=200):
        if self.thread is not None and not self.thread.here():
            return await self.thread.run(self.collect(seconds, every_ms=every_ms))
        return await super().collect(seconds, every_ms=every_ms)

    async def close(self):
        """The face and body models (the binding's), the detector, and the lane's own thread."""
        if getattr(self, '_shares_models', False):
            return
        thread, self.thread = self.thread, None
        try:
            if thread is not None and not thread.closed:
                await thread.run(self._close_models())
            else:
                await self._close_models()
        finally:
            if thread is not None:
                thread.stop()

    async def _close_models(self):
        await PersonBinding.close(self)
        close = getattr(self.detector, 'close', None)
        try:
            value = close() if callable(close) else None
            if hasattr(value, '__await__'):
                await value
        except RuntimeError:
            pass

    def _track(self, pose, ts, index):
        # track ids are this lane's own (a fork's stream is named apart, l2.<ms>): never renamed
        return pose.get('track_id') or f'frame:{ts}:{index}'

    def finish(self):
        if not getattr(self, '_forked', False):
            self.table.end()
        return super().finish()

    def status(self):
        counts = dict(self.lane_counts)
        lags = sorted(counts.pop('lag_ms'))
        span = (counts['last_ms'] - counts['first_ms']) if counts['first_ms'] is not None else 0
        for key in ('detect_ms', 'flow_ms', 'track_ms', 'binding_ms', 'scores_wait_ms'):
            counts[key] = round(counts[key])
        counts.update(busy_ms=round(counts['busy_ms']),
                      busy_per_frame_ms=round(counts['busy_ms'] / counts['frames'], 2) if counts['frames'] else None,
                      real_time_factor=round(counts['busy_ms'] / span, 3) if span else None,
                      lag_ms=dict(p50=lags[len(lags) // 2], p95=lags[min(len(lags) - 1, int(.95 * len(lags)))],
                                  max=lags[-1]) if lags else None)
        counts['own_thread'] = self.thread is not None
        return dict(super().status(), upstream=counts, flow=dict(self.flow.counts), table=self.table.status(),
                    policy=dict(self._upstream, face_every_ms=self._base['face_every_ms'] if self._base else None))


__all__ = ['CAPABILITY', 'FlowBoxes', 'PersonTracks', 'TrackTable', 'bounded', 'box_head_region', 'continues', 'head_cost']
