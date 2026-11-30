"""The upstream person-track lane (gamst/providers/person_tracks.py): one lane per input decides who each person is;
every pose lane (L1, each L2 interval, post) crops its boxes and inherits its track ids, with no box-overlap handover.
The owner's fallback start rule, L2 only on a real backlog, and the run's resource budget. Test doubles only."""
import asyncio
import os
import subprocess
import time
import unittest
from unittest import mock

from gamst import CapabilitySpec, Gamst, OutputField
from gamst.pipeline import Pipeline
from gamst.plugins import InputFrame

try:
    import numpy as np
    import cv2  # noqa: F401
    HAS_CV = True
except ImportError:
    HAS_CV = False

CONSENT = dict(statement='P consented to face and body matching in this test', recorded_ms=1)
FRAME = 17
BOX = (50 / 400, 50 / 400, 150 / 400, 350 / 400)      # where the one person (red) stands in every frame
HITS = CapabilitySpec('test.hits', 'test.hits', 'video', 'test', '1', (OutputField('count', 'integer'),
                                                                        OutputField('events', 'array')), 'native',
                      stateful=True)


def reference(name='P'):
    return dict(kind='person', name=name, consent=CONSENT, face_model='face', body_model='body', face=[[0., 0., 1.]] * 3,
                body=[], session=None, samples=[dict(source='image', persons=1, face=True, body=False)] * 3)


class Color:
    """A face / body model double: the mean colour of what it is given (a person is a colour here). As a face model
    with a detector it is given a region and a pick rule."""
    face_input = 'region'

    def __init__(self, model_id):
        self.model_id, self.picks = model_id, []

    def embed(self, image, pick=None):
        self.picks.append(pick)
        return [float(v) + 1e-6 for v in image.reshape(-1, 3).mean(0)]

    def embed_found(self, image, pick):
        """The face is the region's top middle (where the box's head is)."""
        return self.embed(image, pick), [.4, .1, .6, .3]


class Detector:
    """The person detector double: the red person's box, on every frame it is asked."""

    def __init__(self):
        self.calls = []

    async def detect(self, image, ts=0):
        self.calls.append(ts)
        return [BOX] if image[200, 100, 2] == 255 else []


class Camera:
    """A live camera double: a red person at the left, frames every 17 ms; the frame's number in its last pixel."""
    modality, live, missed = 'video', True, 0

    def __init__(self, count):
        self.count, self.base = count, None

    async def frames(self):
        self.base = time.time_ns() // 1_000_000
        for index in range(self.count):
            due = self.base + index * FRAME
            wait = due / 1000 - time.time()
            if wait > 0:
                await asyncio.sleep(wait)
            image = np.zeros((400, 400, 3), np.uint8)
            image[50:350, 50:150] = (0, 0, 255)
            image[399, 399, 0] = index % 256
            yield InputFrame(image, 'video', due)


class Remote:
    """The pose worker double: one pose per given box, the frame's number in its joints' visibility."""
    model_id = 'rtmw:test'

    def __init__(self, slow=(), delay=0.):
        self.slow, self.delay, self.seen, self.boxes, self.forks = set(slow), delay, [], [], []

    async def infer_batch(self, images, timestamps_ms, boxes=None):
        found = []
        for image, frame_boxes in zip(images, boxes):
            index = int(image[399, 399, 0])
            self.seen.append(index)
            self.boxes.append(list(frame_boxes))
            if index in self.slow:
                await asyncio.sleep(.05)
            elif self.delay:
                await asyncio.sleep(self.delay)
            found.append([dict(frame_pose_index=n, bbox=dict(x=b[0], y=b[1], width=b[2] - b[0], height=b[3] - b[1]),
                               keypoint_set='coco_wholebody133', track_id=None, image_width=400, image_height=400,
                               landmarks=[dict(x=.5, y=.5, visibility=1., presence=1., index=index)] * 17)
                          for n, b in enumerate(frame_boxes)])
        return found

    async def reset(self):
        pass

    async def close(self):
        pass


class Hits:
    """A movement double per track: frames 4, 5, 6 of every 12, then one more: one hit, with the pose's track."""

    def __init__(self):
        self.runs, self.count = {}, 0

    def process(self, frame):
        from gamst.private_payload import poses_of
        poses = poses_of(frame.data)
        if poses is None:
            return None
        events = []
        for pose in poses:
            index, track = pose['landmarks'][0]['index'], pose.get('track_id')
            run, start = self.runs.get(track, (0, None))
            if index % 12 in (4, 5, 6):
                self.runs[track] = (run + 1, frame.timestamp_ms if run == 0 else start)
                continue
            self.runs[track] = (0, None)
            if run == 3:
                self.count += 1
                events.append(dict(event='hit', start_ms=start, end_ms=frame.timestamp_ms, track_id=track,
                                   who=pose.get('who'), track_scope='run'))
        return dict(count=self.count, events=events) if events else None

    def fork(self):
        return Hits()


def tracks_module(table=None, **options):
    from gamst.providers.person_tracks import PersonTracks
    options = dict(dict(anonymous=False, scene_cuts=False, adaptive=False, det_every_ms=0, face_threshold=.9,
                        face_reject=.5, body_threshold=.95, face_every_ms=0, body_every_ms=0, session='file:s'), **options)
    module = PersonTracks(Color('face'), Color('body'), detector=Detector(), table=table, **options)
    module.set_references(dict(person=reference()))
    return module


def pose_module(table, remote):
    from gamst.providers.rtmw_pose import RTMWPosePlugin

    async def opener(settings):
        remote.forks.append(Remote(delay=remote.delay))
        return remote.forks[-1]
    return RTMWPosePlugin(remote, joints='joints', batch=4, opener=opener, tracks=table)


async def stored(human, capability, limit=5000):
    rows = human.store.query('local-user', kind='observation.signal', limit=limit, registered_only=True,
                             capability_id=capability)
    return [event for row in sorted(rows, key=lambda row: row['timestamp_ms'])
            for event in (row['observation']['value'].get('events') or ())]


# ---------------------------------------------------------------- pieces

class TrackTableTest(unittest.IsolatedAsyncioTestCase):
    async def test_a_reader_waits_for_its_frame_and_a_held_range_waits_for_the_catch_up_worker(self):
        from gamst.providers.person_tracks import TrackTable
        table = TrackTable()
        reader = asyncio.ensure_future(table.get(100))
        await asyncio.sleep(0)
        self.assertFalse(reader.done())
        table.put(100, [dict(track_id='a', box=BOX)])
        self.assertEqual((await reader)[0]['track_id'], 'a')
        table.hold(200, 300)
        held = asyncio.ensure_future(table.get(250))
        table.put(400, [])                                   # the live lane is past it, but a worker holds it
        await asyncio.sleep(0)
        self.assertFalse(held.done())
        table.put(250, [dict(track_id='l2', box=BOX)], live=False)
        self.assertEqual((await held)[0]['track_id'], 'l2')
        self.assertIsNone(await table.get(150))              # passed without a write: no tracks, never a wait
        table.release(200, 300)
        self.assertIsNone(await table.get(260))              # the worker did not write it: none
        table.failed(500)
        self.assertIsNone(await table.get(500))
        self.assertEqual(table.status()['filled_late'], 1)

    async def test_a_reader_is_not_left_waiting_by_a_writer_that_is_gone(self):
        from gamst.providers.person_tracks import TrackTable
        table = TrackTable(wait_s=.05)
        self.assertIsNone(await table.get(10))
        self.assertEqual(table.counts['timeouts'], 1)


@unittest.skipUnless(HAS_CV, 'needs numpy and opencv')
class FlowTest(unittest.TestCase):
    def test_a_box_moves_with_the_image_and_a_box_on_nothing_is_dropped(self):
        from gamst.providers.person_tracks import FlowBoxes
        generator = np.random.default_rng(0)
        texture = (generator.random((240, 320)) * 255).astype(np.uint8)
        texture = cv2.GaussianBlur(texture, (5, 5), 0)
        first = np.zeros((240, 320, 3), np.uint8)
        first[:, :, :] = texture[:, :, None]
        second = np.roll(first, (6, 9), axis=(0, 1))       # 9 px right, 6 px down
        flow = FlowBoxes()
        moved = flow.move(flow.see(first), flow.see(second), [(.3, .3, .6, .7)])
        box = moved[0]
        self.assertAlmostEqual(box[0], .3 + 9 / 320, delta=.01)
        self.assertAlmostEqual(box[1], .3 + 6 / 240, delta=.01)
        flat = np.zeros_like(first)
        self.assertEqual(flow.move(flow.see(flat), flow.see(flat), [(.3, .3, .6, .7)]), [None])   # nothing to follow


@unittest.skipUnless(HAS_CV, 'needs numpy and opencv')
class FacePickTest(unittest.TestCase):
    def test_the_face_of_a_box_is_its_upper_part_nearest_its_middle(self):
        from gamst.providers.face_detect import pick_upper
        from gamst.providers.person_tracks import box_head_region
        from gamst.providers.person_tracks import _BoxRegion, head_cost
        image = np.zeros((400, 400, 3), np.uint8)
        region, place, size = box_head_region(image, dict(x=.25, y=.1, width=.25, height=.8))
        self.assertEqual(region.shape[:2], (128, 110))         # the box width; 5 % above it, then as tall as it is wide
        faces = [(.9, (0., 5., 30., 35.), []), (.7, (40., 10., 70., 40.), []), (.99, (40., 100., 70., 115.), [])]
        self.assertEqual(pick_upper(faces, 110, 128)[0], .7)    # nearest where its head would be, in the upper part
        self.assertIsNone(pick_upper([(.9, (40., 100., 70., 115.), [])], 110, 128))
        # a person standing in front of a poster: the poster's face sits better in the poster's own box
        person, poster = dict(x=.23, y=.16, width=.30, height=.84), dict(x=.14, y=.29, width=.22, height=.39)
        self.assertLess(head_cost((.25, .34), poster), head_cost((.25, .34), person) or 9)
        crop = _BoxRegion(region, place, size, person, [poster])
        px0, py0, px1, py1 = place
        def at(fx, fy):         # a face box (normalized to the region) centred at frame point (fx, fy)
            cx, cy = (fx * 400 - px0) / (px1 - px0), (fy * 400 - py0) / (py1 - py0)
            return [cx - .05, cy - .05, cx + .05, cy + .05]
        self.assertFalse(crop.accept(at(.25, .34)))             # the poster's face: not this person's
        self.assertTrue(crop.accept(at(.38, .22)))              # this person's own head


@unittest.skipUnless(HAS_CV, 'needs numpy and opencv')
class GivenBoxesTest(unittest.TestCase):
    def test_the_pose_model_crops_exactly_the_given_boxes_and_neither_detects_nor_tracks(self):
        from tests.test_realtime_pose import RTMWBatch
        models = RTMWBatch().models()
        images = [np.full((480, 640, 3), index, np.uint8) for index in range(3)]
        crops = []
        models._crop = lambda image, box: crops.append(box) or (np.zeros((4, 3, 3), np.uint8), (0, 0), (1, 1))
        given = [[[10., 20., 110., 220.]], [], [[10., 20., 110., 220.], [300., 20., 400., 220.]]]
        found = models.infer_batch(images, [0, 17, 33], boxes=given)
        self.assertEqual(models.detections, [])                       # no detector
        self.assertEqual([boxes for boxes, _, _ in found], given)
        self.assertEqual(crops, [box for frame in given for box in frame])
        self.assertIsNone(models._boxes)                              # no tracking state of its own

    def test_the_worker_detects_alone_and_maps_given_boxes_to_its_pixels(self):
        from types import SimpleNamespace
        from tests.test_realtime_pose import RTMWBatch
        from gamst.providers.model_workers import _RTMW
        models = RTMWBatch().models()
        models.version = 'rtmw:test'
        models.detect = lambda image: [[100., 50., 300., 400.]]
        image = np.full((480, 640, 3), 7, np.uint8)
        public, joints = _RTMW(models).query(SimpleNamespace(data=image), dict(detect=True))
        self.assertEqual(public['boxes'], [[100 / 640, 50 / 480, 300 / 640, 400 / 480]])
        self.assertEqual(joints.shape[0], 0)
        public, joints = _RTMW(models).query(SimpleNamespace(data=image), dict(frames=1, timestamps_ms=[0],
                                                                               boxes=[[[.25, .25, .5, .75]]]))
        self.assertEqual(len(public['poses']), 1)
        self.assertEqual(models.detections, [])


# ---------------------------------------------------------------- the module

@unittest.skipUnless(HAS_CV, 'needs numpy and opencv')
class PersonTracksTest(unittest.IsolatedAsyncioTestCase):
    async def test_boxes_tracks_and_who_of_each_frame_and_faces_from_the_box(self):
        module = tracks_module(det_every_ms=50)
        image = np.zeros((400, 400, 3), np.uint8)
        image[50:350, 50:150] = (0, 0, 255)
        image[60:340:7, 55:145:7] = (0, 0, 120)           # texture to follow between detections
        values = []
        for index in range(6):
            values.append(await module.process(InputFrame(image, 'video', 1000 + 17 * index)))
            await module.settled()
        track = values[0]['tracks'][0]['track_id']
        self.assertTrue(all(value['tracks'][0]['track_id'] == track for value in values))
        self.assertEqual([value['tracks'][0]['detected'] for value in values], [True, False, False, True, False, False])
        bound = [event for value in values for event in value['events'] if event['event'] == 'person.bound']
        self.assertEqual((bound[0]['who'], bound[0]['start_ms'], bound[0]['by']), ('P', 1000, 'face'))  # back to its start
        self.assertIn('upper', module.face.picks)              # the face was looked for in the box's upper part
        entries = await module.table.get(1017)
        self.assertEqual(entries[0]['track_id'], track)
        self.assertEqual(module.table.who(track, 1017), ('P', module._ids['P']))
        self.assertNotIn('bound', module.snapshot())          # nothing is ever handed over by box overlap

    def test_the_catch_up_starts_before_the_last_face_that_confirmed_the_person_and_is_capped(self):
        module = tracks_module(catch_up_lead_ms=2500, catch_up_cap_ms=15000)
        person = module._ids['P']
        self.assertEqual(module.catch_up_from(60_000), 45_000)           # never confirmed: the cap
        module._face_confirmed[person] = 58_000
        self.assertEqual(module.catch_up_from(60_000), 55_500)           # 2.5 s before the last confirmation
        module._face_confirmed[person] = 40_000
        self.assertEqual(module.catch_up_from(60_000), 45_000)           # older than the cap: the cap
        module._face_confirmed[person] = 59_000
        self.assertEqual(module.catch_up_from(58_000), 43_000)           # after the cut: not before it


class UpstreamPoseOutputTest(unittest.IsolatedAsyncioTestCase):
    @unittest.skipUnless(HAS_CV, 'needs numpy and opencv')
    async def test_a_pose_of_a_moved_box_is_plain_json_with_the_person_box_and_its_track(self):
        import json
        from gamst.private_payload import poses_of, public_pose
        from gamst.providers.person_tracks import TrackTable
        table = TrackTable()
        box = tuple(np.float32(value) for value in BOX)      # the flow tracker's boxes are NumPy numbers
        table.put(1000, [dict(track_id='t1', box=box, detected=False)])
        pose = pose_module(table, Remote())
        image = np.zeros((400, 400, 3), np.uint8)
        output = await pose.process(InputFrame(image, 'video', 1000))
        found = poses_of(output[-1].data)[0]
        json.dumps([public_pose(found)])                      # what is committed must be plain JSON
        self.assertEqual((found['track_id'], found['track_scope']), ('t1', 'run'))
        self.assertAlmostEqual(found['bbox']['width'], BOX[2] - BOX[0], places=5)   # the person's box, not the crop


# ---------------------------------------------------------------- lanes

@unittest.skipUnless(HAS_CV, 'needs numpy and opencv')
class UpstreamLanesTest(unittest.IsolatedAsyncioTestCase):
    async def run_lanes(self, slow, *, pose_catch=None, tracks_slowdown=None, tracks_catch=None, frames=150, lead_ms=2500,
                        own_thread=False):
        from gamst.lane_thread import LaneThread
        async with Gamst(consent=True) as human:
            pipeline, camera = Pipeline(human, 'live'), Camera(frames)
            tracks = tracks_module(catch_up_lead_ms=lead_ms, catch_up_cap_ms=(tracks_catch or {}).get('max_lookback_ms', 15000),
                                   thread=LaneThread('test-upstream') if own_thread else None)
            remote = Remote(slow=slow)
            pose = pose_module(tracks.table, remote)
            pipeline.add_input('camera', camera)
            pipeline.add_reference('person', 'person', reference(), consent=CONSENT)
            pipeline.add_module('person_tracks', tracks, consumes='camera', spec=tracks.spec, backlog='spill',
                                catch_up=tracks_catch or dict(lag_ms=60000, max_lookback_ms=1000, tail_ms=0, workers=1),
                                slowdown=tracks_slowdown)
            pipeline.add_module('pose', pose, consumes='camera', emits=('joints',), backlog='spill', batch=4,
                                catch_up=pose_catch or dict(lag_ms=150, max_lookback_ms=150, tail_ms=150, workers=1))
            pipeline.add_module('hits', Hits(), consumes='joints', spec=HITS)
            await pipeline.run()
            status = pipeline.status()
            events = await stored(human, 'test.hits')
            bindings = await stored(human, 'vision.person_binding', 20000)
            await pipeline.close()
        return status, events, bindings, tracks, remote

    async def test_an_l2_interval_inherits_the_upstream_track_and_who_without_any_handover(self):
        from gamst.providers.person_binding import intervals_of, resolve
        status, events, bindings, tracks, remote = await self.run_lanes(range(20, 45))
        pose = status['modules']['pose']
        self.assertTrue(pose['catch_up']['todos'], 'the pose lane fell behind: L2 intervals')
        self.assertNotIn('person_tracks', pose['catch_up'].get('chain', ()))
        self.assertEqual(status['modules']['person_tracks']['catch_up']['skips'], 0)   # the upstream lane is never cut
        late = [event for event in events if event.get('correction')]
        self.assertTrue(late and len(late) < len(events))
        upstream = {track for track in tracks.bindings.tracks}
        self.assertEqual(len(upstream), 1)
        self.assertEqual({event['track_id'] for event in events}, upstream)      # L1 and L2: the same track id
        intervals = intervals_of(bindings)
        self.assertEqual({resolve(event, intervals) for event in events}, {'P'})  # and the same person
        self.assertFalse([event for event in bindings if event.get('by') in ('handover', 'l2', 'stitch')])
        crops = {tuple(box) for item in (remote, *remote.forks) for frame in item.boxes for box in frame}
        from gamst.providers.rtmw_pose import RTMWPosePlugin
        crop = RTMWPosePlugin._crop_box(None, dict(box=tuple(round(value, 6) for value in BOX)))
        self.assertEqual(crops, {crop})        # every lane cropped the upstream box, the same way

    async def test_the_upstream_lane_on_its_own_thread_gives_every_lane_the_same_tracks_and_who(self):
        from gamst.providers.person_binding import intervals_of, resolve
        status, events, bindings, tracks, remote = await self.run_lanes(range(20, 45), own_thread=True)
        self.assertTrue(status['modules']['person_tracks']['state']['upstream']['own_thread'])
        self.assertTrue(status['modules']['pose']['catch_up']['todos'])
        self.assertEqual({event['track_id'] for event in events}, set(tracks.bindings.tracks))
        self.assertEqual({resolve(event, intervals_of(bindings)) for event in events}, {'P'})
        self.assertIsNone(tracks.thread)                    # closed with the pipeline: its thread stopped

    async def test_no_l2_while_the_pose_lane_keeps_up(self):
        status, events, _, _, _ = await self.run_lanes(())
        self.assertEqual(status['modules']['pose']['catch_up']['skips'], 0)
        self.assertEqual(status['modules']['pose']['catch_up']['todos'], [])
        self.assertTrue(events and not any(event.get('correction') for event in events))

    async def test_waiting_for_the_upstream_lane_is_no_backlog_of_the_pose_lane(self):
        # the upstream lane is slow for a while (not cut: its lag bound is far), the pose lane is fast: the pose lane is
        # behind its input but not behind what it could process, so no L2 interval is cut for it
        status, events, _, _, _ = await self.run_lanes((), tracks_slowdown=dict(ms=40, spans_s=[[.5, 1.5]]))
        self.assertEqual(status['modules']['pose']['catch_up']['skips'], 0)
        self.assertGreater(status['modules']['person_tracks']['state']['table']['wait_ms'], 300)   # the pose lane waited for it
        self.assertTrue(events and not any(event.get('correction') for event in events))

    async def test_a_moment_s_stall_starts_no_l2_when_a_real_backlog_is_asked_for(self):
        stall = range(30, 36)      # 6 x 50 ms of work: about 0.2 s behind, then it catches up
        status, _, _, _, _ = await self.run_lanes(stall, pose_catch=dict(lag_ms=150, max_lookback_ms=150, tail_ms=150,
                                                                         workers=1, sustain_ms=400))
        self.assertEqual(status['modules']['pose']['catch_up']['skips'], 0)
        status, _, _, _, _ = await self.run_lanes(stall)           # without it: a cut (the old rule)
        self.assertGreater(status['modules']['pose']['catch_up']['skips'], 0)

    async def test_the_upstream_lane_falls_behind_its_catch_up_starts_before_the_last_face_and_writes_the_backlog(self):
        from gamst.providers.person_binding import intervals_of, resolve
        status, events, bindings, tracks, remote = await self.run_lanes(
            (), tracks_slowdown=dict(ms=60, spans_s=[[1., 1.6]]),
            tracks_catch=dict(lag_ms=300, max_lookback_ms=1500, tail_ms=0, workers=1))
        catch = status['modules']['person_tracks']['catch_up']
        self.assertGreaterEqual(catch['skips'], 1, catch)
        todo = catch['todos'][0]
        # the owner's rule: the worker re-reads from before the last frame a face confirmed P (lead 2.5 s, cap 1.5 s
        # here: the cap, as the person was confirmed all along and 2.5 s before is further back than the cap)
        self.assertEqual(todo['start_ms'] - todo['from_ms'] <= 1500, True)
        self.assertGreater(todo['start_ms'] - todo['from_ms'], 1000)
        filled = status['modules']['person_tracks']['state']['table']['filled_late']
        self.assertGreater(filled, 0)                                       # the backlog's tracks came from the worker
        l2_tracks = {event['track_id'] for event in events if str(event['track_id']).count('l2.')}
        self.assertTrue(l2_tracks, events)
        intervals = intervals_of(bindings)
        self.assertEqual({resolve(event, intervals) for event in events}, {'P'})  # who was re-derived, never lost
        seen = set(remote.seen).union(*(fork.seen for fork in remote.forks))
        self.assertEqual(sorted(seen), list(range(150)))                    # every frame posed, the backlog's too
        # a lead shorter than the cap: from 0.3 s before the last face that confirmed P before the cut (within the last
        # second: a bound track's face is looked at again every confirm_every_ms)
        status, events, bindings, _, _ = await self.run_lanes(
            (), tracks_slowdown=dict(ms=60, spans_s=[[1., 1.6]]), lead_ms=300,
            tracks_catch=dict(lag_ms=300, max_lookback_ms=1500, tail_ms=0, workers=1))
        todo = status['modules']['person_tracks']['catch_up']['todos'][0]
        self.assertTrue(300 <= todo['start_ms'] - todo['from_ms'] <= 1300 + 2 * FRAME, todo)
        self.assertEqual({resolve(event, intervals_of(bindings)) for event in events}, {'P'})


# ---------------------------------------------------------------- the recipe and the budget

class RecipeTest(unittest.TestCase):
    def test_person_action_count_gets_one_upstream_lane_and_lanes_keeps_the_old_path(self):
        from gamst.recipes import load, with_identity, with_settings
        recipe = with_settings(load('person-action-count'), ['person_binding.face_threshold=0.15'])
        upstream = with_identity(recipe)
        names = [item['name'] for item in upstream['modules']]
        self.assertEqual(names[:2], ['person_tracks', 'pose'])
        self.assertNotIn('person_binding', names)
        tracks = upstream['modules'][0]
        self.assertEqual((tracks['use'], tracks['consumes'], tracks['face_threshold'], tracks['det_every_ms']),
                         ('person-tracks', ['camera'], .15, 500))
        self.assertEqual(tracks['catch_up']['tail_ms'], 0)
        pose = upstream['modules'][1]
        self.assertEqual((pose['tracks'], pose['catch_up']['sustain_ms']), ('person_tracks', 1000))
        exemplar = next(item for item in upstream['modules'] if item['name'] == 'exemplar')
        self.assertIn('person_tracks:vision.person_binding', exemplar['consumes'])
        self.assertIs(with_identity(recipe, 'lanes'), recipe)
        self.assertEqual(upstream['lanes_recipe'], recipe)

    def test_the_pre_roll_of_a_pose_that_crops_upstream_boxes_has_no_warm_up(self):
        from gamst.recipes import WARM_UP_MS, pre_roll_ms
        movement = dict(rule=dict(steps=[dict(within_ms=300, hold_ms=0)]))
        self.assertEqual(pre_roll_ms(movement) - pre_roll_ms(movement, warm_up=False), WARM_UP_MS)


class BudgetTest(unittest.TestCase):
    def test_threads_priority_and_status(self):
        from gamst import resources
        with mock.patch.dict(os.environ, {}, clear=False):
            for name in (resources.SHARE_ENV, resources.NICE_ENV, resources.L2_NICE_ENV, *resources.THREAD_ENVS):
                os.environ.pop(name, None)
            self.assertIsNone(resources.threads())                         # default: no limit
            status = resources.apply(cpu_share=.5, l2_nice=12)
            expected = max(1, int(resources.cores() * .5 // resources.CPU_WORKERS))
            self.assertEqual((status['cpu_share'], status['l2_nice'], status['threads_per_cpu_session']),
                             (.5, 12, expected))
            self.assertEqual(os.environ['OMP_NUM_THREADS'], str(expected))
            with self.assertRaises(ValueError):
                resources.apply(cpu_share=2)
            child = subprocess.Popen(['sleep', '5'])
            try:
                client = type('Client', (), {})()
                client.worker = type('Worker', (), {})()
                client.worker._process = child
                self.assertEqual(resources.l2_started(client), 12)
                self.assertEqual(os.getpriority(os.PRIO_PROCESS, child.pid), 12)
                self.assertIn(dict(pid=child.pid, nice=12, what='l2'), resources.status()['lowered'])
            finally:
                child.kill()
                child.wait()
            try:
                import onnxruntime  # noqa: F401
            except ImportError:
                return
            self.assertEqual(resources.session_options().intra_op_num_threads, expected)

    def test_get_pipeline_says_the_budget(self):
        async def run():
            async with Gamst(consent=True) as human:
                pipeline = Pipeline(human, 'p')
                return pipeline.status()['resources']
        found = asyncio.run(run())
        self.assertIn('cpu_share', found)
        self.assertIn('threads_per_cpu_session', found)


# ---------------------------------------------------------------- one track across a change of box shape

class ShapeTest(unittest.TestCase):
    def test_a_moved_box_never_grows_beyond_its_detection(self):
        from gamst.providers.person_tracks import bounded
        size, box = (.2, .6), (.4, .2, .6, .8)
        for _ in range(15):          # the flow scaled the box by 1.1 on every frame between two detections
            cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            w, h = (box[2] - box[0]) * 1.1, (box[3] - box[1]) * 1.1
            box = bounded((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), size)
        self.assertAlmostEqual(box[2] - box[0], .22)
        self.assertAlmostEqual(box[3] - box[1], .66)

    def test_a_wide_and_a_narrow_box_of_one_body_continue_and_two_people_side_by_side_do_not(self):
        from gamst.providers.person_tracks import continues
        wide, narrow = (.19, .11, .97, .99), (.51, .31, .72, .99)        # 관제탑 81.9 s / 82.0 s (arms spread, then not)
        self.assertIsNotNone(continues(narrow, wide))
        self.assertIsNotNone(continues(wide, narrow))
        left, right = (.10, .20, .35, .95), (.40, .20, .65, .95)
        self.assertIsNone(continues(right, left))                           # beside, not inside
        self.assertIsNone(continues((.5, .05, .7, .35), (.45, .3, .75, .98)))   # inside but at another height


class Shapes:
    """A detector double: the one person's box alternates wide and narrow at every detection; a second person stands
    at the right all along."""

    def __init__(self):
        self.calls = 0

    async def detect(self, image, ts=0):
        self.calls += 1
        person = (.05, .1, .6, .95) if self.calls % 2 else (.2, .25, .4, .95)
        return [person, (.7, .2, .9, .95)]


@unittest.skipUnless(HAS_CV, 'needs numpy and opencv')
class ShapeTracksTest(unittest.IsolatedAsyncioTestCase):
    async def test_a_box_that_changes_shape_keeps_its_track_id(self):
        from gamst.providers.person_tracks import PersonTracks
        module = PersonTracks(Color('face'), Color('body'), detector=Shapes(), det_every_ms=0, anonymous=False,
                              scene_cuts=False, adaptive=False, session='file:s')
        image = np.zeros((400, 400, 3), np.uint8)
        ids = []
        for index in range(8):
            value = await module.process(InputFrame(image, 'video', 1000 + 100 * index))
            ids.append(sorted(entry['track_id'] for entry in value['tracks']))
        self.assertEqual(len({tuple(item) for item in ids}), 1, ids)            # the same two ids on every frame
        self.assertGreaterEqual(module.counts['shape_continuations'], 3)

    async def test_two_lost_tracks_for_one_new_box_is_no_continuation(self):
        from gamst.providers.person_tracks import PersonTracks

        class Two:
            def __init__(self):
                self.calls = 0

            async def detect(self, image, ts=0):
                self.calls += 1                    # two narrow people, then one wide box over both
                return [(.2, .2, .35, .95), (.45, .2, .6, .95)] if self.calls == 1 else [(.15, .15, .65, .95)]
        module = PersonTracks(None, None, detector=Two(), det_every_ms=0, adaptive=False, scene_cuts=False,
                              session='file:s')
        image = np.zeros((400, 400, 3), np.uint8)
        first = await module.process(InputFrame(image, 'video', 1000))
        second = await module.process(InputFrame(image, 'video', 1100))
        before = {entry['track_id'] for entry in first['tracks']}
        self.assertTrue({entry['track_id'] for entry in second['tracks']}.isdisjoint(before))
        self.assertEqual(module.counts.get('shape_continuations', 0), 0)
        self.assertGreaterEqual(module.counts.get('shape_ambiguous', 0), 1)


class InheritTest(unittest.TestCase):
    UP_DOWN = {'rule': {'steps': [
        {'when': {'measure': {'height': ['left_wrist', 'left_shoulder']}, 'op': 'gt', 'value': .5}, 'hold_ms': 0},
        {'when': {'measure': {'height': ['left_wrist', 'left_shoulder']}, 'op': 'lt', 'value': -.5}, 'within_ms': 1000}]},
        'label': 'up-down'}

    def run_tracks(self, second_x):
        import argparse
        from gamst.private_payload import PrivatePoses
        from gamst.providers.track_exemplar import TrackExemplar
        from tests.test_person_identity import person
        module = TrackExemplar(reference='exemplar', min_hold_ms=0)
        module.bind(argparse.Namespace(references=dict(exemplar=dict(kind='exemplar', value=self.UP_DOWN, label='x'))))
        matched = []
        for ts, poses in ((0, [person(.25, 'a')]), (100, [person(.25, 'a', wrist_up=True)]),
                          (200, [person(second_x, 'c')]), (300, [person(second_x, 'c')])):
            value = module.process(InputFrame(PrivatePoses(poses), 'video', ts))
            matched += [item for item in (value or {}).get('events') or () if item['event'] == 'exemplar.matched']
        return module, matched

    def test_a_new_track_id_inside_a_movement_takes_over_its_open_window_and_counts_it_once(self):
        module, matched = self.run_tracks(.25)
        self.assertEqual([item['track_id'] for item in matched], ['c'])
        self.assertEqual(module.inherited, 1)
        module, matched = self.run_tracks(.75)                  # elsewhere: another body, nothing is taken over
        self.assertEqual((matched, module.inherited), ([], 0))


class TwoOfOnePersonTest(unittest.IsolatedAsyncioTestCase):
    """Owner decision 74: a framed photo of 감스트 on the wall is 감스트 too; the real person's track does not lose them
    because the photo holds them."""

    async def frames(self, module):
        from gamst.private_payload import PrivatePoses
        photo = dict(bbox=dict(x=.05, y=.1, width=.3, height=.4), track_id='photo', landmarks=[], keypoint_set='box')
        real = dict(bbox=dict(x=.5, y=.1, width=.3, height=.8), track_id='real', landmarks=[], keypoint_set='box')
        image = np.zeros((400, 400, 3), np.uint8)
        image[:, :200] = (0, 0, 255)          # the photo: P's face colour
        image[:, 200:] = (0, 0, 250)          # the real person: P's face colour too
        found = []
        for ts in range(0, 600, 100):
            value = await module._frame(ts, [dict(photo), dict(real)], image)
            await module.settled()
            found += value['events']
        return found

    @unittest.skipUnless(HAS_CV, 'needs numpy and opencv')
    async def test_a_photo_and_the_person_are_both_bound_when_each_has_its_own_face(self):
        events = await self.frames(tracks_module())
        bound = {item['track_id'] for item in events if item['event'] == 'person.bound' and item['who'] == 'P'}
        self.assertEqual(bound, {'photo', 'real'})
        self.assertFalse([item for item in events if item['event'] == 'person.unbound'])     # neither took P away

    @unittest.skipUnless(HAS_CV, 'needs numpy and opencv')
    async def test_a_weak_face_makes_no_second_track_of_a_person_in_view(self):
        module = tracks_module(face_threshold=.3, face_reject=.2, concurrent_face=.5)
        from gamst.private_payload import PrivatePoses  # noqa: F401
        photo = dict(bbox=dict(x=.05, y=.1, width=.3, height=.4), track_id='photo', landmarks=[], keypoint_set='box')
        other = dict(bbox=dict(x=.5, y=.1, width=.3, height=.8), track_id='other', landmarks=[], keypoint_set='box')
        image = np.zeros((400, 400, 3), np.uint8)
        image[:, :200] = (0, 0, 255)          # P's face: cosine 1
        image[:, 200:] = (0, 230, 100)        # someone else: cosine 0.40 with P's face, above face_threshold 0.3
        events = []
        for ts in range(0, 600, 100):          # P is on the photo first; then someone with a weak P-like face comes in
            value = await module._frame(ts, [dict(photo)] + ([dict(other)] if ts >= 200 else []), image)
            await module.settled()
            events += value['events']
        bound = {item['track_id'] for item in events if item['event'] == 'person.bound' and item['who'] == 'P'}
        self.assertEqual(bound, {'photo'})
        self.assertGreater(module.counts['concurrent_refused'], 0)

    @unittest.skipUnless(HAS_CV, 'needs numpy and opencv')
    async def test_exclusive_keeps_the_old_rule(self):
        events = await self.frames(tracks_module(exclusive=True))
        bound = {item['track_id'] for item in events if item['event'] == 'person.bound' and item['who'] == 'P'}
        self.assertEqual(len(bound), 1)                     # one of the two holds P, the other stays unknown


if __name__ == '__main__':
    unittest.main()
