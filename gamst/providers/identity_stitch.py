"""Who did it, across lanes: one person-continuity chain over the L1 lane and its L2 forks (realtime only).

In realtime a pose lane that falls behind hands its waiting frames to L2 forks (:mod:`gamst.pipeline`). Every lane builds
its own tracks and its own person binding (:mod:`.person_binding`), so a face that confirms a person in one lane could not
reach the frames of another lane: the action was counted, but its who stayed ``unknown`` (measured on 맨까송: realtime
matched 4 of 감스트's punches, post 9; every miss was within 2.5 s of an L1/L2 boundary,
docs/measurements/realtime-post-gap-2026-11-28.md). The handover at the cut and ``by: l2`` reach back cover the one track
on either side of one cut; this module joins the pieces of every lane into chains and carries a person along them.

**Links.** The boundary frames of an L2 interval are processed by two lanes: its pre-roll (frames the live lane had
processed before the cut) and its tail (frames the live lane processes after its jump). The live lane keeps its poses of
those frames (box and the first 17 joints, :meth:`IdentityStitch.observe` / :meth:`IdentityStitch.window`: a few seconds
before the cut, and the interval's own frames until its fork is done); the fork compares its poses of the same frame
with them (:meth:`IdentityStitch.compare`). Two poses of one frame are the same detection when their boxes overlap at least
``iou`` and the joints both see agree within ``joints`` x the box height (median; :func:`same_pose`). A frame gives a vote
only to a pair that is the one match of both poses (two people crossing, whose boxes overlap, give no vote when either
pose matches both). Tracks are linked when at least ``min_frames`` frames of one scene voted for them and neither track
has a rival partner with more than half as many votes.

**Chains.** A piece is a track within one scene: scene cuts of any lane split every track (a cut is never crossed). Linked
pieces form a chain (union-find).

**Propagation.** A person confirmed by face on any piece of a chain (``person.bound`` ``by: face`` or ``scene_cut``) is
carried along the links, backward and forward in time, to the pieces nobody holds. It never enters, and so never passes,
a piece whose own face said it is not that person (a face score below ``face_reject``: the safety of ``reach_back``) nor a
piece bound to someone else; a piece reached by two persons gets neither. One person is on one track at a time in each
lane: what a piece gets leaves out the times the person is bound to another track of the same lane, or to a track of
another lane outside the chain (the same moment seen by two lanes is the chain's own).

**Output.** Each stretch is a closed binding learned late (``person.bound`` with ``until_ms``, ``by: stitch``,
``stitched_from``: a track the face confirmed), committed with the lane that decided it; it ranks below every binding a
lane made itself (:func:`.person_binding.intervals_of`). A stretch that reaches the newest frame of a track a running lane
still follows is also handed to that lane: it binds the track at its next frame (``by: stitch``), so what it counts from
then on is that person at once. The Pipeline then revises the who of the events already stored on those tracks
(``event.revision``, ``reason: identity_stitch``; :meth:`gamst.pipeline.Pipeline._revise_who`): a late correction that
keeps the original event. A run without L2 forks (post) has no boundary frames: nothing is linked or changed.
"""
from __future__ import annotations

import math
from bisect import bisect_right, insort
from collections import deque

from .person_match import box_iou

LIVE = 'L1'
STITCH = 'stitch'
FACE_BY = ('face', 'scene_cut')     # bindings a face decided (scene_cut: the face confirmed the person after the cut)
JOINTS = 17                         # the body joints compared (the first 17 of every keypoint set used here)
ACTIVE_MS = 1000                    # a track its lane saw this recently is still followed there: the lane binds it
WITHDRAWN = ('face_contradicts', 'track_switch', 'another_person')  # a release that says the person was not there
RIVAL_MS = 500                      # votes this close belong to one boundary: two partners there are rivals


def lane_of(track):
    """The lane of a track name: an L2 fork names its tracks ``<track>@<first frame ms>``; the live lane's have no ``@``."""
    return track.rpartition('@')[2] if isinstance(track, str) and '@' in track else LIVE


def compact(pose):
    """``(box, joints)`` of a pose: what two lanes' poses of one frame are compared by."""
    marks = pose.get('landmarks') or []
    seen = lambda point: min(point.get('visibility', 1.), point.get('presence', 1.))
    return dict(pose['bbox']), tuple((float(point.get('x', 0.)), float(point.get('y', 0.)), float(seen(point)))
                                     for point in marks[:JOINTS] if isinstance(point, dict))


def same_pose(a, b, *, iou=.5, joints=.05, min_joints=5, min_visibility=.5, box_only_iou=.8):
    """Whether two compact poses of one frame (one from each lane) are the same detection: boxes overlap at least
    ``iou`` and the joints both see lie within ``joints`` x the box height (median); with fewer than ``min_joints`` seen by
    both, the boxes must overlap at least ``box_only_iou``."""
    overlap = box_iou(a[0], b[0])
    if overlap < iou:
        return False
    gaps = sorted(math.dist(p[:2], q[:2]) for p, q in zip(a[1], b[1]) if p[2] >= min_visibility and q[2] >= min_visibility)
    if len(gaps) < min_joints:
        return overlap >= box_only_iou
    height = max(a[0].get('height', 0.), b[0].get('height', 0.), 1e-6)
    return gaps[len(gaps) // 2] / height <= joints


def _minus(pieces, spans):
    """``pieces`` ([(lo, hi)], ms, inclusive) without ``spans``."""
    for low, high in spans:
        kept = []
        for a, b in pieces:
            if high < a or low > b:
                kept.append((a, b))
                continue
            if a < low:
                kept.append((a, low - 1))
            if b > high:
                kept.append((high + 1, b))
        pieces = kept
    return pieces


class _Find:
    def __init__(self):
        self.parent = {}

    def find(self, node):
        self.parent.setdefault(node, node)
        while self.parent[node] != node:
            self.parent[node] = self.parent[self.parent[node]]
            node = self.parent[node]
        return node

    def union(self, a, b):
        self.parent[self.find(a)] = self.find(b)


class IdentityStitch:
    """Shared by a :class:`.person_binding.PersonBinding` and every L2 fork of it (one per run)."""

    def __init__(self, *, iou=.5, joints=.05, min_frames=2, face_reject=.15, ring_ms=3000, max_windows=512,
                 every_ms=250, names=None):
        self.iou, self.joints, self.min_frames, self.face_reject = float(iou), float(joints), int(min_frames), float(face_reject)
        self.ring_ms, self.max_windows = int(ring_ms), int(max_windows)
        self.every_ms = int(every_ms)     # a lane decides at most this often (capture time) unless a face or a cut came
        self.names = {} if names is None else names      # person id -> name (None: not named), the run's registry
        self.clear()

    def clear(self):
        self.ring = deque()        # the live lane's last frames: (ts, {track: compact pose})
        self.windows = {}          # L2 interval -> {low, high, frames: {ts: {track: compact pose}}}
        self.spans = {}            # track -> [first ms, last ms] seen (any lane)
        self.events = {}           # track -> its binding events (any lane), in order
        self.cuts = []             # scene cuts of every lane (sorted)
        self.confirmed = {}        # track -> [(ms, person)] bound by a face
        self.against = {}          # track -> {person: [ms]} faces below face_reject
        self.votes = {}            # (live track, fork track) -> [ms of frames that voted]
        self.running, self.newest, self.requests = {}, {}, {}   # lane -> module / newest frame / bindings to make
        self.given = []            # stitched stretches given: (track, person, lo, hi)
        self.dirty, self._cache, self._linked = False, {}, set()
        self.urgent, self._decided = False, {}     # urgent: a face or a cut changed what a chain says
        self.counts = dict(compared_frames=0, votes=0, contested=0, links=0, stitched=0, requested=0, blocked=0,
                           ambiguous=0)

    # ------------------------------------------------------------------ what the lanes see

    def lane(self, name, module, ts):
        """A lane is running and has processed up to ``ts``; ``module`` binds what is requested of it."""
        self.running[name] = module
        self.newest[name] = ts if self.newest.get(name) is None else max(self.newest[name], ts)

    def done(self, name=None, window=None):
        """A fork finished: its lane takes no requests and its interval's live frames are let go."""
        if name is not None:
            self.running.pop(name, None)
            self.requests.pop(name, None)
        if window is not None:
            self.windows.pop(window, None)

    def _seen(self, ts, poses):
        for track in poses:
            span = self.spans.setdefault(track, [ts, ts])
            span[0], span[1] = min(span[0], ts), max(span[1], ts)

    def observe(self, ts, poses):
        """The live lane's poses of one frame (``{track: pose}``, the poses that have a box)."""
        found = {track: compact(pose) for track, pose in poses.items() if pose.get('bbox')}
        self._seen(ts, found)
        self.ring.append((ts, found))
        while self.ring and ts - self.ring[0][0] > self.ring_ms:
            self.ring.popleft()
        for window in self.windows.values():
            if window['low'] <= ts <= window['high']:
                window['frames'][ts] = found

    def window(self, key, low, high):
        """An L2 interval was cut: its fork will process ``low..high`` (pre-roll to tail); the live lane's poses of those
        frames are kept until the fork is done (the ones it had already, and those it processes from now on)."""
        self.windows[key] = dict(low=low, high=high, frames={ts: found for ts, found in self.ring if low <= ts <= high})
        while len(self.windows) > self.max_windows:     # a fork that never finished: its oldest interval goes
            self.windows.pop(next(iter(self.windows)))

    def compare(self, key, ts, poses):
        """A fork's poses of one frame: votes for the live tracks they are the same detection as (one to one)."""
        found = {track: compact(pose) for track, pose in poses.items() if pose.get('bbox')}
        self._seen(ts, found)
        live = (self.windows.get(key) or {}).get('frames', {}).get(ts)
        if not live or not found:
            return
        self.counts['compared_frames'] += 1
        mine = {track: [other for other, pose in live.items()
                        if same_pose(found[track], pose, iou=self.iou, joints=self.joints)] for track in found}
        theirs = {}
        for track, others in mine.items():
            for other in others:
                theirs.setdefault(other, []).append(track)
        for track, others in mine.items():
            if len(others) == 1 and len(theirs[others[0]]) == 1:
                self.votes.setdefault((others[0], track), []).append(ts)
                self._linked.update((others[0], track))
                self.counts['votes'] += 1
                self.dirty = True
            elif len(others) > 1 or any(len(theirs[other]) > 1 for other in others):
                self.counts['contested'] += 1

    def learn(self, events):
        """A lane's ``vision.person_binding`` events (its own, and stitched ones)."""
        for item in events:
            if not isinstance(item, dict):
                continue
            kind = item.get('event')
            if kind == 'scene.cut' and type(item.get('start_ms')) in (int, float):
                if not any(abs(cut - item['start_ms']) <= 1 for cut in self.cuts):
                    insort(self.cuts, item['start_ms'])
                    self.dirty, self.urgent, self._cache = True, True, {}
                continue
            track = item.get('track_id')
            if not isinstance(track, str) or kind not in ('person.bound', 'person.unbound', 'track.split'):
                continue
            self.events.setdefault(track, []).append(item)
            self._cache.pop(track, None)
            if kind == 'person.bound' and item.get('by') in FACE_BY:
                self.confirmed.setdefault(track, []).append((item['end_ms'], self._person(item)))
                self.dirty = self.urgent = True

    def face(self, track, ts, scores):
        """A face of ``track`` at ``ts`` scored ``{person: score}``: below ``face_reject`` it says not that person."""
        for person, value in (scores or {}).items():
            if value is not None and value < self.face_reject:
                times = self.against.setdefault(track, {}).setdefault(person, [])
                times.append(ts)
                del times[:-64]
                self.dirty = self.dirty or track in self._linked

    def take(self, lane):
        """The bindings requested of a lane: ``[(track, person, from track)]``."""
        return self.requests.pop(lane, [])

    # ------------------------------------------------------------------ chains

    @staticmethod
    def _person(item):
        return item.get('person_id') or item.get('who')

    def _scene(self, ts):
        return bisect_right(self.cuts, ts)

    def _scene_span(self, index):
        return (self.cuts[index - 1] if index else -math.inf), (self.cuts[index] - 1 if index < len(self.cuts) else math.inf)

    def _links(self):
        """Accepted links ``[(node, node, first ms, last ms)]`` (a node is ``(track, scene)``; the ms are of the frames that
        voted): at least ``min_frames`` votes, and no rival partner of either track at the same boundary (votes within
        ``RIVAL_MS``) with more than half as many."""
        times = {}
        for (live, fork), seen in self.votes.items():
            for ts in seen:
                scene = self._scene(ts)
                times.setdefault(((live, scene), (fork, scene)), []).append(ts)
        partners = {}
        for edge, seen in times.items():
            for node in edge:
                partners.setdefault(node, []).append((edge, min(seen), max(seen), len(seen)))
        links = []
        for (a, b), seen in times.items():
            if len(seen) < self.min_frames:
                continue
            low, high = min(seen) - RIVAL_MS, max(seen) + RIVAL_MS
            if any(edge != (a, b) and first <= high and last >= low and count * 2 > len(seen)
                   for node in (a, b) for edge, first, last, count in partners[node]):
                continue
            links.append((a, b, min(seen), max(seen)))
        return links

    def _bound(self, track):
        """``[(lo, hi, person)]`` of a track's bindings (any lane, stitched ones too), ``hi`` inf while open."""
        from .person_binding import intervals_of
        if track in self._cache:
            return self._cache[track]
        events = self.events.get(track) or ()
        if not events:
            return []
        cuts = [dict(event='scene.cut', start_ms=cut) for cut in self.cuts]
        names = intervals_of([*events, *cuts], key='who').get(track, [])
        ids = intervals_of([*events, *cuts], key='person_id').get(track, [])
        found = [(low, math.inf if high is None else high, person or name)
                 for (low, high, person), (_, _, name) in zip(ids, names) if high is None or high >= low]
        self._cache[track] = found
        return found

    def _node(self, node):
        track, scene = node
        if track not in self.spans:
            return None
        low, high = self._scene_span(scene)
        first, last = self.spans[track]
        low, high = max(low, first), min(high, last)
        if high < low:
            return None
        inside = lambda ts: low <= ts <= high
        events = self.events.get(track) or ()
        return dict(track=track, lane=lane_of(track), low=low, high=high,
                    bound=[(max(a, low), min(b, high), person) for a, b, person in self._bound(track) if b >= low and a <= high],
                    splits=[event['start_ms'] for event in events if event.get('event') == 'track.split'
                            and type(event.get('start_ms')) in (int, float) and inside(event['start_ms'])],
                    withdrawn=[(self._person(event), event['end_ms']) for event in events
                               if event.get('event') == 'person.unbound' and event.get('reason') in WITHDRAWN
                               and type(event.get('end_ms')) in (int, float) and inside(event['end_ms'])],
                    # decided at a frame of this scene (a face is decided a few frames after its crop: maybe after the
                    # piece's last frame)
                    confirmed=[(ts, person) for ts, person in self.confirmed.get(track) or () if self._scene(ts) == scene],
                    against={person: [ts for ts in times if inside(ts)]
                             for person, times in (self.against.get(track) or {}).items()})

    @staticmethod
    def _walls(item, person):
        """Times ``person`` cannot be carried over within a piece: a face of it that said not them (outside the lane's
        own binding of them: inside it, the lane kept them over that doubt), a binding to someone else, a split of the
        track, the end of a binding of them that their own lane withdrew."""
        mine = [(a, b) for a, b, who in item['bound'] if who == person]
        walls = [(ts, ts) for ts in item['against'].get(person) or () if not any(a <= ts <= b for a, b in mine)]
        walls += [(a, b) for a, b, who in item['bound'] if who != person]
        walls += [(ts, ts) for ts in item['splits']]
        walls += [(end + 1, end + 1) for who, end in item['withdrawn'] if who == person]
        return walls

    def _reach(self, item, person, a, b):
        """The stretch of a piece ``person`` reaches from an entry ``[a, b]`` (a link's frames, a face's decision), or
        None when a wall lies inside the entry."""
        walls = self._walls(item, person)
        if any(low <= b and high >= a for low, high in walls):
            return None
        low = max([high for _, high in walls if high < a], default=item['low'] - 1) + 1
        high = min([low_ for low_, _ in walls if low_ > b], default=item['high'] + 1) - 1
        low, high = max(low, item['low']), min(high, item['high'])
        return (low, high) if low <= high else None

    def decide(self, lane, ts):
        """Carry every face-confirmed person along its chains (module docstring). Returns the closed bindings this
        lane commits now; bindings for tracks a running lane still follows are queued for it (:meth:`take`)."""
        if not self.dirty or not self.urgent and ts - self._decided.get(lane, -math.inf) < self.every_ms:
            return []
        self.dirty = self.urgent = False
        self._decided[lane] = ts
        links = self._links()
        self.counts['links'] = len(links)
        if not links:
            return []
        find, edges = _Find(), {}
        for a, b, first, last in links:
            find.union(a, b)
            edges.setdefault(a, []).append((b, first, last))
            edges.setdefault(b, []).append((a, first, last))
        groups = {}
        for node in edges:
            groups.setdefault(find.find(node), []).append(node)
        found, bound = [], {}
        for track in self.events:       # every person's bindings: (track, from, to)
            for a, b, who in self._bound(track):
                bound.setdefault(who, []).append((track, a, b))
        for nodes in groups.values():
            info = {node: self._node(node) for node in nodes}
            info = {node: item for node, item in info.items() if item is not None}
            reach = {}      # person -> {node: [stretches]}
            for person in sorted({person for item in info.values() for _, person in item['confirmed']}, key=str):
                stretches, queue = {}, deque((node, at, at) for node, item in info.items()
                                             for at, who in item['confirmed'] if who == person)
                sources = {node for node, _, _ in queue}
                while queue:
                    node, a, b = queue.popleft()
                    if any(low <= a and b <= high for low, high in stretches.get(node, ())):
                        continue
                    got = self._reach(info[node], person, a, b)
                    if got is None:
                        self.counts['blocked'] += 1      # its own face or binding says someone else: not past it
                        continue
                    stretches.setdefault(node, []).append(got)
                    for other, first, last in edges.get(node, ()):
                        if other in info and got[0] <= first and last <= got[1]:
                            queue.append((other, first, last))
                reach[person] = (stretches, sources)
            for person, (stretches, sources) in reach.items():
                chain = {info[node]['track'] for node in stretches}
                source = info[min(sources, key=str)]['track']
                for node, spans in stretches.items():
                    # a stretch two persons reach is neither's
                    rivals = [span for other, (theirs, _) in reach.items() if other != person
                              for span in theirs.get(node, ())]
                    kept = _minus(spans, rivals)
                    if len(kept) != len(spans) or kept != spans:
                        self.counts['ambiguous'] += 1
                    found += self._give(info[node], person, kept, chain, source, lane, ts, bound)
        self.learn(found)
        return found

    def _give(self, item, person, spans, chain, source, lane, ts, bound):
        """What of ``spans`` of one piece ``person`` gets: where nobody is bound to it and the person is on no other
        track then (of this lane, or of another lane outside the chain: the same moment seen by two lanes is the
        chain's own). ``bound``: ``{person: [(track, from, to)]}`` of every binding (stitched ones too)."""
        track, piece_lane = item['track'], item['lane']
        pieces = _minus(list(spans), [(a, b) for a, b, _ in item['bound']])
        if not pieces:
            return []
        other = lambda name: name != track and (lane_of(name) == piece_lane or name not in chain)
        busy = [(a, b) for name, a, b in bound.get(person, ()) if other(name)]
        pieces = [(a, b) for a, b in _minus(pieces, busy) if b >= a]
        found = []
        name = (self.names.get(person) or 'unknown') if person in self.names else person
        for low, high in pieces:
            self.given.append((track, person, low, high))
            bound.setdefault(person, []).append((track, low, high))     # one person, one track: also within this pass
            self.counts['stitched'] += 1
            found.append(dict(event='person.bound', track_id=track, who=name,
                              **({'person_id': person} if person in self.names else {}),
                              start_ms=int(low), end_ms=int(ts), until_ms=int(high), by=STITCH, retroactive=True,
                              stitched_from=source, lane=piece_lane))
            module = self.running.get(piece_lane)
            newest = self.newest.get(piece_lane)
            if module is not None and newest is not None and high == self.spans[track][1] and newest - high <= ACTIVE_MS:
                self.requests.setdefault(piece_lane, []).append((track, person, source))
                self.counts['requested'] += 1
        return found

    def status(self):
        return dict(self.counts, windows=len(self.windows), cuts=len(self.cuts), given=len(self.given))
