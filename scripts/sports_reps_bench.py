"""Score ``body-reps`` on RepCount-A (Hu et al., CVPR 2022): repetitions counted after a two-repetition demonstration.

    python scripts/sports_reps_bench.py --annotation LLSP/annotation/test.csv --videos LLSP/video/test --per-type 2 \\
        --stack sota --out runs/reps-sota [-- extra gamst recipe options]

For each chosen video (``--per-type`` videos of each exercise with at least ``--min-count`` repetitions, the first ones
in the file):

1. the first two labelled repetitions are the demonstration (few-shot): ``gamst recipe enroll body-reps --video
   v.mp4@s-e`` twice (``--mode sequence``);
2. ``gamst recipe run body-reps --exemplar`` on the whole video, with a Store file;
3. after the end of the second demonstrated repetition: the counted ``exemplar.matched`` events against the remaining
   labelled repetitions (count error, and each event matched one to one to a labelled repetition whose end lies within
   ``--tolerance-s`` of the event's end), and the zero-shot periodic counter (``temporal.repetition_count``, no
   demonstration) on the same span.

Metrics are RepCount's: MAE = mean(|predicted - true| / true) and OBO = share of videos within one repetition. RepCount
has no stated licence (a mirror says academic use); its videos are used for local evaluation only.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import subprocess
import sys
import time

TYPES = {'squant': 'squat', 'frontraise': 'front_raise', 'benchpressing': 'bench_pressing', 'jumpjacks': 'jump_jack',
         'pullups': 'pull_up', 'pushups': 'push_up'}
RUN = 'import sys; from gamst.recipes import main; main(sys.argv[1:])'


def fps_of(video):
    out = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=r_frame_rate',
                          '-of', 'csv=p=0', str(video)], check=True, capture_output=True, text=True).stdout.strip()
    num, den = (int(v) for v in out.split('/'))
    return num / den


def cycles(row):
    """(start_frame, end_frame) of each labelled repetition."""
    marks = [int(float(value)) for key, value in row.items() if key.startswith('L') and value not in ('', None)]
    return list(zip(marks[0::2], marks[1::2]))


def chosen(annotation, per_type, min_count):
    picked, seen = [], {}
    for row in csv.DictReader(open(annotation)):
        kind = TYPES.get(row['type'], row['type'])
        if kind == 'others' or int(row['count']) < min_count or len(cycles(row)) < min_count:
            continue
        if seen.get(kind, 0) < per_type:
            seen[kind] = seen.get(kind, 0) + 1
            picked.append(dict(row, type=kind))
    return picked


def stored_events(db, capability):
    from gamst.storage import Store
    store = Store.open_read_only(str(db))
    found, position = [], 0
    try:
        while True:
            page, _ = store.observation_page_rows(subject='local-user', after=position, limit=2000, capability_id=capability,
                                                  events_only=True)
            if not page:
                return found
            found += [event for _, record in page for event in record['observation']['value'].get('events') or ()]
            position = page[-1][0]
    finally:
        store.close()


def match(truth_ends, found_ends, tolerance):
    used, pairs = set(), 0
    for t in sorted(truth_ends):
        best = min(((abs(f - t), i) for i, f in enumerate(found_ends) if i not in used), default=None)
        if best is not None and best[0] <= tolerance:
            used.add(best[1])
            pairs += 1
    return pairs


def one(row, args, extra):
    video = Path(args.videos) / row['name']
    out = Path(args.out) / Path(row['name']).stem
    out.mkdir(parents=True, exist_ok=True)
    fps, reps = fps_of(video), cycles(row)
    demo = reps[:2]
    example = out / 'exemplar.json'
    if not example.exists():
        clips = []
        for start, end in demo:
            clips += ['--video', f'{video}@{start / fps:.3f}-{(end + 1) / fps:.3f}']
        code = subprocess.call([sys.executable, '-c', RUN, 'enroll', 'body-reps', '--stack', args.stack, *clips,
                                '--mode', 'sequence', '--name', row['type'], '--out', str(example), *extra],
                               stdout=open(out / 'enroll.log', 'w'), stderr=subprocess.STDOUT)
        if code or not example.exists():
            return dict(name=row['name'], type=row['type'], error='enroll failed (enroll.log)')
    started = time.monotonic()
    code = subprocess.call([sys.executable, '-c', RUN, 'run', 'body-reps', '--stack', args.stack, '--timing', args.timing,
                            '--video', str(video), '--exemplar', str(example), '--headless', '--store', str(out / 'run.db'),
                            '--max-records', '400000', '--report', str(out / 'report.json'), *extra],
                           stdout=open(out / 'run.log', 'w'), stderr=subprocess.STDOUT)
    wall = time.monotonic() - started
    report = json.loads((out / 'report.json').read_text()) if (out / 'report.json').exists() else {}
    start_ms = report.get('start_ms', 0)
    after_s = (demo[-1][1] + 1) / fps                       # the scored span starts after the demonstration
    truth = [(end + 1) / fps for _, end in reps[2:]]
    matched = [(event['end_ms'] - start_ms) / 1000 for event in stored_events(out / 'run.db', 'temporal.exemplar_events')
               if event.get('event') == 'exemplar.matched' and isinstance(event.get('end_ms'), (int, float))]
    matched = [t for t in matched if t > after_s + .1]
    periodic = [(event['timestamp_ms'] - start_ms) / 1000 for event in
                stored_events(out / 'run.db', 'temporal.repetition_count') if event.get('event') == 'repetition']
    periodic = [t for t in periodic if t > after_s + .1]
    right = match(truth, matched, args.tolerance_s)
    return dict(name=row['name'], type=row['type'], fps=round(fps, 2), true=len(truth), counted=len(matched),
                periodic=len(periodic), matched_in_time=right, exit_code=code, wall_s=round(wall, 1),
                run_s=report.get('run_s'), seconds=round(report.get('frames', 0) / fps, 1) if report.get('frames') else None,
                complete=report.get('complete'), pose=(report.get('pose_choice') or {}).get('chosen'))


def summary(results):
    good = [r for r in results if 'error' not in r and r['true']]

    def stats(key):
        errors = [abs(r[key] - r['true']) for r in good]
        return dict(mae=round(sum(e / r['true'] for e, r in zip(errors, good)) / len(good), 3) if good else None,
                    obo=round(sum(e <= 1 for e in errors) / len(good), 3) if good else None)
    return dict(videos=len(results), scored=len(good), demonstrated=stats('counted'), zero_shot_periodic=stats('periodic'),
                reps_true=sum(r['true'] for r in good), reps_counted=sum(r['counted'] for r in good),
                reps_matched_in_time=sum(r['matched_in_time'] for r in good),
                failed=[r['name'] for r in results if 'error' in r])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--annotation', required=True)
    parser.add_argument('--videos', required=True)
    parser.add_argument('--per-type', type=int, default=2)
    parser.add_argument('--min-count', type=int, default=5)
    parser.add_argument('--stack', default='sota')
    parser.add_argument('--timing', choices=['realtime', 'post'], default='post')
    parser.add_argument('--tolerance-s', type=float, default=.5)
    parser.add_argument('--out', required=True)
    args, extra = parser.parse_known_args(argv)
    extra = [item for item in extra if item != '--']
    results = []
    for row in chosen(args.annotation, args.per_type, args.min_count):
        result = one(row, args, extra)
        results.append(result)
        print(json.dumps(result), flush=True)
    total = summary(results)
    Path(args.out, 'summary.json').write_text(json.dumps(dict(stack=args.stack, timing=args.timing, results=results,
                                                              summary=total), indent=1))
    print(json.dumps(dict(stack=args.stack, timing=args.timing, **total)))


if __name__ == '__main__':
    main()
