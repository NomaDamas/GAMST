"""The criteria that were hard-coded and are now rule refinements (gamst/rules/refinements/): the identity layout by
timing, the RTMW hand-joint raw-score gate, the upstream crop scale (and, from before, decision 74's photo rule). Each:
on by default and reproducing the old settings exactly, off and parameters, when it applies, order and conflicts. And
the golden check: composed recipes with no flags resolve to the same module settings as Main before the conversion
(``fixtures/resolved_recipes_main_7f7ab3d.json``). No model runs."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from gamst import recipes
from gamst.recipes import choices
from gamst.rules import refinements as R

FIXTURE = Path(__file__).parent / 'fixtures' / 'resolved_recipes_main_7f7ab3d.json'
CONSENT = dict(statement='P consented to face matching in this test', recorded_ms=1)
# a rule that measures lengths (height and its rate) and reads a hand (hand_open): every refinement applies to it
SLAM = {"channels": "vision.pose_channels", "steps": [
    {"when": {"measure": {"height": ["right_wrist", "right_shoulder"]}, "op": "gt", "value": 0.0}},
    {"when": {"all": [{"measure": {"rate": {"height": ["right_wrist", "right_shoulder"]}}, "op": "lt", "value": -3},
                      {"measure": {"hand_open": "right"}, "op": "lt", "value": 1.2}]}, "within_ms": 300}], "margin": 0}
ANGLE_ONLY = dict(channels='vision.pose_channels', margin=0, steps=[
    dict(when=dict(measure=dict(angle=['right_shoulder', 'right_elbow', 'right_wrist']), op='gt', value=150))])
FINGER = dict(channels='vision.pose_channels', margin=0, steps=[
    dict(when=dict(measure=dict(rate=dict(height=['right_index_tip', 'right_shoulder'])), op='gt', value=1))])


def module(recipe, use):
    return next(item for item in recipe['modules'] if item['use'] == use)


def chose(resolved):
    return {item['choice']: item for item in resolved['resolved']}


def person(name='감스트', faces=3):
    return dict(kind='person', name=name, consent=CONSENT, face_model='face', body_model='body',
                face=[[1., 0., 0.] for _ in range(faces)], body=[], session=None,
                samples=[dict(source='image', persons=1, face=True, body=False) for _ in range(max(faces, 1))])


def resolved_recipes():
    """What three composed recipes (a movement; a person and a movement; words) resolve to with no flags, for post and
    realtime, through the run's own path (``gamst recipe run``'s options -> ``choices.resolve``). Paths are ``<tmp>``.
    The fixture was written by this function on Main 7f7ab3d (before the conversion)."""
    from gamst.recipes.compose import compose
    folder = Path(tempfile.mkdtemp())
    try:
        (folder / 'b.mp4').write_bytes(b'\x00\x00\x00\x18ftypmp42' + bytes(64))
        (folder / 'a.wav').write_bytes(b'RIFF' + bytes(64))
        (folder / 'gamst.json').write_text(json.dumps(person()))
        (folder / 'move.json').write_text(json.dumps(dict(kind='exemplar', format=2, label='slam', mode='rule', rule=SLAM,
                                                          text='slam')))
        path = lambda name: str(folder / name)      # noqa: E731
        requests = dict(
            movement=dict(inputs=dict(video=path('b.mp4')), what=dict(movement=dict(exemplar=path('move.json'))),
                          mode='count'),
            person_movement=dict(inputs=dict(video=path('b.mp4')), who=dict(name='감스트', person=path('gamst.json')),
                                 what=dict(movement=dict(exemplar=path('move.json'))), mode='count'),
            words=dict(inputs=dict(audio=path('a.wav')), what=dict(words=['뽀또'])))
        found = {}
        for name, request in requests.items():
            for timing in ('post', 'realtime'):
                result = compose(dict(request, timing=timing), out_dir=folder / 'recipes')
                assert result['ok'], (name, result)
                argv = [result['saved']['recipe'], *[value for value in result['run'][4:] if value != '--headless']]
                parser, _ = recipes._parser()
                recipe = recipes._customised(parser, parser.parse_args(['run', *argv]))
                identity = next((dict(item) for item in recipe.get('resolved', ()) if item['choice'] == 'identity'),
                                None)
                text = json.dumps(dict(modules=recipe['modules'], identity=recipe.get('identity'),
                                       identity_choice=identity, inputs=recipe['inputs'],
                                       lanes_modules=(recipe.get('lanes_recipe') or {}).get('modules')),
                                  ensure_ascii=False, sort_keys=True)
                found[f'{name}/{timing}'] = json.loads(text.replace(str(folder), '<tmp>'))
        return found
    finally:
        shutil.rmtree(folder, ignore_errors=True)


# The keys a converted refinement now writes, with the built-in default each replaced (what the part used when the key
# was absent): the effective settings of a module are its keys with these filled in.
def builtin_defaults():
    from gamst.providers.rtmw_pose import HAND_MIN_RAW_SCORE, UPSTREAM_BOX_SCALE
    return {('exemplar', 'hand_min_raw_score'): HAND_MIN_RAW_SCORE, ('rtmw-pose', 'crop_scale'): UPSTREAM_BOX_SCALE}


def effective(item):
    filled = dict(item)
    for (use, key), value in builtin_defaults().items():
        if item.get('use') == use:
            filled.setdefault(key, value)
    return filled


class Golden(unittest.TestCase):
    """A composed recipe with no flags resolves to exactly the module settings it resolved to before this branch."""

    @classmethod
    def setUpClass(cls):
        try:
            import gamst.providers.rtmw_pose  # noqa: F401
        except ImportError as error:        # pragma: no cover (numpy-free installs import it too)
            raise unittest.SkipTest(f'rtmw_pose: {error}')
        cls.before = json.loads(FIXTURE.read_text())
        cls.now = resolved_recipes()

    def test_the_same_recipes_and_choices(self):
        self.assertEqual(set(self.now), {'movement/post', 'movement/realtime', 'person_movement/post',
                                         'person_movement/realtime', 'words/post', 'words/realtime'})
        self.assertEqual(set(self.now), set(self.before))
        for case, before in self.before.items():
            now = self.now[case]
            for key in ('identity', 'identity_choice', 'inputs'):
                self.assertEqual(now[key], before[key], f'{case}: {key}')
            for group in ('modules', 'lanes_modules'):
                self.assertEqual([item['name'] for item in now[group] or ()],
                                 [item['name'] for item in before[group] or ()], f'{case}: {group}')

    def test_the_same_effective_module_settings(self):
        for case, before in self.before.items():
            for group in ('modules', 'lanes_modules'):
                for old, new in zip(before[group] or (), self.now[case][group] or ()):
                    self.assertEqual(effective(new), effective(old), f'{case}: {group} {old["name"]}')

    def test_only_the_converted_defaults_are_now_written_out(self):
        written = set()
        for case, before in self.before.items():
            for group in ('modules', 'lanes_modules'):
                for old, new in zip(before[group] or (), self.now[case][group] or ()):
                    self.assertTrue(set(old) <= set(new), f'{case}: {old["name"]} lost a key')
                    for key in set(new) - set(old):
                        written.add((new['use'], key))
                        self.assertEqual(new[key], builtin_defaults()[(new['use'], key)], f'{case}: {key}')
        self.assertEqual(written, set(builtin_defaults()))        # both written somewhere, nothing else
        self.assertFalse(any('crop_scale' in item for item in self.now['movement/post']['modules']))   # lanes: no crop
        self.assertEqual([item['use'] for item in self.now['words/post']['modules']],
                         [item['use'] for item in self.before['words/post']['modules']])


class IdentityLayoutByTiming(unittest.TestCase):
    def setUp(self):
        self.recipe = recipes.load('person-action-count')
        self.rule = R.registry()['identity_layout_by_timing']

    def test_default_on_is_the_old_automatic_rule(self):
        from gamst.rules.refinements.identity_layout_by_timing import LAYOUT_BY_TIMING
        self.assertTrue(self.rule.default_on)
        self.assertEqual(self.rule.params, dict(post='lanes', realtime='upstream'))
        self.assertIs(choices.LAYOUT_BY_TIMING, LAYOUT_BY_TIMING)       # one table, read by the choice and the setup plan
        for timing, (layout, why) in LAYOUT_BY_TIMING.items():
            resolved = choices.resolve(self.recipe, timing)
            self.assertEqual(chose(resolved)['identity'], dict(choice='identity', chose=layout,
                                                               by=f'auto: timing={timing}', why=why))
            self.assertEqual(resolved['identity'], layout)
            preview, refined = choices.preview(self.recipe, timing)
            self.assertEqual(preview[0], chose(resolved)['identity'])        # compose / validate / HUD say the same
            self.assertIn('identity_layout_by_timing', [item['id'] for item in refined['added']])
            self.assertEqual(choices.identity_layout(self.recipe, timing), chose(resolved)['identity'])

    def test_off_and_parameters(self):
        off = choices.resolve(self.recipe, 'realtime', refine_settings=['refine.identity_layout_by_timing=off'])
        self.assertEqual(off['identity'], 'lanes')                  # each pose lane binds: the path before upstream
        self.assertTrue(chose(off)['identity']['by'].startswith('off'))
        self.assertIn('person_binding', [item['name'] for item in off['modules']])
        self.assertNotIn('identity', module(off, 'person-binding'))
        self.assertEqual(choices.hud_line(off['resolved'])[0], '누구인지 레인마다 · 지정')
        swapped = choices.resolve(self.recipe, 'post', refine_settings=['refine.identity_layout_by_timing.post=upstream'])
        self.assertEqual((swapped['identity'], chose(swapped)['identity']['by']), ('upstream', 'set'))
        self.assertIn('refine.identity_layout_by_timing.post=upstream', chose(swapped)['identity']['why'])
        with self.assertRaises(SystemExit):
            choices.resolve(self.recipe, 'post', refine_settings=['refine.identity_layout_by_timing.post=sideways'])

    def test_a_flag_and_a_setting_still_win(self):
        for settings in ((), ['refine.identity_layout_by_timing.realtime=upstream'],
                         ['refine.identity_layout_by_timing=off']):
            forced = choices.resolve(self.recipe, 'realtime', identity='lanes', refine_settings=settings)
            self.assertEqual((forced['identity'], chose(forced)['identity']['by']), ('lanes', 'flag'), settings)
            forced = choices.resolve(self.recipe, 'post', identity='upstream', refine_settings=settings)
            self.assertEqual((forced['identity'], chose(forced)['identity']['by']), ('upstream', 'flag'), settings)
        saved = recipes.with_settings(self.recipe, ['person_binding.identity=upstream'])
        for settings in ((), ['refine.identity_layout_by_timing.post=lanes'], ['refine.identity_layout_by_timing=off']):
            resolved = choices.resolve(saved, 'post', refine_settings=settings)
            self.assertEqual((resolved['identity'], chose(resolved)['identity']['by']), ('upstream', 'set'), settings)
        self.assertEqual(choices.resolve(saved, 'post', identity='lanes')['identity'], 'lanes')    # the flag over set
        auto = recipes.with_settings(self.recipe, ['person_binding.identity=auto'])
        self.assertEqual(chose(choices.resolve(auto, 'realtime'))['identity']['by'], 'auto: timing=realtime')

    def test_when_it_applies(self):
        self.assertIn('timing post', self.rule.applies_when(self.recipe, dict(timing='post')))
        self.assertTrue(self.rule.applies_when(self.recipe, dict(timing='realtime')))
        self.assertIsNone(self.rule.applies_when(self.recipe, dict(timing='later')))
        self.assertIsNone(self.rule.applies_when(recipes.load('coin-flip'), dict(timing='post')))
        set_already = recipes.with_settings(self.recipe, ['person_binding.identity=lanes'])
        self.assertIsNone(self.rule.applies_when(set_already, dict(timing='realtime')))     # a chosen layout wins
        mediapipe = recipes.with_pose(self.recipe, 'mediapipe.pose_full')
        self.assertIsNone(self.rule.applies_when(mediapipe, dict(timing='realtime')))     # no upstream boxes to crop
        with self.assertRaises(SystemExit):
            choices.resolve(self.recipe, 'later')


class HandScoreGate(unittest.TestCase):
    def setUp(self):
        self.recipe = recipes.load('person-action-count')
        self.rule = R.registry()['hand_score_gate']

    def test_default_on_is_the_old_constant(self):
        from gamst.providers.rtmw_pose import HAND_MIN_RAW_SCORE
        self.assertTrue(self.rule.default_on)
        self.assertEqual(self.rule.params, dict(min_raw=HAND_MIN_RAW_SCORE))
        resolved = choices.resolve(self.recipe, 'post', movement=dict(rule=SLAM))
        self.assertEqual(module(resolved, 'exemplar')['hand_min_raw_score'], HAND_MIN_RAW_SCORE)
        pose = rtmw_pose_with_hand(raw_score=2.9)
        from gamst.providers.pose_exemplar import body_points, raw_score_gates
        mapping = hand_mapping()
        self.assertEqual(raw_score_gates(pose, mapping, 3.), raw_score_gates(pose, mapping, None))   # the same gate
        self.assertNotIn('right_hand_wrist', body_points(pose['landmarks'], mapping, min_visibility=.3,
                                                         raw_gates=raw_score_gates(pose, mapping, 3.)))

    def test_off_and_parameters(self):
        from gamst.providers.pose_exemplar import ExemplarEvents, body_points, check_hand_gate, raw_score_gates
        mapping = hand_mapping()
        off = choices.resolve(self.recipe, 'post', refine_settings=['refine.hand_score_gate=off'],
                              movement=dict(rule=SLAM))
        self.assertIs(module(off, 'exemplar')['hand_min_raw_score'], False)       # hands by visibility, as the body
        pose = rtmw_pose_with_hand(raw_score=2.9)
        self.assertIsNone(raw_score_gates(pose, mapping, False))
        self.assertIn('right_hand_wrist', body_points(pose['landmarks'], mapping, min_visibility=.3,
                                                      raw_gates=raw_score_gates(pose, mapping, False)))
        counter = ExemplarEvents(hand_min_raw_score=False)
        self.assertIs(counter.hand_min_raw_score, False)
        self.assertIs(counter._defaults['hand_min_raw_score'], False)      # every per-track counter and fork keeps it
        self.assertIsNone(ExemplarEvents()._defaults.get('hand_min_raw_score'))
        tuned = choices.resolve(self.recipe, 'post', refine_settings=['refine.hand_score_gate.min_raw=4'])
        self.assertEqual(module(tuned, 'exemplar')['hand_min_raw_score'], 4.)
        own = recipes.with_settings(self.recipe, ['exemplar.hand_min_raw_score=2.5'])
        for settings in ((), ['refine.hand_score_gate=off'], ['refine.hand_score_gate.min_raw=4']):
            self.assertEqual(module(choices.resolve(own, 'post', refine_settings=settings), 'exemplar')
                             ['hand_min_raw_score'], 2.5, settings)          # an explicit setting wins
        with self.assertRaises(SystemExit):
            choices.resolve(self.recipe, 'post', refine_settings=['refine.hand_score_gate.min_raw="high"'])
        for wrong in (-1, float('nan'), True, 'x'):
            with self.assertRaises(ValueError, msg=wrong):
                check_hand_gate(wrong)
        self.assertEqual(check_hand_gate('3.5'), 3.5)

    def test_when_it_applies(self):
        from gamst.rules.refinements import hand_score_gate as gate
        context = lambda rule: dict(movement=dict(rule=rule))     # noqa: E731
        self.assertIn('hand', self.rule.applies_when(self.recipe, context(SLAM)))
        self.assertTrue(self.rule.applies_when(self.recipe, context(FINGER)))       # a hand joint, through a rate
        self.assertIsNone(self.rule.applies_when(self.recipe, context(ANGLE_ONLY)))
        self.assertIsNone(self.rule.applies_when(self.recipe, dict(movement=dict(positives=[]))))   # examples only
        self.assertTrue(self.rule.applies_when(self.recipe, {}))       # the movement comes later: ready for it
        self.assertIsNone(self.rule.applies_when(recipes.load('coin-flip'), {}))
        sapiens = recipes.with_pose(self.recipe, 'sapiens2.1b')
        self.assertEqual(module(sapiens, 'exemplar')['source'], 'sapiens2')
        self.assertIsNone(self.rule.applies_when(sapiens, {}))
        _, added, skipped = R.augment(self.recipe, dict(timing='post', movement=dict(rule=ANGLE_ONLY)))
        self.assertNotIn('hand_score_gate', [item['id'] for item in added])
        self.assertIn(dict(id='hand_score_gate', why='does not apply to this recipe'), skipped)
        self.assertTrue(gate.reads_hands(SLAM) and gate.reads_hands(FINGER) and not gate.reads_hands(ANGLE_ONLY))


def hand_mapping():
    """RTMW's body and hand joints, as an exemplar reads them for a rule that reads hands."""
    from gamst.providers.pose_exemplar import keypoint_reading
    return keypoint_reading(dict(keypoint_set='coco_wholebody133'), hands=True)[0]


def rtmw_pose_with_hand(raw_score):
    """An RTMW pose whose right hand wrist is visible by its clipped score (1) but has the given raw score."""
    landmarks = [dict(x=.5, y=.5, visibility=1., raw_score=9.) for _ in range(133)]
    from gamst.providers.pose_exemplar import COCO_WHOLEBODY_HANDS
    landmarks[COCO_WHOLEBODY_HANDS['right_hand_wrist']] = dict(x=.5, y=.5, visibility=1., raw_score=raw_score)
    return dict(keypoint_set='coco_wholebody133', landmarks=landmarks)


class PoseCropScale(unittest.TestCase):
    def setUp(self):
        self.recipe = recipes.load('person-action-count')
        self.rule = R.registry()['pose_crop_scale']

    def test_default_on_is_the_old_built_in_scale_on_the_upstream_path_only(self):
        try:
            from gamst.providers.rtmw_pose import RTMWPosePlugin, UPSTREAM_BOX_SCALE
        except ImportError as error:        # pragma: no cover
            self.skipTest(f'rtmw_pose: {error}')
        self.assertEqual(self.rule.params, dict(scale=UPSTREAM_BOX_SCALE))
        live = choices.resolve(self.recipe, 'realtime')
        self.assertEqual(module(live, 'rtmw-pose')['crop_scale'], UPSTREAM_BOX_SCALE)
        self.assertNotIn('crop_scale', module(choices.resolve(self.recipe, 'post'), 'rtmw-pose'))   # lanes: no crop
        entry = dict(box=(.2, .3, .4, .7))
        crop = lambda scale: RTMWPosePlugin._crop_box(type('P', (), dict(crop_scale=scale))(), entry)   # noqa: E731
        self.assertEqual(crop(1.25), crop(UPSTREAM_BOX_SCALE))
        self.assertEqual(RTMWPosePlugin._crop_box(object(), entry), crop(1.25))        # a module without the setting

    def test_off_and_parameters(self):
        off = choices.resolve(self.recipe, 'realtime', refine_settings=['refine.pose_crop_scale=off'])
        self.assertEqual(module(off, 'rtmw-pose')['crop_scale'], 1.)        # the upstream box as it is
        tuned = choices.resolve(self.recipe, 'realtime', refine_settings=['refine.pose_crop_scale.scale=1.1'])
        self.assertEqual(module(tuned, 'rtmw-pose')['crop_scale'], 1.1)
        own = recipes.with_settings(self.recipe, ['pose.crop_scale=1.5'])
        for settings in ((), ['refine.pose_crop_scale=off'], ['refine.pose_crop_scale.scale=1.1']):
            self.assertEqual(module(choices.resolve(own, 'realtime', refine_settings=settings), 'rtmw-pose')
                             ['crop_scale'], 1.5, settings)
        with self.assertRaises(SystemExit):
            choices.resolve(self.recipe, 'realtime', refine_settings=['refine.pose_crop_scale.scale=2.5'])

    def test_when_it_applies_and_the_order_after_the_layout(self):
        upstream = recipes.with_settings(self.recipe, ['person_binding.identity=upstream'])
        self.assertIn('upstream', self.rule.applies_when(upstream, {}))
        self.assertIsNone(self.rule.applies_when(self.recipe, {}))         # no layout yet: lanes
        self.assertIsNone(self.rule.applies_when(recipes.with_settings(self.recipe, ['person_binding.identity=lanes']),
                                                 {}))
        placed = choices.resolve(self.recipe, 'realtime')
        self.assertTrue(self.rule.applies_when(placed, {}))                # a recipe already placed upstream
        self.assertIsNone(self.rule.applies_when(recipes.load('coin-flip'), {}))
        order = list(R.registry())
        self.assertLess(order.index('identity_layout_by_timing'), order.index('pose_crop_scale'))
        # the layout decided before it is what it reads: the timing rule off -> lanes -> no crop
        lanes = choices.resolve(self.recipe, 'realtime', refine_settings=['refine.identity_layout_by_timing=off'])
        self.assertNotIn('crop_scale', module(lanes, 'rtmw-pose'))
        self.assertIn(dict(id='pose_crop_scale', why='does not apply to this recipe'), lanes['refinements_skipped'])
        forced = choices.resolve(self.recipe, 'post', identity='upstream')    # the flag is seen by the refinements
        self.assertEqual(module(forced, 'rtmw-pose')['crop_scale'], 1.25)


class Composition(unittest.TestCase):
    def test_order_conflicts_and_conversions(self):
        found = R.registry(reload=True)
        self.assertEqual([(ident, item.order) for ident, item in found.items()],
                         [('identity_layout_by_timing', 5), ('body_scale_normalizer', 10), ('hand_score_gate', 20),
                          ('pose_crop_scale', 30), ('photo_is_person', 50)])
        for item in found.values():
            self.assertTrue(set(item.conflicts) <= set(found), item.id)
            self.assertTrue(item.evidence.get('doc') and item.evidence.get('numbers'), item.id)
            self.assertIn('in_sample', item.evidence)
        converted = {ident: item.converted_from for ident, item in found.items() if item.converted_from}
        self.assertEqual(set(converted), {'identity_layout_by_timing', 'hand_score_gate', 'pose_crop_scale',
                                          'photo_is_person'})
        self.assertTrue(all(found[ident].when_off is not None for ident in converted))    # off says what it means
        self.assertTrue(all(found[ident].default_on for ident in converted))          # converted: on, as before
        # every default composes: no two declared conflicts are on together, at either timing
        recipe = recipes.load('person-action-count')
        for timing in ('post', 'realtime'):
            _, added, _ = R.augment(recipe, dict(timing=timing, movement=dict(rule=SLAM)))
            self.assertEqual([item['id'] for item in added],
                             ['identity_layout_by_timing', 'body_scale_normalizer', 'hand_score_gate']
                             + (['pose_crop_scale'] if timing == 'realtime' else []) + ['photo_is_person'])
        everything_off = [f'refine.{ident}=off' for ident in found]
        resolved = choices.resolve(recipe, 'realtime', refine_settings=everything_off, movement=dict(rule=SLAM))
        self.assertEqual(resolved['refinements'], [])
        self.assertEqual(resolved['identity'], 'lanes')
        self.assertIs(module(resolved, 'exemplar')['hand_min_raw_score'], False)
        self.assertNotIn('length_unit', module(resolved, 'exemplar'))


if __name__ == '__main__':
    unittest.main()
