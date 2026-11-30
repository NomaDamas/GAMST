"""Rule refinements ("rule skills"): measured criteria GAMST adds to a recipe by itself, composable and overridable.

Owner, 2026-12-01: "이런 기준들을 gamst에게 프로세스로 넣을 때 자동으로 recipe에 보강할 수 있도록, 그리고 조합할 수 있도록
skill처럼 넣든가 해서 Generalization 추상화해." A criterion that was found by measuring (a length unit that does not blow
up when a person turns sideways, a raw score below which a hand joint is unknown, ...) is not hand-patched into one
rule or one recipe. It is a refinement: a small declared unit in this package that says when it applies, what it
changes in the recipe, its parameters, the evidence for it, and whether it is on by default.

Every module of this package that defines ``REFINEMENT`` (a :class:`Refinement`) is one refinement: dropping a file
here adds one (:func:`registry`). When a recipe is composed, validated or run (:mod:`gamst.recipes.choices`:
``compose_recipe``, ``validate_request``, the HUD's setup step, the setup plan, ``gamst recipe run``), :func:`augment`
adds every refinement that applies and is on, in ``order``, and records which and why. The owner or an agent turns one
off or on, or sets a parameter, with ``--set refine.<id>=off|on`` / ``--set refine.<id>.<param>=VALUE`` (compose's
``set`` takes the same). Two refinements that declare a conflict are never both on: the request is refused, saying
which to turn off.

A refinement changes only module items' settings (each part reads its own), so a recipe file shows exactly what was
added (``refinements`` in the recipe, the report and ``get_pipeline``'s notes).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import importlib
import json
import pkgutil
from typing import Any, Callable

PREFIX = 'refine.'


@dataclass(frozen=True)
class Refinement:
    id: str
    about: str                                     # one line
    # (recipe, context) -> None when it does not apply, else the reason it applies (one line). context: timing,
    # movement (the movement file's dict or None), inputs (the recipe's input items)
    applies_when: Callable[[dict, dict], str | None]
    # (recipe, params, context) -> recipe: the module items' settings it sets
    transform: Callable[[dict, dict, dict], dict]
    params: dict = field(default_factory=dict)     # name -> default
    evidence: dict = field(default_factory=dict)   # {doc, numbers, in_sample}
    default_on: bool = False
    order: int = 100                               # lower first
    conflicts: tuple = ()                          # ids that may not be on together with this one
    converted_from: str | None = None              # the hard-coded criterion it replaces (behaviour unchanged)
    # (recipe, context) -> recipe: what "off" means when it applies (None: nothing is set, the parts' own defaults)
    when_off: Callable[[dict, dict], dict] | None = None

    def describe(self):
        return dict(id=self.id, about=self.about, params=dict(self.params), default_on=self.default_on,
                    order=self.order, conflicts=list(self.conflicts), evidence=dict(self.evidence),
                    **({'converted_from': self.converted_from} if self.converted_from else {}))


_REGISTRY = {}


def registry(reload=False):
    """``{id: Refinement}`` of every module of this package that defines ``REFINEMENT``, ordered by (order, id)."""
    if _REGISTRY and not reload:
        return dict(_REGISTRY)
    found = {}
    for info in pkgutil.iter_modules(__path__):
        module = importlib.import_module(f'{__name__}.{info.name}')
        refinement = getattr(module, 'REFINEMENT', None)
        if isinstance(refinement, Refinement):
            if refinement.id in found:
                raise ValueError(f'two rule refinements are called {refinement.id!r}')
            found[refinement.id] = refinement
    _REGISTRY.clear()
    _REGISTRY.update(sorted(found.items(), key=lambda pair: (pair[1].order, pair[0])))
    return dict(_REGISTRY)


def split_settings(settings):
    """(module settings, refinement settings) of ``MODULE.KEY=VALUE`` lines: ``refine.<id>=off|on`` and
    ``refine.<id>.<param>=VALUE`` go to the refinements."""
    plain, refine = [], []
    for setting in settings or ():
        (refine if str(setting).startswith(PREFIX) else plain).append(setting)
    return plain, refine


def parse(settings, known=None):
    """``{id: {"on": bool | None, "params": {...}}}`` of refinement settings; an unknown id or parameter is a
    ValueError naming what exists."""
    known = registry() if known is None else known
    wanted = {}
    for setting in settings or ():
        name, equals, raw = str(setting).partition('=')
        if not equals or not name.startswith(PREFIX):
            raise ValueError(f'{setting!r}: refine.<id>=off|on or refine.<id>.<param>=VALUE')
        ident, _, param = name[len(PREFIX):].partition('.')
        if ident not in known:
            raise ValueError(f"refine.{ident}: no such rule refinement; there are {', '.join(known) or 'none'}")
        entry = wanted.setdefault(ident, dict(on=None, params={}))
        if not param:
            if raw not in ('on', 'off', 'true', 'false'):
                raise ValueError(f'refine.{ident}={raw}: on or off')
            entry['on'] = raw in ('on', 'true')
            continue
        if param not in known[ident].params:
            raise ValueError(f"refine.{ident}.{param}: no such parameter; it has {', '.join(known[ident].params) or 'none'}")
        try:
            entry['params'][param] = json.loads(raw)
        except ValueError:
            entry['params'][param] = raw
        if entry['on'] is None:
            entry['on'] = True          # setting a parameter asks for the refinement
    return wanted


def augment(recipe, context=None, settings=(), known=None):
    """``(recipe, added, skipped)``: ``recipe`` with every applicable refinement that is on (its default, or as
    ``settings`` say) applied in order. ``added``: ``[{id, why, params, by}]`` (``by``: ``default`` or ``set``);
    ``skipped``: ``[{id, why}]`` (does not apply, or off and by whom). A conflict between two that are on is a
    ValueError naming both."""
    known = registry() if known is None else known
    context = dict(context or {})
    wanted = parse(settings, known)
    on = {}
    for ident, refinement in known.items():
        asked = wanted.get(ident, {}).get('on')
        on[ident] = refinement.default_on if asked is None else asked
    for ident, refinement in known.items():
        for other in refinement.conflicts:
            if on.get(ident) and on.get(other):
                raise ValueError(f'rule refinements {ident} and {other} conflict: turn one off '
                                 f'(--set refine.{other}=off or refine.{ident}=off)')
    added, skipped = [], []
    for ident, refinement in known.items():
        asked = wanted.get(ident, {})
        reason = refinement.applies_when(recipe, context)
        if not on[ident]:
            if reason and refinement.when_off is not None:
                recipe = refinement.when_off(recipe, context)
            skipped.append(dict(id=ident, why='off by --set' if asked.get('on') is False else 'off by default'))
            continue
        if not reason:
            skipped.append(dict(id=ident, why='does not apply to this recipe'))
            continue
        params = dict(refinement.params, **asked.get('params', {}))
        recipe = refinement.transform(recipe, params, context)
        added.append(dict(id=ident, why=reason, params=params, by='set' if asked else 'default',
                          in_sample=bool(refinement.evidence.get('in_sample'))))
    return dict(recipe, refinements=added), added, skipped


def available():
    """Every refinement, described (``compose_recipe`` / ``validate_request``'s ``refinements.available``)."""
    return [refinement.describe() for refinement in registry().values()]


# ---------------------------------------------------------------- helpers for refinements

def items(recipe, *uses):
    return [item for item in recipe.get('modules', ()) if item.get('use') in uses]


def with_items(recipe, change):
    """``recipe`` with ``change(item) -> item | None`` applied to every module item (None: unchanged)."""
    modules = []
    for item in recipe.get('modules', ()):
        changed = change(dict(item))
        modules.append(item if changed is None else changed)
    return dict(recipe, modules=modules)


def leaves(condition):
    """Every leaf condition of a movement rule's ``when``."""
    for group in ('all', 'any'):
        for item in condition.get(group, ()) if isinstance(condition, dict) else ():
            yield from leaves(item)
    if isinstance(condition, dict) and 'measure' in condition:
        yield condition


def measures(rule):
    """The measure kinds a movement rule uses, ``rate`` looked through (``{"rate": {"distance": ...}}`` is distance)."""
    found = set()
    for step in (rule or {}).get('steps', ()) if isinstance(rule, dict) else ():
        for leaf in leaves(step.get('when') or {}):
            measure = leaf['measure']
            while isinstance(measure, dict) and len(measure) == 1 and 'rate' in measure:
                found.add('rate')
                measure = measure['rate']
            if isinstance(measure, dict):
                found.update(measure)
    return found
