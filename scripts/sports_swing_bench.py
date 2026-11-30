"""Score ``swing`` on GolfDB (McNally et al., CVPR-W 2019): golf swings counted after one demonstrated swing.

    python scripts/sports_swing_bench.py --golfdb data/golfdb --groups 8 --per-group 5 --stack sota \\
        --out runs/swing-sota [-- extra gamst recipe options]

GolfDB gives each swing as a clip (``videos_160/<id>.mp4``, 160x160) with eight labelled events (address, toe-up,
mid-backswing, top, mid-downswing, impact, mid-follow-through, finish). For each group of one golfer, one camera view
and real-time speed (``slow == 0``) with at least ``--per-group + 2`` swings:

1. the first two swings, address to finish, are the demonstration (``gamst recipe enroll swing --video demo1.mp4@s-e
   --video demo2.mp4@s-e``; two, as in the RepCount bench, so the thresholds come from how far apart they are);
2. the next ``--per-group`` swings are joined into one video (each clip scaled to 480x480, 30 fps, no gap) and run with
   ``gamst recipe run swing --exemplar``;
3. each ``exemplar.matched`` event is matched one to one to a labelled swing when its end lies between that swing's
   address - 0.2 s and finish + 0.5 s; the count error, precision, recall and the end-to-finish error are reported.

The clips have no sound, so the recipe's impact coincidence (swing + club sound) is not scored. GolfDB is CC BY-NC 4.0;
its clips are used for local evaluation only.
"""
from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path
import subprocess
import sys
import time

RUN = 'import sys; from gamst.recipes import main; main(sys.argv[1:])'
SIZE, FPS = 480, 30
EVENTS = ('address', 'toe_up', 'mid_backswing', 'top', 'mid_downswing', 'impact', 'mid_follow_through', 'finish')


def swings(golfdb):
    from scipy.io import loadmat
    found = []
    for row in loadmat(str(Path(golfdb) / 'golfDB.mat'))['golfDB'][0]:
        events = [int(v) for v in row[7][0]]
        found.append(dict(id=int(row[0][0][0]), player=str(row[2][0]), view=str(row[5][0]), slow=int(row[6][0][0]),
                          events={name: events[i + 1] - events[0] for i, name in enumerate(EVENTS)}))
    return found


def probe(video):
    out = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_frames', '-show_entries',
                          'stream=r_frame_rate,nb_read_frames', '-of', 'json', str(video)], check=True,
                         capture_output=True, text=True).stdout
    stream = json.loads(out)['streams'][0]
    num, den = (int(v) for v in stream['r_frame_rate'].split('/'))
    return num / den, int(stream['nb_read_frames'])


def joined(clips, out):
    """The clips one after another, scaled and at FPS; the start time of each in the joined video."""
    starts, at, args, chains = [], 0., [], []
    for i, clip in enumerate(clips):
        fps, frames = probe(clip)
        starts.append((at, fps))
        at += frames / fps
        args += ['-i', str(clip)]
        chains.append(f'[{i}:v]scale={SIZE}:{SIZE}:flags=lanczos,fps={FPS},setpts=PTS-STARTPTS[v{i}]')
    graph = ';'.join(chains) + ';' + ''.join(f'[v{i}]' for i in range(len(clips))) + f'concat=n={len(clips)}:v=1:a=0[out]'
    subprocess.run(['ffmpeg', '-y', '-v', 'error', *args, '-filter_complex', graph, '-map', '[out]', '-c:v', 'libx264',
                    '-preset', 'veryfast', '-crf', '18', '-pix_fmt', 'yuv420p', str(out)], check=True)
    return starts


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


def logged_events(log, capability):
    """Every event of ``capability`` the headless run printed (one JSON line per observation). The Store keeps only
    its newest ``--max-records``; the log has them all."""
    import json as _json
    found = []
    for line in Path(log).read_text(errors='replace').splitlines():
        if not line.startswith('{') or f'"{capability}"' not in line:
            continue
        try:
            row = _json.loads(line)
        except ValueError:
            continue
        if row.get('capability') == capability:
            found += row.get('events') or ()
    return found


def one(group, items, args, extra):
    out = Path(args.out) / group
    out.mkdir(parents=True, exist_ok=True)
    clips = Path(args.golfdb) / 'videos_160'
    demos, tests = items[:2], items[2:args.per_group + 2]
    example = out / 'exemplar.json'
    if not example.exists():
        given = []
        for n, demo in enumerate(demos):
            joined([clips / f"{demo['id']}.mp4"], out / f'demo{n}.mp4')
            fps, _ = probe(clips / f"{demo['id']}.mp4")
            span = f"{demo['events']['address'] / fps:.3f}-{(demo['events']['finish'] + 1) / fps:.3f}"
            given += ['--video', f"{out / f'demo{n}.mp4'}@{span}"]
        code = subprocess.call([sys.executable, '-c', RUN, 'enroll', 'swing', '--stack', args.stack, *given,
                                '--mode', 'sequence', '--name', 'swing', '--out', str(example),
                                *extra], stdout=open(out / 'enroll.log', 'w'), stderr=subprocess.STDOUT)
        if code or not example.exists():
            return dict(group=group, error='enroll failed (enroll.log)')
    video = out / 'swings.mp4'
    rescore = args.rescore and (out / 'run.log').exists() and video.exists()
    if rescore:
        starts, at = [], 0.
        for item in tests:
            fps, frames = probe(clips / f"{item['id']}.mp4")
            starts.append((at, fps))
            at += frames / fps
    else:
        starts = joined([clips / f"{item['id']}.mp4" for item in tests], video)
    truth = [dict(address=at + item['events']['address'] / fps, impact=at + item['events']['impact'] / fps,
                  finish=at + item['events']['finish'] / fps) for item, (at, fps) in zip(tests, starts)]
    started, code = time.monotonic(), 0
    if not rescore:
        code = subprocess.call([sys.executable, '-c', RUN, 'run', 'swing', '--stack', args.stack, '--timing', args.timing,
                                '--video', str(video), '--exemplar', str(example), '--headless', '--max-records', '400000',
                                '--store', str(out / 'run.db'), '--report', str(out / 'report.json'),
                                '--without', 'onsets', '--without', 'impact', *extra],      # silent clips
                               stdout=open(out / 'run.log', 'w'), stderr=subprocess.STDOUT)
    wall = time.monotonic() - started
    report = json.loads((out / 'report.json').read_text()) if (out / 'report.json').exists() else {}
    start_ms = report.get('start_ms', 0)
    ends = sorted((event['end_ms'] - start_ms) / 1000 for event in logged_events(out / 'run.log', 'temporal.exemplar_events')
                  if event.get('event') == 'exemplar.matched' and isinstance(event.get('end_ms'), (int, float)))
    used, errors = set(), []
    for swing in truth:
        options = [(abs(end - swing['finish']), i) for i, end in enumerate(ends)
                   if i not in used and swing['address'] - .2 <= end <= swing['finish'] + .5]
        if options:
            error, i = min(options)
            used.add(i)
            errors.append(round(ends[i] - swing['finish'], 3))
    saved = json.loads(example.read_text())
    return dict(group=group, demo=[demo['id'] for demo in demos], enter=saved.get('enter'),
                demo_distance=saved.get('threshold_evidence', {}).get('positive_leave_one_out'), tests=[item['id'] for item in tests], true=len(truth), counted=len(ends),
                matched=len(used), end_minus_finish_s=errors, exit_code=code, wall_s=round(wall, 1),
                run_s=report.get('run_s'), seconds=round(starts[-1][0] + probe(clips / f"{tests[-1]['id']}.mp4")[1]
                                                         / starts[-1][1], 1), complete=report.get('complete'))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--golfdb', required=True, help='folder with golfDB.mat and videos_160/')
    parser.add_argument('--groups', type=int, default=8)
    parser.add_argument('--per-group', type=int, default=5)
    parser.add_argument('--stack', default='sota')
    parser.add_argument('--timing', choices=['realtime', 'post'], default='post')
    parser.add_argument('--out', required=True)
    parser.add_argument('--rescore', action='store_true', help='score the runs already in --out again (no new runs)')
    args, extra = parser.parse_known_args(argv)
    extra = [item for item in extra if item != '--']
    groups = collections.defaultdict(list)
    for item in swings(args.golfdb):
        if item['slow'] == 0 and item['view'] in ('face-on', 'down-the-line'):
            groups[(item['player'], item['view'])].append(item)
    chosen = sorted(((key, sorted(items, key=lambda x: x['id'])) for key, items in groups.items()
                     if len(items) >= args.per_group + 2), key=lambda pair: (-len(pair[1]), pair[0]))[:args.groups]
    results = []
    for (player, view), items in chosen:
        group = f"{player.lower().replace(' ', '_')}-{view}"
        done = Path(args.out) / group / 'result.json'      # a finished group is kept (a Spot VM may stop mid-run)
        result = json.loads(done.read_text()) if done.exists() and not args.rescore else one(group, items, args, extra)
        if 'error' not in result and result.get('exit_code') == 0:
            done.write_text(json.dumps(result))
        results.append(result)
        print(json.dumps(result), flush=True)
    good = [r for r in results if 'error' not in r]
    errors = [abs(e) for r in good for e in r['end_minus_finish_s']]
    total = dict(groups=len(results), scored=len(good), swings=sum(r['true'] for r in good),
                 counted=sum(r['counted'] for r in good), matched=sum(r['matched'] for r in good),
                 exact_count_groups=sum(r['counted'] == r['true'] for r in good),
                 precision=round(sum(r['matched'] for r in good) / max(1, sum(r['counted'] for r in good)), 3),
                 recall=round(sum(r['matched'] for r in good) / max(1, sum(r['true'] for r in good)), 3),
                 median_abs_end_error_s=round(sorted(errors)[len(errors) // 2], 3) if errors else None,
                 failed=[r['group'] for r in results if 'error' in r])
    Path(args.out, 'summary.json').write_text(json.dumps(dict(stack=args.stack, timing=args.timing, results=results,
                                                              summary=total), indent=1))
    print(json.dumps(dict(stack=args.stack, timing=args.timing, **total)))


if __name__ == '__main__':
    main()
