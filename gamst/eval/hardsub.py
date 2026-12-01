"""Score hard-subtitle lines against a reference (``docs/ground-truth/hardsub-2026-12-01/reference.json``).

Lines are matched one to one: a hypothesis line and a reference line can match when their times overlap and their
compact texts (no whitespace, NFC) are at least ``min_similarity`` alike; pairs are taken greedily by similarity, then by
overlap. Reported:

- ``recall``: matched reference lines / reference lines; ``precision``: matched hypothesis lines / hypothesis lines;
- ``exact``: matched pairs whose compact texts are equal, over the reference lines (line-level exact match);
- ``cer_matched``: character error rate over the matched pairs (recognition quality where a line was found);
  ``cer_all``: the same with every missed reference line counted as deleted (its characters all errors);
- ``start_error_s`` / ``end_error_s``: absolute differences of matched pairs (mean, median, p90, max).

Reference lines with ``text_uncertain`` count for recall and timing but not for CER or exact match. Plain Python.
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path

from ..providers.hardsub import compact, edit_distance, similarity


def _stats(values):
    if not values:
        return None
    ordered = sorted(values)
    return dict(mean=round(statistics.fmean(ordered), 3), median=round(statistics.median(ordered), 3),
                p90=round(ordered[min(len(ordered) - 1, int(round(.9 * (len(ordered) - 1))))], 3),
                max=round(ordered[-1], 3))


def match(reference, hypothesis, min_similarity=.5):
    """``[(reference index, hypothesis index, similarity)]`` one to one (both as ``{start, end, text}`` in seconds)."""
    pairs = []
    for i, ref in enumerate(reference):
        for j, hyp in enumerate(hypothesis):
            overlap = min(ref['end'], hyp['end']) - max(ref['start'], hyp['start'])
            if overlap <= 0:
                continue
            alike = similarity(ref['text'], hyp['text'])
            if alike >= min_similarity:
                pairs.append((alike, overlap, i, j))
    pairs.sort(reverse=True)
    used_ref, used_hyp, found = set(), set(), []
    for alike, _, i, j in pairs:
        if i in used_ref or j in used_hyp:
            continue
        used_ref.add(i)
        used_hyp.add(j)
        found.append((i, j, alike))
    return sorted(found)


def score(reference, hypothesis, min_similarity=.5, kinds=None):
    """Scores of hypothesis lines against reference lines (see the module doc); ``kinds``: only these reference kinds
    (the hypothesis lines that match other kinds are left out of precision too)."""
    if kinds is not None:
        others = [line for line in reference if line.get('kind') not in kinds]
        reference = [line for line in reference if line.get('kind') in kinds]
        taken = {j for _, j, _ in match(others, hypothesis, min_similarity)}
        hypothesis = [line for j, line in enumerate(hypothesis) if j not in taken]
    pairs = match(reference, hypothesis, min_similarity)
    matched = {i for i, _, _ in pairs}
    edits = chars = edits_all = chars_all = exact = scored = 0
    starts, ends, missed, wrong = [], [], [], []
    for i, j, _ in pairs:
        ref, hyp = reference[i], hypothesis[j]
        starts.append(abs(ref['start'] - hyp['start']))
        ends.append(abs(ref['end'] - hyp['end']))
        if ref.get('text_uncertain'):
            continue
        scored += 1
        distance = edit_distance(compact(ref['text']), compact(hyp['text']))
        edits += distance
        chars += len(compact(ref['text']))
        exact += compact(ref['text']) == compact(hyp['text'])
        if distance:
            wrong.append(dict(reference=ref['text'], hypothesis=hyp['text'], start=ref['start']))
    for i, ref in enumerate(reference):
        if i not in matched:
            missed.append(dict(text=ref['text'], start=ref['start'], end=ref['end'], kind=ref.get('kind')))
    certain = [line for line in reference if not line.get('text_uncertain')]
    edits_all = edits + sum(len(compact(line['text'])) for i, line in enumerate(reference)
                            if i not in matched and not line.get('text_uncertain'))
    chars_all = sum(len(compact(line['text'])) for line in certain)
    used = {j for _, j, _ in pairs}
    extra = [dict(text=line['text'], start=line['start'], end=line['end'])
             for j, line in enumerate(hypothesis) if j not in used]
    return dict(reference_lines=len(reference), hypothesis_lines=len(hypothesis), matched=len(pairs),
                recall=round(len(pairs) / len(reference), 4) if reference else None,
                precision=round(len(pairs) / len(hypothesis), 4) if hypothesis else None,
                exact=round(exact / len(certain), 4) if certain else None, exact_lines=exact,
                cer_matched=round(edits / chars, 4) if chars else None,
                cer_all=round(edits_all / chars_all, 4) if chars_all else None,
                start_error_s=_stats(starts), end_error_s=_stats(ends),
                missed=missed, extra=extra, misread=wrong)


def in_window(lines, window_s):
    """The lines that overlap ``window_s`` (seconds)."""
    first, last = window_s
    return [line for line in lines if line['end'] > first and line['start'] < last]


def from_jsonl(path):
    """Hypothesis lines from the recipe's JSONL export (``start`` / ``end`` in seconds, ``text``)."""
    return [json.loads(row) for row in Path(path).read_text(encoding='utf-8').splitlines() if row.strip()]


def from_events(events, origin_ms=0):
    """Hypothesis lines from ``subtitle.line`` events (milliseconds)."""
    return [dict(start=(item['start_ms'] - origin_ms) / 1000, end=(item['end_ms'] - origin_ms) / 1000,
                 text=item['text']) for item in events]


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(prog='python -m gamst.eval.hardsub', description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('reference', help='reference.json')
    parser.add_argument('clip', help="the clip's file name as in the reference")
    parser.add_argument('lines', help='the JSONL export of a run')
    parser.add_argument('--kinds', help='only these reference kinds, comma-separated')
    args = parser.parse_args(argv)
    reference = json.loads(Path(args.reference).read_text(encoding='utf-8'))
    clip = next(item for item in reference['clips'] if item['file'] == args.clip)
    hypothesis = in_window(from_jsonl(args.lines), clip['window_s'])
    kinds = args.kinds.split(',') if args.kinds else None
    print(json.dumps(score(clip['lines'], hypothesis, kinds=kinds), ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
