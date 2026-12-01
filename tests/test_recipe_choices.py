"""How a recipe runs here and now, resolved in one place (gamst/recipes/choices.py): who each person is decided where
(by timing, by what measured better: post -> lanes, realtime -> upstream), the identity models' device, one person on
one track or several (decision 74), the machine budget. The same rules for ``gamst recipe run``, compose_recipe /
validate_request (MCP), the HUD's setup step, the setup plan, get_pipeline and the HUD. Nothing runs a model."""
import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from gamst import recipes
from gamst.recipes import choices
from gamst.recipes.compose import compose, validate_request

from test_compose_recipe import Files

try:
    import cv2  # noqa: F401     (the run reads a video file's frame rate)
except ImportError:
    cv2 = None

MAC = dict(os='darwin', arch='arm64', accelerator='mps', tier='apple-mps')
CUDA = dict(os='linux', arch='x86_64', accelerator='cuda', tier='cuda-ge24gb')


def names(recipe):
    return [item['name'] for item in recipe['modules']]


def chose(resolved):
    return {item['choice']: item['chose'] for item in resolved}


class Identity(unittest.TestCase):
    def setUp(self):
        self.recipe = recipes.with_settings(recipes.load('person-action-count'), ['person_binding.face_threshold=0.15'])

    def test_post_keeps_each_lane_binding_and_realtime_moves_it_upstream(self):
        post = choices.resolve(self.recipe, 'post')
        self.assertEqual(names(post), names(self.recipe))            # the path post measured best on (0.860 / 0.600)
        self.assertEqual(post['identity'], 'lanes')
        layout = post['resolved'][0]
        self.assertEqual((layout['choice'], layout['chose'], layout['by']), ('identity', 'lanes', 'auto: timing=post'))
        self.assertIn('0.860', layout['why'])
        live = choices.resolve(self.recipe, 'realtime')
        self.assertEqual(names(live)[:2], ['person_tracks', 'pose'])
        self.assertNotIn('person_binding', names(live))
        self.assertEqual((live['identity'], live['resolved'][0]['by']), ('upstream', 'auto: timing=realtime'))
        self.assertEqual(names(live['lanes_recipe']), names(self.recipe))      # a pose fallback goes back
        with self.assertRaises(SystemExit):
            choices.resolve(self.recipe, 'later')

    def test_a_flag_then_the_recipe_setting_then_timing(self):
        forced = choices.resolve(self.recipe, 'post', identity='upstream')
        self.assertEqual((forced['identity'], forced['resolved'][0]['by']), ('upstream', 'flag'))
        self.assertEqual(choices.resolve(self.recipe, 'realtime', identity='auto')['identity'], 'upstream')
        saved = recipes.with_settings(self.recipe, ['person_binding.identity=upstream'])
        resolved = choices.resolve(saved, 'post')
        self.assertEqual((resolved['identity'], resolved['resolved'][0]['by']), ('upstream', 'set'))
        tracks = next(item for item in resolved['modules'] if item['name'] == 'person_tracks')
        self.assertNotIn('identity', tracks)       # a choice of the recipe, not a setting the module receives
        lanes = choices.resolve(recipes.with_settings(self.recipe, ['person_binding.identity=lanes']), 'realtime')
        self.assertEqual(lanes['identity'], 'lanes')
        self.assertNotIn('identity', next(item for item in lanes['modules'] if item['name'] == 'person_binding'))
        self.assertEqual(choices.resolve(saved, 'post', identity='lanes')['identity'], 'lanes')     # the flag wins
        with self.assertRaises(SystemExit):
            choices.resolve(recipes.with_settings(self.recipe, ['person_binding.identity=elsewhere']), 'post')

    def test_a_recipe_with_nothing_to_place_is_left_as_it_is(self):
        rotation = recipes.load('coin-flip')
        resolved = choices.resolve(rotation, 'realtime')
        self.assertEqual(names(resolved), names(rotation))
        self.assertNotIn('identity', resolved)
        self.assertEqual(resolved['resolved'], [dict(choice='refinements', chose=[], by='auto', why='none applies')])

    def test_the_refinements_that_apply_are_added_and_listed(self):
        resolved = choices.resolve(self.recipe, 'post')
        applied = ['identity_layout_by_timing', 'body_scale_normalizer', 'hand_score_gate', 'photo_is_person']
        self.assertEqual(chose(resolved['resolved'])['refinements'], applied)      # no movement yet: ready for any rule
        self.assertEqual([item['id'] for item in resolved['refinements']], applied)
        exemplar = next(item for item in resolved['modules'] if item['name'] == 'exemplar')
        self.assertEqual(exemplar['length_unit'], dict(kind='body_scale', k=.2))
        binding = next(item for item in resolved['modules'] if item['name'] == 'person_binding')
        self.assertEqual((binding['exclusive'], binding['concurrent_face']), (False, .5))
        off = choices.resolve(self.recipe, 'post', refine_settings=['refine.photo_is_person=off',
                                                                   'refine.body_scale_normalizer.k=0.25'])
        binding = next(item for item in off['modules'] if item['name'] == 'person_binding')
        self.assertIs(binding['exclusive'], True)                   # off: one person on one track (before decision 74)
        exemplar = next(item for item in off['modules'] if item['name'] == 'exemplar')
        self.assertEqual(exemplar['length_unit']['k'], .25)
        live = choices.resolve(self.recipe, 'realtime')            # the upstream lane keeps the binding's settings
        tracks = next(item for item in live['modules'] if item['name'] == 'person_tracks')
        self.assertEqual((tracks['exclusive'], tracks['concurrent_face']), (False, .5))
        with self.assertRaises(SystemExit):
            choices.resolve(self.recipe, 'post', refine_settings=['refine.nothing=off'])

    def test_the_identity_device_is_chosen_for_the_host_unless_set(self):
        mac = choices.identity_device(self.recipe, hardware=MAC)
        self.assertEqual((mac['chose'], mac['by']), ('coreml/CPUAndGPU', 'auto: Apple silicon'))
        self.assertEqual(choices.identity_device(self.recipe, hardware=CUDA)['chose'], 'cuda')
        cpu = choices.identity_device(recipes.with_settings(self.recipe, ['person_binding.device=cpu']), hardware=MAC)
        self.assertEqual((cpu['chose'], cpu['by']), ('cpu', 'set'))


@unittest.skipIf(cv2 is None, 'opencv is needed to read the video file')
class Run(Files, unittest.TestCase):
    def prepare(self, *argv):
        with open(os.devnull, 'w') as out:
            return recipes.prepare_run(['person-action-count', *argv, '--person', self.path('gamst.json'), '--exemplar',
                                        self.path('move.json')], out=out)

    def test_the_command_line_resolves_by_timing(self):
        post, args = self.prepare('--video', self.path('b.mp4'), '--timing', 'post')
        self.assertEqual((post['identity'], args.timing), ('lanes', 'post'))
        self.assertIn('person_binding', names(post))
        live, _ = self.prepare('--video', self.path('b.mp4'), '--timing', 'realtime')
        self.assertEqual(live['identity'], 'upstream')
        self.assertIn('person_tracks', names(live))
        camera, _ = self.prepare('--camera', '0')
        self.assertEqual(camera['identity'], 'upstream')
        forced, _ = self.prepare('--video', self.path('b.mp4'), '--timing', 'post', '--identity', 'upstream')
        self.assertEqual((forced['identity'], forced['resolved'][0]['by']), ('upstream', 'flag'))
        saved, _ = self.prepare('--camera', '0', '--set', 'person_binding.identity=lanes')
        self.assertEqual((saved['identity'], saved['resolved'][0]['by']), ('lanes', 'set'))


class Budget(unittest.TestCase):
    def test_a_flag_then_the_recipe_then_what_is_set(self):
        from gamst import resources
        with mock.patch.dict(os.environ, {}, clear=False):
            for name in (resources.SHARE_ENV, resources.NICE_ENV, resources.L2_NICE_ENV):
                os.environ.pop(name, None)
            values, choice = choices.resources(dict(name='r'))
            self.assertEqual((values['cpu_share'], values['nice'], values['l2_nice'], choice['by']), (1., 0, 10, 'default'))
            values, choice = choices.resources(dict(name='r', resources=dict(cpu_share=.5, nice=5)))
            self.assertEqual((values['cpu_share'], values['nice'], choice['by']), (.5, 5, 'recipe'))
            values, choice = choices.resources(dict(name='r', resources=dict(cpu_share=.5)), dict(cpu_share=.25, nice=None))
            self.assertEqual((values['cpu_share'], choice['by']), (.25, 'flag'))
            with self.assertRaises(SystemExit):
                choices.resources(dict(name='r', resources=dict(cpu_share=2)))
        for bad in (dict(cpu_share=0), dict(nice=1.5), dict(l2_nice=True), dict(gpu=.5), [1]):
            with self.assertRaises(ValueError, msg=bad):
                choices.check_resources(bad)


class Compose(Files, unittest.TestCase):
    def test_compose_and_validate_say_what_the_run_resolves(self):
        checked = validate_request(self.shotgun())
        self.assertTrue(checked['ok'], checked)
        self.assertEqual(chose(checked['resolved'])['identity'], 'lanes')
        self.assertIn('photo_is_person', chose(checked['resolved'])['refinements'])
        self.assertEqual([item['id'] for item in checked['refinements']['added']],     # the rule measures height
                         ['identity_layout_by_timing', 'body_scale_normalizer', 'photo_is_person'])
        self.assertIn('body_scale_normalizer', [item['id'] for item in checked['refinements']['available']])
        self.assertIn('identity_device', chose(checked['resolved']))
        self.assertIn('resources', chose(checked['resolved']))
        live = validate_request(self.shotgun(inputs=dict(camera=0), timing='realtime'))
        self.assertEqual(chose(live['resolved'])['identity'], 'upstream')
        result = compose(self.shotgun())
        why = {item['capability']: item for item in result['reasons']}
        self.assertEqual(why['identity']['chose'], 'lanes')
        self.assertIn('auto: timing=post', why['identity']['why'])
        self.assertEqual(chose(result['resolved'])['identity'], 'lanes')

    @unittest.skipIf(cv2 is None, 'opencv is needed to read the video file')
    def test_set_and_resources_reach_the_saved_recipe_and_the_run(self):
        out = self.folder / 'out' / 'shotgun.json'
        request = self.shotgun(name='shotgun', set=['person_binding.identity=upstream', 'person_binding.exclusive=true',
                                                    'refine.body_scale_normalizer.k=0.3'],
                               resources=dict(cpu_share=.5, nice=5, l2_nice=15))
        result = compose(request, out=out)
        self.assertTrue(result['ok'], result)
        found = chose(result['resolved'])
        self.assertEqual(found['identity'], 'upstream')
        self.assertEqual(found['resources'], dict(cpu_share=.5, nice=5, l2_nice=15))
        saved = json.loads(out.read_text())
        self.assertEqual(saved['resources'], dict(cpu_share=.5, nice=5, l2_nice=15))
        self.assertEqual(saved['refine'], ['refine.body_scale_normalizer.k=0.3'])
        with open(os.devnull, 'w') as sink:
            recipe, args = recipes.prepare_run(result['run'][3:], out=sink)
        self.assertEqual((recipe['identity'], args.timing), ('upstream', 'post'))
        self.assertEqual(choices.resources(recipe)[1]['by'], 'recipe')
        tracks = next(item for item in recipe['modules'] if item['name'] == 'person_tracks')
        self.assertIs(tracks['exclusive'], True)             # an explicit setting wins over the refinement's
        exemplar = next(item for item in recipe['modules'] if item['name'] == 'exemplar')
        self.assertEqual(exemplar['length_unit']['k'], .3)
        bad = validate_request(self.shotgun(resources=dict(cpu_share=3)))
        self.assertFalse(bad['ok'])
        self.assertIn('resources.cpu_share', bad['missing'][0])
        wrong = validate_request(self.shotgun(set=['person_binding.identity=elsewhere']))
        self.assertFalse(wrong['ok'])
        self.assertIn('identity', wrong['missing'][0])


class Shown(unittest.TestCase):
    def test_the_setup_plan_lists_every_choice_with_its_rule(self):
        rules = choices.rules(recipes.load('person-action-count'))
        self.assertEqual(set(rules), {'identity', 'identity_device', 'resources', 'refinements'})
        self.assertEqual({timing: rule['chose'] for timing, rule in rules['identity']['auto'].items()},
                         dict(post='lanes', realtime='upstream'))
        self.assertTrue(rules['identity']['applies'])
        self.assertIn('runs_on', rules['identity_device'])
        for option in rules.values():
            self.assertTrue(option['about'])
        self.assertIn('body_scale_normalizer', [item['id'] for item in rules['refinements']['available']])
        plan = recipes.plan(recipes.load('person-action-count'))
        self.assertEqual(set(plan['choices']), set(rules))

    def test_the_hud_line(self):
        post = choices.resolve(recipes.load('person-action-count'), 'post')['resolved']
        self.assertEqual(choices.hud_line(post), ('누구인지 레인마다 · 자동: post 측정이 더 정확',
                                                  'identity: lanes (auto: timing=post)'))
        live = choices.resolve(recipes.load('person-action-count'), 'realtime', identity='upstream')['resolved']
        self.assertEqual(choices.hud_line(live)[0], '누구인지 위쪽 한 레인 · 지정')
        self.assertIsNone(choices.hud_line([]))
        try:
            import cv2  # noqa: F401
            import numpy  # noqa: F401
        except ImportError:
            self.skipTest('opencv is needed')
        from gamst.views import CountView
        pipeline = SimpleNamespace(name='x', mode='count', inputs={}, notes=dict(resolved=post),
                                   recipe_context=dict(recipe=dict(modules=[])), modules={},
                                   lost=lambda capability: dict(gaps=0, frames=0), status=lambda: dict(modules={}))
        view = CountView(pipeline, capabilities=())
        text = ' '.join(line for line, _ in view._notes())
        self.assertIn(view._say(*choices.hud_line(post)), text)


if __name__ == '__main__':
    unittest.main()
