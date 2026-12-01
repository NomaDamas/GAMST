"""Replay ``body-spin`` on the joints a bench run traced, without the pose model, and score it the bench's way.

    python scripts/sports_spin_bench.py ... --out runs/spin-sota-cam1 -- --set spin.trace=$PWD/runs/spin-sota-cam1/trace.jsonl
    python scripts/sports_spin_replay.py runs/spin-sota-cam1 [--set max_air_ms=1000 --set lift=.3 ...]

The bench run gives the truth (``summary.json``: each jump's take-off, landing and turns from the motion capture) and
the clock (``report.json``: ``start_ms``); ``trace.jsonl`` gives the joints body-spin read on each frame. A change of
body-spin, or of its parameters, is scored here in seconds instead of a GPU run per try. The trace is a local
benchmark file of a public dataset's video; it is never stored in a GAMST Store.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sports_spin_bench import score  # noqa: E402


def value(text):
    try:
        return json.loads(text)
    except ValueError:
        return text


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('run', help='a sports_spin_bench output folder with trace.jsonl, report.json, summary.json')
    parser.add_argument('--set', action='append', default=[], metavar='KEY=VALUE', help='a BodySpin parameter')
    args = parser.parse_args(argv)
    from gamst.providers.sports_spin import BodySpin
    run = Path(args.run)
    jumps = [{key: row[key] for key in ('name', 'kind', 'takeoff_s', 'landing_s', 'turns')}
             for row in json.loads((run / 'summary.json').read_text())['jumps']]
    lines = (run / 'trace.jsonl').read_text().splitlines()
    report = json.loads((run / 'report.json').read_text()) if (run / 'report.json').exists() else {}
    start_ms = report.get('start_ms') or json.loads(lines[0])['ms']
    options = dict(item.split('=', 1) for item in args.set)
    spin = BodySpin(**{key: value(text) for key, text in options.items()})
    found = []
    for line in lines:
        row = json.loads(line)
        out = spin.step(row['ms'], {name: tuple(point) for name, point in row['points'].items()}, row['aspect'])
        for event in (out or {}).get('events') or ():
            if event['event'] == 'spin.jump':
                found.append(dict(start=(event['start_ms'] - start_ms) / 1000, end=(event['end_ms'] - start_ms) / 1000,
                                  turns=event['turns']))
    rows, scores = score(jumps, found)
    print(json.dumps(dict(run=str(run), parameters=options, **scores)))


if __name__ == '__main__':
    main()
