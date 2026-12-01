"""Owner decision 74: a framed photo of a person is that person too. One enrolled person may be bound to two tracks at
once when each has its own evidence; a second track of a person in view needs its own face at ``concurrent_face`` or
more, never body alone. Off: one person on one track at a time (``exclusive``, the binding before decision 74).
Converted from the binding's built-in defaults (``exclusive=False``, ``concurrent_face=0.5``): behaviour unchanged.
"""
from . import Refinement, items, with_items

BINDERS = ('person-binding', 'person-tracks')


def applies_when(recipe, context):
    if not items(recipe, *BINDERS):
        return None
    return 'a person binding names tracks: a photo of the person and the person may both be them (decision 74)'


def transform(recipe, params, context):
    def change(item):
        if item.get('use') not in BINDERS:
            return None
        item.setdefault('exclusive', False)          # an explicit --set person_binding.exclusive wins
        item.setdefault('concurrent_face', float(params['concurrent_face']))
        return item
    return with_items(recipe, change)


def when_off(recipe, context):
    return with_items(recipe, lambda item: dict(item, exclusive=item.get('exclusive', True))
                      if item.get('use') in BINDERS else None)


REFINEMENT = Refinement(
    id='photo_is_person',
    about='one person may be on two tracks at once when each has its own evidence (a framed photo of them and they '
          'themselves); a second track needs its own face >= concurrent_face, never body alone (decision 74)',
    applies_when=applies_when, transform=transform, when_off=when_off, params=dict(concurrent_face=.5),
    default_on=True, order=50, converted_from='person_binding defaults exclusive=False, concurrent_face=0.5',
    evidence=dict(doc='docs/measurements/upstream-identity-2026-11-30.md section 10', in_sample=True,
                  numbers='관제탑 post: every second claim at 0.15 or by body 0.727 (36/60/39, identity P 0.794); '
                          'concurrent_face 0.5: 0.818; exclusive: 0.828 (36/48/39); events on the photo\'s track: 0 '
                          'in every run'))
