"""Who did it across realtime lanes (gamst.providers.identity_stitch): chains of track pieces over L1 and its L2 forks,
a person carried along them, never across a cut or past a contradicting face, and the stored events' who revised late
(event.revision, reason identity_stitch). Stand-ins only: synthetic poses, a Store in memory."""
import unittest

from gamst import CapabilitySpec, Gamst, OutputField
from gamst.capabilities import SensorMetadata
from gamst.counting import count_events, event_rows
from gamst.pipeline import Pipeline, _Context
from gamst.plugins import InputFrame
from gamst.providers.identity_stitch import IdentityStitch, same_pose
from gamst.providers.person_binding import intervals_of, resolve
from gamst.schema import timestamp

try:
    import numpy as np
    import cv2  # noqa: F401
    HAS_CV = True
except ImportError:
    HAS_CV = False


def pose(x, *, spread=.05, height=.6, y=.2):
    """A pose at ``x``: a box and 17 joints whose layout is set by ``spread`` (two people differ in it)."""
    joints = [dict(x=x + spread * ((index % 5) - 2), y=y + height * index / 17, visibility=1.) for index in range(17)]
    return dict(bbox=dict(x=x - .1, y=y, width=.2, height=height), landmarks=joints)


P, Q = 'P1', 'P2'


def stitcher():
    return IdentityStitch(face_reject=.15, names={P: '감스트', Q: None})


def bound(track, person, at, by='face', start=None):
    return dict(event='person.bound', track_id=track, who='감스트' if person == P else 'unknown', person_id=person,
                start_ms=at if start is None else start, end_ms=at, by=by)


def chain(stitch, *, cut=None, against=None):
    """L1 track A (1000-1400) -> fork 1's track f1 (1300-2400: its pre-roll shares 1300-1400 with A, its tail shares
    2300-2400 with L1's track B after the jump) -> B (2300-3500) -> fork 2's track f2 (3300-...: its pre-roll shares
    3300-3400 with B), where a face confirms P at 3600. Only fork 2 ever sees P's face."""
    for ts in range(1000, 1401, 50):
        stitch.observe(ts, {'A': pose(.7)})
    stitch.window(1, 1300, 2400)
    for ts in range(1300, 1401, 50):
        stitch.compare(1, ts, {'f1@1300': pose(.7)})
    for ts in range(2300, 2401, 50):
        stitch.observe(ts, {'B': pose(.7)})
    for ts in range(2300, 2401, 50):
        stitch.compare(1, ts, {'f1@1300': pose(.7)})
    if against is not None:
        stitch.face(against, 1350 if against == 'f1@1300' else 2350, {P: .01})
    stitch.done('1300', 1)
    if cut is not None:
        stitch.learn([dict(event='scene.cut', start_ms=cut, end_ms=cut + 500)])
    for ts in range(2450, 3501, 50):
        stitch.observe(ts, {'B': pose(.7)})
    stitch.window(2, 3300, 4400)
    for ts in range(3300, 3401, 50):
        stitch.compare(2, ts, {'f2@3300': pose(.7)})
    stitch.learn([bound('f2@3300', P, 3600, start=3300)])
    return stitch.decide('3300', 3600)


def given(found):
    return {(item['track_id'], item['start_ms'], item['until_ms'], item['who']) for item in found}


class LinkTest(unittest.TestCase):
    def test_the_same_detection_in_two_lanes_and_two_people_whose_boxes_overlap(self):
        self.assertTrue(same_pose(*[(item['bbox'], [(p['x'], p['y'], 1.) for p in item['landmarks']])
                                    for item in (pose(.5), pose(.5))]))
        a, b = pose(.5, spread=.05), pose(.53, spread=-.05)       # boxes overlap 0.74, joints do not agree
        self.assertFalse(same_pose(*[(item['bbox'], [(p['x'], p['y'], 1.) for p in item['landmarks']]) for item in (a, b)]))


class ChainTest(unittest.TestCase):
    def test_a_person_confirmed_only_in_a_later_fork_reaches_every_earlier_piece_of_the_chain(self):
        stitch = stitcher()
        found = chain(stitch)
        self.assertEqual(given(found), {('A', 1000, 1400, '감스트'), ('f1@1300', 1300, 2400, '감스트'),
                                        ('B', 2300, 3500, '감스트')})
        self.assertTrue(all(item['by'] == 'stitch' and item['stitched_from'] == 'f2@3300' for item in found))
        # what a reader resolves from the stored bindings: L1's earlier events on A are 감스트 now
        intervals = intervals_of(found + [bound('f2@3300', P, 3600, start=3300)])
        self.assertEqual(resolve(dict(track_id='A', end_ms=1200), intervals), '감스트')
        self.assertEqual(stitch.decide('L1', 3700), [])            # nothing new: given once

    def test_no_propagation_across_a_scene_cut(self):
        found = chain(stitcher(), cut=2000)
        self.assertEqual(given(found), {('f1@1300', 2000, 2400, '감스트'), ('B', 2300, 3500, '감스트')})

    def test_no_propagation_past_a_contradicting_face(self):
        found = chain(stitcher(), against='f1@1300')     # fork 1's own face said "not P" at 1350
        # f1 is P only after that face (as reach_back's floor), and A, linked to f1 across it, gets nothing
        self.assertEqual(given(found), {('f1@1300', 1351, 2400, '감스트'), ('B', 2300, 3500, '감스트')})

    def test_a_piece_bound_to_someone_else_is_not_entered_nor_passed(self):
        stitch = stitcher()
        stitch.learn([bound('f1@1300', Q, 1350, by='body', start=1300)])
        self.assertEqual(given(chain(stitch)), {('B', 2300, 3500, '감스트')})

    def test_two_people_crossing_at_a_boundary_stay_distinct(self):
        stitch = stitcher()
        a, c = lambda: pose(.5, spread=.05), lambda: pose(.53, spread=-.05)     # boxes overlap, bodies differ
        for ts in range(1000, 1401, 50):
            stitch.observe(ts, {'A': a(), 'C': c()})
        stitch.window(1, 1300, 2400)
        for ts in range(1300, 1401, 50):
            stitch.compare(1, ts, {'f1@1300': a(), 'f2@1300': c()})
        stitch.learn([bound('f1@1300', P, 1800, start=1300)])
        self.assertEqual(given(stitch.decide('1300', 1800)), {('A', 1000, 1400, '감스트')})     # never C
        # a frame where one pose matches both of the other lane (an ambiguous crossing) gives no vote
        twin = stitcher()
        twin.observe(1300, {'A': pose(.5), 'C': pose(.5)})
        twin.window(1, 1300, 1400)
        twin.compare(1, 1300, {'f1@1300': pose(.5)})
        self.assertEqual((twin.votes, twin.counts['contested']), ({}, 1))

    def test_one_person_is_on_one_track_of_a_lane_at_a_time(self):
        stitch = stitcher()
        stitch.learn([bound('D', P, 1200, by='body', start=1100), dict(event='person.unbound', track_id='D', who='감스트',
                                                                        person_id=P, start_ms=1100, end_ms=1250)])
        found = chain(stitch)        # L1's track D held P from 1100 to 1250: A gets P only outside that
        self.assertIn(('A', 1000, 1099, '감스트'), given(found))
        self.assertIn(('A', 1251, 1400, '감스트'), given(found))

    def test_a_track_a_running_lane_still_follows_is_bound_there(self):
        stitch = stitcher()
        stitch.lane('L1', object(), 3500)
        chain(stitch)
        self.assertEqual(stitch.take('L1'), [('B', P, 'f2@3300')])     # L1 still follows B: it binds B from now on
        self.assertEqual(stitch.take('L1'), [])


READS = CapabilitySpec('test.reads_who', 'test.reads_who', 'video', 'test', '1',
                       (OutputField('count', 'integer'), OutputField('status', 'string'), OutputField('events', 'array')),
                       'native', stateful=True)


class Reader:
    """Reads the binding (its events are not changed by it)."""
    spec = READS

    def process(self, frame):
        return None


class RevisionTest(unittest.IsolatedAsyncioTestCase):
    async def test_a_stitched_binding_revises_the_stored_events_once_and_the_store_reads_the_new_who(self):
        from gamst.providers.person_binding import PersonBinding
        async with Gamst(consent=True) as human:
            start = timestamp() - 60000
            pipeline = Pipeline(human, 'live')
            pipeline.add_input('camera')
            binding = PersonBinding(None, None)
            binding.names.update({P: '감스트'})
            pipeline.add_module('who', binding, consumes='camera', spec=binding.spec)
            pipeline.add_module('hits', Reader(), consumes=['camera', 'who'], spec=READS)
            hit = lambda ms: dict(event='exemplar.matched', event_id=f'match:A:{ms}', track_id='A', who='unknown',  # noqa
                                  start_ms=start + ms - 60, end_ms=start + ms, label='punch')
            sensor = SensorMetadata('t', 'camera', 1)
            original = await human.push_observation('test.reads_who', dict(count=2, status='watching', events=[
                hit(1200), hit(5000)]), sensor=sensor, timestamp_ms=start + 5000)
            stitched = dict(event='person.bound', track_id='A', who='감스트', person_id=P, start_ms=start + 1000,
                            end_ms=start + 3600, until_ms=start + 1400, by='stitch', retroactive=True,
                            stitched_from='f2@3300')
            binding.stitch.learn([stitched])
            frame = InputFrame(None, 'video', start + 3600, sensor=SensorMetadata('t', 'camera', 2))
            output = binding.spec.validate(dict(tracks=[], bound={}, events=[stitched]))
            first = await pipeline._commit('who', pipeline.modules['who'], frame, output, _Context())
            again = await pipeline._commit('who', pipeline.modules['who'], frame, output, _Context())   # idempotent
            revisions = [event for record in first + again if record['observation']['capability']['id'] == 'test.reads_who'
                         for event in record['observation']['value']['events']]
            self.assertEqual([(item['revises'], item['who'], item['who_before'], item['reason'], item['correction'])
                              for item in revisions], [('match:A:1200', '감스트', 'unknown', 'identity_stitch', True)])
            mine = await human.count_events('test.reads_who', who='감스트')
            self.assertEqual(mine['count'], 1)                    # through the stored (stitched) bindings
            rows = human.store.query('local-user', kind='observation.signal', limit=50, registered_only=True,
                                     capability_id='test.reads_who')
            self.assertEqual(count_events(rows, where={'who': '감스트'})['count'], 1)    # through the revision
            shown = [row for row in event_rows(rows) if row['event'] == 'exemplar.matched']
            self.assertEqual([(row['who'], row.get('who_when_counted'), row['revised_by']['reason'])
                              for row in shown if row.get('revised_by')], [('감스트', 'unknown', 'identity_stitch')])
            # the audit trail: the event's own record is as it was committed
            kept = next(row for row in rows if row['id'] == original['id'])
            self.assertEqual([item['who'] for item in kept['observation']['value']['events']], ['unknown', 'unknown'])
            timeline = await human.get_timeline(start_ms=start, end_ms=start + 6000, step_ms=500,
                                                capabilities=['test.reads_who'], who='감스트')
            values = [entry['value'] for entry in timeline['evidence'].values() if entry['kind'] == 'events']
            self.assertEqual([(item['track_id'], item['who'], item['end_ms'] - start) for item in values
                              if item.get('event') == 'exemplar.matched'], [('A', '감스트', 1200)])
            await pipeline.close()


@unittest.skipUnless(HAS_CV, 'needs numpy and opencv')
class LanesTest(unittest.IsolatedAsyncioTestCase):
    """A live PersonBinding and an L2 fork of it with stand-in face and body models (a person is a color)."""

    def module(self):
        from gamst.providers.person_binding import PersonBinding
        from tests.test_person_identity import Color, reference
        module = PersonBinding(Color('face'), Color('body'), face_threshold=.9, face_reject=.5, body_threshold=.95,
                               face_every_ms=0, body_every_ms=0, session='file:s', anonymous=False, scene_cuts=False)
        module.set_references(dict(person=reference(face=3, name='P') | dict(face=[[0., 0., 1.]] * 3)))
        return module

    async def frame(self, module, ts, poses, image):
        from gamst.private_payload import PrivatePoses
        await module.process(InputFrame(PrivatePoses(poses), 'video', ts))
        found = await module.process(InputFrame(image, 'video', ts))
        await module.settled()
        return found['events']

    async def test_a_face_only_a_fork_saw_reaches_the_live_track_after_the_jump_and_the_live_lane_binds_it(self):
        from tests.test_person_identity import BLUE, RED, frame_of, person
        live = self.module()
        image = frame_of(BLUE, RED)
        for ts in (1000, 1050, 1100):
            await self.frame(live, ts, [person(.75, 'b', face=False)], image)
        snapshot = dict(live.snapshot(), **live.l2_window(1, 1000, 1150, 2000))
        fork = live.fork()
        fork.restore(snapshot)
        for ts in (1900, 1950):        # the live lane after its jump: a new track c, no face yet
            await self.frame(live, ts, [person(.75, 'c', face=False)], image)
        for ts in (1000, 1050, 1100):  # the fork's pre-roll
            await self.frame(fork, ts, [person(.75, 'person-1', face=False)], image)
        found = []
        for ts in (1200, 1201):        # its own face: P
            found += await self.frame(fork, ts, [person(.75, 'person-1')], image)
        for ts in (1900, 1950):        # its tail: the live lane's c is the same body
            found += await self.frame(fork, ts, [person(.75, 'person-1', face=False)], image)
        found += fork.finish()['events']      # the end of its interval (the Pipeline calls it)
        self.assertIn(('c', 'stitch'), {(item['track_id'], item['by']) for item in found
                                        if item['event'] == 'person.bound'})
        later = await self.frame(live, 2000, [person(.75, 'c', face=False)], image)
        self.assertEqual([(item['track_id'], item['who'], item['by']) for item in later if item['event'] == 'person.bound'],
                         [('c', 'P', 'stitch')])       # what the live lane counts on c from now on is P's at once
        self.assertGreaterEqual(live.status()['stitch']['links'], 2)


if __name__ == '__main__':
    unittest.main()


class HudTest(unittest.TestCase):
    def test_the_hud_shows_who_learned_late_as_a_correction_that_keeps_the_count(self):
        from gamst.count_video import change_line, hud_timeline
        from gamst.views import event_line
        event = dict(event='exemplar.matched', event_id='m1', start_ms=1000, end_ms=1100, state='final', who='감스트',
                     history=[dict(state='final', capture_ms=1100, decided_ms=1100),
                              dict(state='final', capture_ms=4000, decided_ms=4000, reason='identity_stitch',
                                   who='감스트', who_before='unknown')])
        hud = hud_timeline(dict(start_ms=0, event_states={'temporal.exemplar_events': [event]}),
                           'temporal.exemplar_events:exemplar.matched')
        self.assertEqual([(at, delta, kind) for at, delta, kind, _ in hud['changes']], [(1.1, 1, 'added'), (4.0, 0, 'who')])
        self.assertEqual(change_line('who', hud['changes'][1][3])[0], '모름 → 감스트 #1')
        line = event_line(dict(event='event.revision', who='감스트', who_before='unknown', label='펀치',
                               reason='identity_stitch'), korean=True)
        self.assertTrue(line.startswith('-> 모름 → 감스트'), line)
