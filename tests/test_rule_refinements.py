"""Rule refinements ("rule skills", gamst/rules/refinements/): measured criteria GAMST adds to a recipe by itself when
they apply, in order, overridable with refine.<id>=off|on and refine.<id>.<param>=VALUE, never two that conflict; and
the first one, the body-scale length unit of movement rules. No model runs."""
import math
import unittest

from gamst import recipes
from gamst.providers.movement_rule import BOX_HEIGHT, RuleScorer, check_length_unit
from gamst.rules import refinements as R

PUNCH = dict(channels='vision.pose_channels', margin=0, steps=[
    dict(when=dict(measure=dict(distance=['right_wrist', 'right_shoulder']), op='gt', value=1.0))])
ANGLE_ONLY = dict(channels='vision.pose_channels', margin=0, steps=[
    dict(when=dict(measure=dict(angle=['right_shoulder', 'right_elbow', 'right_wrist']), op='gt', value=150))])


def fake(ident, order, *, on=True, conflicts=(), applies=True, key=None):
    return R.Refinement(id=ident, about=ident, applies_when=lambda recipe, context: 'yes' if applies else None,
                        transform=lambda recipe, params, context: dict(recipe, trail=[*recipe.get('trail', ()),
                                                                                       (ident, params.get('p'))]),
                        params=dict(p=1), default_on=on, order=order, conflicts=conflicts)


class Registry(unittest.TestCase):
    def test_every_module_with_a_refinement_is_loaded_in_order(self):
        found = R.registry(reload=True)
        self.assertEqual(list(found), ['identity_layout_by_timing', 'body_scale_normalizer', 'hand_score_gate',
                                       'pose_crop_scale', 'photo_is_person'])
        for refinement in found.values():
            self.assertTrue(refinement.about and refinement.evidence.get('doc'), refinement.id)
            self.assertIn('in_sample', refinement.evidence)
        self.assertTrue(found['body_scale_normalizer'].default_on)
        self.assertEqual(found['body_scale_normalizer'].params, dict(k=.2))
        described = {item['id']: item for item in R.available()}
        self.assertEqual(described['photo_is_person']['converted_from'],
                         'person_binding defaults exclusive=False, concurrent_face=0.5')

    def test_composition_order_settings_and_conflicts(self):
        known = {item.id: item for item in sorted([fake('late', 20), fake('early', 10), fake('never', 5, applies=False),
                                                   fake('quiet', 15, on=False)], key=lambda item: item.order)}
        recipe, added, skipped = R.augment(dict(modules=[]), {}, (), known)
        self.assertEqual(recipe['trail'], [('early', 1), ('late', 1)])
        self.assertEqual([item['id'] for item in added], ['early', 'late'])
        self.assertEqual({item['id']: item['why'] for item in skipped},
                         dict(never='does not apply to this recipe', quiet='off by default'))
        recipe, added, _ = R.augment(dict(modules=[]), {}, ['refine.quiet.p=7', 'refine.early=off'], known)
        self.assertEqual(recipe['trail'], [('quiet', 7), ('late', 1)])      # a parameter turns it on
        self.assertEqual(next(item for item in added if item['id'] == 'quiet')['by'], 'set')
        for wrong in (['refine.nope=off'], ['refine.early.q=1'], ['refine.early=maybe'], ['early=off']):
            with self.assertRaises(ValueError, msg=wrong):
                R.augment(dict(modules=[]), {}, wrong, known)
        clash = dict(a=fake('a', 1, conflicts=('b',)), b=fake('b', 2))
        with self.assertRaises(ValueError) as caught:
            R.augment(dict(modules=[]), {}, (), clash)
        self.assertIn('refine.b=off', str(caught.exception))
        recipe, added, _ = R.augment(dict(modules=[]), {}, ['refine.b=off'], clash)
        self.assertEqual([item['id'] for item in added], ['a'])

    def test_split_settings(self):
        self.assertEqual(R.split_settings(['pose.batch=4', 'refine.x=off']), (['pose.batch=4'], ['refine.x=off']))


class BodyScale(unittest.TestCase):
    def setUp(self):
        self.recipe = recipes.load('person-action-count')

    def exemplar(self, recipe):
        return next(item for item in recipe['modules'] if item['use'] == 'exemplar')

    def test_it_applies_to_rules_that_measure_lengths_only(self):
        refinement = R.registry()['body_scale_normalizer']
        self.assertIn('distance', refinement.applies_when(self.recipe, dict(movement=dict(rule=PUNCH))))
        rated = dict(PUNCH, steps=[dict(when=dict(measure=dict(rate=dict(height=['right_wrist', 'right_shoulder'])),
                                                  op='lt', value=-3))])
        self.assertIn('height', refinement.applies_when(self.recipe, dict(movement=dict(rule=rated))))
        self.assertIsNone(refinement.applies_when(self.recipe, dict(movement=dict(rule=ANGLE_ONLY))))
        self.assertIsNone(refinement.applies_when(self.recipe, dict(movement=dict(positives=[]))))    # examples only
        self.assertTrue(refinement.applies_when(self.recipe, {}))       # the movement comes later: it is ready for it
        self.assertIsNone(refinement.applies_when(recipes.load('coin-flip'), {}))
        recipe, added, _ = R.augment(self.recipe, dict(movement=dict(rule=PUNCH)))
        self.assertEqual(self.exemplar(recipe)['length_unit'], dict(kind='body_scale', k=.2))
        self.assertEqual(added[0]['in_sample'], True)
        recipe, _, _ = R.augment(self.recipe, dict(movement=dict(rule=PUNCH)), ['refine.body_scale_normalizer=off'])
        self.assertNotIn('length_unit', self.exemplar(recipe))

    def test_the_unit_is_the_larger_of_the_shoulders_and_a_share_of_the_box(self):
        front = {'left_shoulder': (.4, .3), 'right_shoulder': (.6, .3), 'right_wrist': (.9, .3), BOX_HEIGHT: .8}
        side = dict(front, left_shoulder=(.59, .3))       # turned sideways: the shoulders 0.01 apart
        plain, scaled = RuleScorer(PUNCH), RuleScorer(PUNCH, dict(kind='body_scale', k=.2))
        measure = dict(distance=['right_wrist', 'right_shoulder'])
        self.assertAlmostEqual(plain._observe(measure, [], [], front), 1.5)
        self.assertAlmostEqual(scaled._observe(measure, [], [], front), 1.5)        # 0.2 > 0.2 x 0.8
        self.assertAlmostEqual(plain._observe(measure, [], [], side), 30.)          # blows up
        self.assertAlmostEqual(scaled._observe(measure, [], [], side), .3 / .16)
        no_box = {key: value for key, value in side.items() if key != BOX_HEIGHT}
        self.assertAlmostEqual(scaled._observe(measure, [], [], no_box), 30.)       # no box: the shoulders, as before
        self.assertTrue(math.isclose(scaled.violation(0, [0.] * len(scaled._index), [True] * len(scaled._index), side),
                                     0.))
        with self.assertRaises(ValueError):
            check_length_unit(dict(kind='torso'))

    def test_every_counter_of_a_track_and_its_forks_keeps_the_unit(self):
        from gamst.providers.rtmw_pose import COCO_WHOLEBODY_BODY
        from gamst.providers.track_exemplar import TrackExemplar
        module = TrackExemplar(reference='exemplar', length_unit=dict(kind='body_scale', k=.2),
                               mapping=COCO_WHOLEBODY_BODY, min_visibility=.3)
        ready = module.prepare(dict(value=dict(rule=PUNCH), label='punch', id='m1'))
        self.assertEqual(ready.length_unit, dict(kind='body_scale', k=.2))
        self.assertEqual(ready.rule.length_unit, dict(kind='body_scale', k=.2))
        self.assertEqual(ready._counter().rule.length_unit, dict(kind='body_scale', k=.2))
        self.assertEqual(ready._part().length_unit, dict(kind='body_scale', k=.2))     # a rule + examples' rule part


if __name__ == '__main__':
    unittest.main()
