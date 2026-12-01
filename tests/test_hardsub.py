"""The hardsub recipe step (gamst/providers/hardsub.py): lines, exporters, the scorer, composition, and the whole step
on a small synthetic video with rendered text (a stand-in recogniser reads it by template), so CI needs no TestBed."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from gamst.providers import hardsub as H
from gamst.eval import hardsub as E

HAS_CV2 = importlib.util.find_spec('cv2') is not None and importlib.util.find_spec('numpy') is not None


def _line(tracker, band, stamp, *readings):
    return tracker.update(band, stamp, [(text, score, rect) for text, score, rect in readings])


BOX = (.3, .8, .7, .9)


class TextTest(unittest.TestCase):
    def test_compact_similarity_and_cer(self):
        self.assertEqual(H.compact(' 부들부들  하구나 '), '부들부들하구나')
        self.assertEqual(H.similarity('부들부들 하구나', '부들부들하구나'), 1.)
        self.assertAlmostEqual(H.similarity('축군데', '북군데'), 2 / 3)
        self.assertAlmostEqual(H.cer('이겨도 ㅈㄹ', '이겨도즈르'), 2 / 5)
        self.assertEqual(H.edit_distance('', 'abc'), 3)
        # decomposed jamo (as some recognisers emit) are the same text after NFC
        self.assertEqual(H.compact('가'), '가')

    def test_region_and_settings_are_checked(self):
        self.assertIsNone(H.parse_region('auto'))
        bands = H.parse_region('bottom;0.1,0.0,0.9,0.2')
        self.assertEqual([band.rect for band in bands], [(0., .66, 1., 1.), (.1, 0., .9, .2)])
        for wrong in ('0.5,0.5,0.4,0.9', '1,2', 'middle'):
            with self.assertRaises(ValueError):
                H.parse_region(wrong)
        self.assertEqual(H.check_settings({'fps': 5, 'drop_numeric': False}), {'fps': 5, 'drop_numeric': False})
        for wrong in ({'fps': 0}, {'nope': 1}, {'drop_numeric': 1}, {'miss_ms': 'x'}):
            with self.assertRaises(ValueError):
                H.check_settings(wrong)


class LineTest(unittest.TestCase):
    def test_identical_and_misread_readings_are_one_line_with_the_most_confident_text(self):
        tracker = H.LineTracker()
        for stamp, text, score in ((0, '맨까ㅅㄲ들', .9), (100, '맨까스끼들', .6), (200, '맨까ㅅㄲ들', .95),
                                   (300, '맨까ㅅㄲ들', .9), (400, '맨까스끼들', .5)):
            self.assertEqual(_line(tracker, 'b', stamp, (text, score, BOX)), [])
        self.assertEqual(_line(tracker, 'b', 500), [])            # missing for less than miss_ms: still open
        ended = _line(tracker, 'b', 1200)
        self.assertEqual(len(ended), 1)
        line = ended[0]
        self.assertEqual((line['start_ms'], line['end_ms'], line['text']), (0, 500, '맨까ㅅㄲ들'))
        self.assertEqual(line['confidence'], .95)
        self.assertEqual(line['frame_ms'], 200)
        self.assertEqual(line['readings'], 5)

    def test_a_different_line_in_the_same_place_starts_a_new_line(self):
        tracker = H.LineTracker()
        for stamp in range(0, 1000, 100):
            _line(tracker, 'b', stamp, ('억까를 해봐도', .99, BOX))
        ended = []
        for stamp in range(1000, 2000, 100):
            ended += _line(tracker, 'b', stamp, ('니네가 아무리', .99, BOX))
        ended += tracker.finish(2000)
        self.assertEqual([(item['text'], item['start_ms'], item['end_ms']) for item in ended],
                         [('억까를 해봐도', 0, 1000), ('니네가 아무리', 1000, 2000)])

    def test_text_revealed_letter_by_letter_stays_one_line(self):
        tracker = H.LineTracker()
        for stamp, text in ((0, '니네가'), (100, '니네가 아'), (200, '니네가 아무리'), (300, '니네가 아무리'),
                            (400, '니네가 아무리')):
            _line(tracker, 'b', stamp, (text, .99, BOX))
        [line] = tracker.finish(500)
        self.assertEqual(line['text'], '니네가 아무리')

    def test_short_unclear_numeric_and_moving_lines_are_left_out(self):
        tracker = H.LineTracker()
        _line(tracker, 'b', 0, ('찰칵', .99, BOX))          # 200 ms: short
        _line(tracker, 'b', 100, ('찰칵', .99, BOX))
        _line(tracker, 'b', 200)                              # gone from 200 ms
        self.assertEqual(_line(tracker, 'b', 500), [])
        for stamp in range(1000, 2000, 100):
            _line(tracker, 'b', stamp, ('89:44', .99, (.0, .0, .1, .05)), ('blur', .3, (.5, .1, .6, .15)))
        for index, stamp in enumerate(range(1000, 2000, 100)):   # a jersey: the box moves every frame
            x = .1 + .02 * index         # each box overlaps the last one, not where it appeared
            _line(tracker, 'c', stamp, ('Team', .99, (x, .4, x + .04, .44)))
        self.assertEqual(tracker.finish(2000), [])
        self.assertEqual(tracker.dropped, {'short': 1, 'numeric': 1, 'unclear': 1, 'moving': 1})

    def test_scene_text_and_small_text_are_left_out(self):
        tracker = H.LineTracker(scene_texts={'Viewer'}, text_heights={'b': .1})
        for stamp in range(0, 1000, 100):
            _line(tracker, 'b', stamp, ('Viewere', .95, (.2, .5, .3, .6)), ('chat line', .95, (.8, .5, .95, .52)),
                  ('subtitle', .95, (.3, .8, .7, .9)))
        self.assertEqual([item['text'] for item in tracker.finish(1000)], ['subtitle'])
        self.assertEqual(tracker.dropped, {'scene_text': 1, 'small': 1})


class ExportTest(unittest.TestCase):
    LINES = [dict(event=H.EVENT, start_ms=1500, end_ms=3250, text='아니 안되지 --> <b>', confidence=.99, band='band0',
                  frame_ms=2000, rect=[.1, .8, .5, .9]),
             dict(event=H.EVENT, start_ms=1000, end_ms=1500, text='살짝 쿵', confidence=.87, band='band0',
                  frame_ms=1100, rect=[.1, .7, .5, .8])]

    def test_srt_vtt_jsonl(self):
        srt = H.to_srt(self.LINES, origin_ms=1000)
        self.assertTrue(srt.startswith('1\n00:00:00,000 --> 00:00:00,500\n살짝 쿵\n\n2\n00:00:00,500 --> 00:00:02,250\n'))
        self.assertNotIn('--> <b>', srt.split('\n')[6])
        vtt = H.to_vtt(self.LINES, origin_ms=1000)
        self.assertTrue(vtt.startswith('WEBVTT\n'))
        self.assertIn('00:00:00.500 --> 00:00:02.250', vtt)
        self.assertIn('&lt;b&gt;', vtt)
        rows = [json.loads(row) for row in H.to_jsonl(self.LINES, '/x/clip.mp4', origin_ms=1000).splitlines()]
        self.assertEqual(set(rows[0]), {'id', 'start', 'end', 'text', 'source_video', 'frame_ts', 'confidence', 'band'})
        self.assertEqual((rows[0]['start'], rows[0]['end'], rows[0]['source_video'], rows[0]['frame_ts']),
                         (0., .5, 'clip.mp4', .1))
        self.assertEqual(rows[0]['id'], json.loads(H.to_jsonl(self.LINES, 'clip.mp4', 1000).splitlines()[0])['id'])
        with tempfile.TemporaryDirectory() as folder:
            written = H.write_outputs(self.LINES, Path(folder) / 'out.srt', 'clip.mp4', 1000)
            self.assertEqual(sorted(Path(path).name for path in written.values()), ['out.jsonl', 'out.srt', 'out.vtt'])
            self.assertEqual(Path(written['jsonl']).read_text(encoding='utf-8').count('\n'), 2)

    def test_event_as_committed_is_bounded_and_marked_untrusted(self):
        event = H._event(dict(self.LINES[0], text='x' * 2000, readings=3))
        self.assertEqual(len(event['text']), 512)
        self.assertEqual(event['content_role'], 'untrusted_observed_text')
        self.assertTrue(event['event_id'].startswith('hardsub:'))


class ScoreTest(unittest.TestCase):
    def test_match_recall_precision_cer_and_timing(self):
        reference = [dict(start=0, end=2, text='억까를 해봐도'), dict(start=0, end=2, text='우린 골 넣지'),
                     dict(start=2, end=4, text='니네가 아무리'), dict(start=5, end=6, text='Siuuu', text_uncertain='u')]
        hypothesis = [dict(start=.1, end=2, text='억까를해봐도'), dict(start=0, end=2.2, text='우린골넣자'),
                      dict(start=2.5, end=3, text='junk'), dict(start=5.1, end=6, text='Siuuuuu')]
        found = E.score(reference, hypothesis)
        self.assertEqual((found['matched'], found['recall'], found['precision']), (3, .75, .75))
        self.assertEqual(found['exact_lines'], 1)
        self.assertAlmostEqual(found['cer_matched'], 1 / 11, places=4)     # Siuuu is not scored for text
        self.assertEqual(found['missed'][0]['text'], '니네가 아무리')
        self.assertAlmostEqual(found['start_error_s']['max'], .1)
        self.assertEqual(E.in_window([dict(start=1, end=2, text='a'), dict(start=9, end=10, text='b')], [0, 5]),
                         [dict(start=1, end=2, text='a')])


class ComposeTest(unittest.TestCase):
    def test_the_built_in_recipe_and_a_composed_one_have_the_hardsub_lane(self):
        from gamst.recipes import load
        from gamst.recipes.compose import compose, validate_request
        from gamst.recipes.parts import PARTS
        recipe = load('hardsub')
        self.assertEqual([item['use'] for item in recipe['modules']], ['hardsub'])
        self.assertEqual(PARTS['hardsub'].role, 'vision.hardsub')
        with tempfile.TemporaryDirectory() as folder:
            video = Path(folder) / 'clip.mp4'
            video.write_bytes(b'\0')
            request = dict(name='subs', inputs=dict(video=str(video)), what=dict(subtitles=dict(region='bottom', fps=5)),
                           timing='post')
            self.assertTrue(validate_request(request)['ok'])
            found = compose(request, out_dir=folder)
            self.assertTrue(found['ok'], found.get('missing'))
            self.assertEqual(found['modules'], ['hardsub'])
            self.assertEqual(found['records'], ['vision.hardsub'])
            item = found['recipe']['modules'][0]
            self.assertEqual((item['region'], item['fps']), ('bottom', 5))
            self.assertEqual(found['run'][found['run'].index('--out') + 1], str(Path(folder) / 'subs'))
            saved = json.loads((Path(folder) / 'subs.json').read_text())
            self.assertEqual(saved['composed']['request']['what'], request['what'])
            plain = compose(dict(request, name='plain', what=dict(subtitles=True)), out_dir=folder)
            self.assertTrue(plain['ok'], plain.get('missing'))
            self.assertEqual(plain['recipe']['modules'][0]['region'], 'auto')
            wrong = validate_request(dict(request, what=dict(subtitles=dict(region='1,2'))))
            self.assertFalse(wrong['ok'])
            self.assertIn('what.subtitles', wrong['missing'][0])

    def test_worker_capability_needs_no_native_packages(self):
        from gamst.provider_profiles import capability
        config = dict(det_path='/m/det.onnx', det_sha256='a' * 64, rec_path='/m/rec.onnx', rec_sha256='b' * 64,
                      language='korean', settings={'fps': 5})
        spec = capability('hardsub.ppocr', config)
        self.assertEqual((spec.id, spec.stateful), ('vision.hardsub', True))
        self.assertNotEqual(spec.version, capability('hardsub.ppocr', dict(config, region='bottom')).version)
        for wrong in (dict(config, det_sha256='A' * 64), dict(config, extra=1), dict(config, settings={'x': 1})):
            with self.assertRaises(ValueError):
                capability('hardsub.ppocr', wrong)

    def test_worker_config_of_a_recipe_item(self):
        class Source:
            live, path, start_s, end_s = False, '/v/clip.mp4', 2.5, 10.
        entry = dict(det_path='/d', det_sha256='a' * 64, rec_path='/r', rec_sha256='b' * 64, language='korean',
                     threads=2, unrelated=1)
        config = H.worker_config(dict(name='hardsub', use='hardsub', fps=10, region='auto', consumes=['camera']),
                                 entry, Source())
        self.assertEqual(config['video'], '/v/clip.mp4')
        self.assertEqual((config['start_ms'], config['end_ms']), (2500, 10000))
        self.assertNotIn('region', config)
        self.assertNotIn('unrelated', config)
        self.assertEqual(config['settings'], {'fps': 10})

    def test_registry_pins_the_weights(self):
        from gamst.crew.registry import ROLES, cv2_distributions
        role = ROLES['vision.hardsub']
        for chosen in role.candidates.values():
            self.assertEqual(chosen.provider_profile, 'hardsub.ppocr')
            self.assertTrue(all(weight.sha256 and weight.url and weight.size_bytes for weight in chosen.weights))
            self.assertEqual(cv2_distributions(chosen.packages), {'opencv-python-headless'})


@unittest.skipUnless(HAS_CV2, 'needs NumPy and OpenCV')
class SyntheticVideoTest(unittest.TestCase):
    """A 12 s video at 10 fps: a moving background, a static logo, a scrolling chat column and four captions of 2 s;
    the stand-in recogniser reads rendered text by template."""
    CAPTIONS = [(1000, 3000, 'FIRST LINE'), (3500, 5500, 'SECOND ONE'), (6000, 8000, 'THIRD TEXT'),
                (8500, 10500, 'LAST WORDS')]
    SIZE = (360, 640)

    @classmethod
    def setUpClass(cls):
        import cv2
        import numpy as np
        cls.cv2, cls.np = cv2, np
        height, width = cls.SIZE
        frames = []
        for index in range(120):
            stamp = index * 100
            column = np.linspace(0, 150, width, dtype=np.float32)
            image = np.repeat(((column + index * 3) % 150)[None, :], height, axis=0).astype(np.uint8)
            image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
            cv2.putText(image, 'LOGO', (12, 30), cv2.FONT_HERSHEY_SIMPLEX, .7, (255, 255, 255), 2)
            for row in range(6):         # a chat column: six small stacked lines that scroll every second
                cv2.putText(image, f'user{(stamp // 1000 + row) % 9} hi', (500, 80 + row * 18),
                            cv2.FONT_HERSHEY_SIMPLEX, .4, (255, 255, 255), 1)
            for start, end, text in cls.CAPTIONS:
                if start <= stamp < end:
                    cv2.putText(image, text, (150, 320), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (255, 255, 255), 3)
            frames.append(image)
        cls.folder = tempfile.TemporaryDirectory()
        cls.video = str(Path(cls.folder.name) / 'synthetic.mp4')
        writer = cv2.VideoWriter(cls.video, cv2.VideoWriter_fourcc(*'mp4v'), 10, (width, height))
        if not writer.isOpened():
            raise unittest.SkipTest('this OpenCV cannot write mp4v')
        for image in frames:
            writer.write(image)
        writer.release()

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def _engine(self):
        return _TemplateEngine(self.cv2, self.np, [text for _, _, text in self.CAPTIONS] + ['LOGO'] +
                               [f'user{index} hi' for index in range(9)])

    def test_bands_lines_times_and_ocr_saved(self):
        engine = self._engine()
        lines, summary = H.run_file(self.video, engine, max_hold_ms=5000)
        self.assertEqual(len(summary['bands']), 1, summary)
        band = summary['bands'][0]['rect']
        self.assertGreater(band[1], .7)              # the bottom: the logo and the chat column are not bands
        reasons = ' '.join(item['reason'] for item in summary['rejected'])
        self.assertIn('panel', reasons)
        self.assertEqual([line['text'] for line in lines], [text for _, _, text in self.CAPTIONS])
        for line, (start, end, _) in zip(lines, self.CAPTIONS):
            self.assertLessEqual(abs(line['start_ms'] - start), 100)
            self.assertLessEqual(abs(line['end_ms'] - end), 100)
        gate = summary['gate']
        self.assertEqual(gate['frames'], 120)
        # the gate recognises far fewer boxes than OCR on every frame would (4 captions x 20 frames)
        self.assertLess(gate['recognitions'], 30, gate)
        self.assertLess(gate['detections'], gate['frames'])

    def test_a_given_region_skips_discovery(self):
        engine = self._engine()
        lines, summary = H.run_file(self.video, engine, region='0,0.75,1,1')
        self.assertEqual(summary['discovery']['frames'], 0)
        self.assertEqual([line['text'] for line in lines], [text for _, _, text in self.CAPTIONS])

    def test_live_bands_are_found_while_frames_arrive(self):
        hardsub = H.Hardsub(self._engine(), max_hold_ms=5000)
        lines, last = [], 0
        for stamp, image in H.read_file(self.video, 10):
            lines += hardsub.process(stamp, image)
            last = stamp
        lines += hardsub.finish(last + 100)
        self.assertEqual(len(hardsub.bands), 1)
        # a band needs three fresh lines first: the captions shown before it was found are not read
        self.assertEqual([line['text'] for line in lines][-1], 'LAST WORDS')
        self.assertLessEqual(hardsub.discovery['frames'], hardsub.settings['discover_max'])

    def test_the_worker_provider_reports_bands_lines_and_a_summary(self):
        from gamst.plugins import InputFrame
        context = H.HardsubContext(H.Hardsub(self._engine(), region='bottom'),
                                   H.capability('a' * 64, 'b' * 64, region='bottom'))
        values = []
        for stamp, image in H.read_file(self.video, 10):
            value = context.process(InputFrame(image, 'video', 10_000 + stamp))
            if value is not None:
                values.append(context.spec.validate(value))
        values.append(context.spec.validate(context.finish()))
        self.assertIn('bands', values[0])
        events = [event for value in values for event in value['events']]
        self.assertEqual([event['text'] for event in events], [text for _, _, text in self.CAPTIONS])
        self.assertEqual(events[0]['start_ms'], 11_000)
        self.assertIn('gate', values[-1]['summary'])


class _TemplateEngine:
    """A stand-in for PP-OCR on rendered text: boxes are runs of white pixels, text is the best-matching template."""

    def __init__(self, cv2, np, texts):
        self.cv2, self.np = cv2, np
        self.templates = {}
        for text in texts:
            for scale, thickness in ((1.1, 3), (.7, 2), (.4, 1)):
                canvas = np.zeros((80, 900), np.uint8)
                cv2.putText(canvas, text, (5, 50), cv2.FONT_HERSHEY_SIMPLEX, scale, 255, thickness)
                self.templates[(text, scale)] = self._shape(canvas > 200)

    def _shape(self, mask):
        ys, xs = self.np.nonzero(mask)
        if not len(xs):
            return None
        crop = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(self.np.uint8) * 255
        return self.cv2.resize(crop, (160, 24), interpolation=self.cv2.INTER_AREA) > 100

    def detect(self, image, min_side=1.):
        cv2, np = self.cv2, self.np
        mask = (image.min(axis=2) > 200).astype(np.uint8)
        grown = cv2.dilate(mask, np.ones((3, 15), np.uint8))
        count, _, stats, _ = cv2.connectedComponentsWithStats(grown)
        quads = []
        for x, y, w, h, area in stats[1:count]:
            if area < 20:
                continue
            quads.append([[x, y], [x + w, y], [x + w, y + h], [x, y + h]])
        return quads

    def recognize(self, image, quad):
        np = self.np
        xs, ys = [int(point[0]) for point in quad], [int(point[1]) for point in quad]
        crop = image[max(0, min(ys)):max(ys), max(0, min(xs)):max(xs)]
        if crop.size == 0:
            return '', 0.
        shape = self._shape(crop.min(axis=2) > 200)
        if shape is None:
            return '', 0.
        best, score = '', 0.
        for (text, _), template in self.templates.items():
            if template is None:
                continue
            agree = float((shape & template).sum()) / max(1, float((shape | template).sum()))
            if agree > score:
                best, score = text, agree
        return best, min(1., .5 + score)


if __name__ == '__main__':
    unittest.main()
