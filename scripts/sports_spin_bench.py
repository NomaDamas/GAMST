"""Score ``body-rotation`` on FS-Jump3D (Tanaka et al., MMSports 2024): turns in the air of figure-skating jumps.

    python scripts/sports_spin_bench.py --fsjump3d data/fsjump3d --skater A --cam 1 --stack sota \\
        --out runs/spin-sota-cam1 [-- extra gamst recipe options]

FS-Jump3D films each jump with 12 synchronised 60 fps cameras and gives its markerless motion capture (Theia3D, the
same frames, millimetres, z up). The truth comes from the capture, not from a label:

- in the air: around the highest pelvis position, every heel and toe more than ``--lift-mm`` above the lowest foot
  within a second of it (the capture's floor drifts across the rink);
- turns in the air: the pelvis line (left ASIS minus right ASIS) projected on the floor, its angle unwrapped from
  take-off to landing, divided by 360 degrees (an Axel shows its extra half turn).

All jumps of one skater and camera are joined into one video (each clip whole, no gap) and run once with ``gamst recipe
run body-rotation``. Each ``spin.jump`` event is matched one to one to the jump whose air time it overlaps most; the
turns counted are compared with the capture's turns (absolute error; share within half a turn; share whose rounded
turns equal the capture's). FS-Jump3D is CC BY-NC-SA 4.0: local evaluation only.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import subprocess
import sys
import time

RUN = 'import sys; from gamst.recipes import main; main(sys.argv[1:])'


def trajectory(markers, name, frames):
    marker = next(item for item in markers if item['Name'] == name)
    values = [None] * frames
    for part in marker['Parts']:
        start = part['Range']['Start']
        for offset, value in enumerate(part['Values']):
            if 0 <= start - 1 + offset < frames:
                values[start - 1 + offset] = value[:3]
    return values


def capture_truth(path, lift_mm):
    """(take-off frame, landing frame, turns in the air) of one jump, from its capture; None when no flight is seen.

    The capture's floor height drifts by up to 0.2 m across the rink, so the flight is found around the highest pelvis
    position: the frames on both sides of it while every heel and toe marker is more than ``lift_mm`` above the lowest
    foot within one second of that peak."""
    data = json.loads(Path(path).read_text())
    frames = data['Timebase']['Range']['End'] - data['Timebase']['Range']['Start'] + 1
    left, right = (trajectory(data['Markers'], name, frames) for name in ('L_ASIS', 'R_ASIS'))
    pelvis = trajectory(data['Markers'], 'C_HIP', frames)
    feet = [trajectory(data['Markers'], name, frames) for name in ('L_HEEL', 'R_HEEL', 'L_Toe', 'R_Toe')]
    low = [min(f[i][2] for f in feet) if all(f[i] for f in feet) else None for i in range(frames)]
    heights = [(p[2], i) for i, p in enumerate(pelvis) if p]
    if not heights:
        return None
    peak = max(heights)[1]
    near = sorted(v for v in low[max(0, peak - 60):peak + 61] if v is not None)
    if not near:
        return None
    floor = near[len(near) // 10]
    up = lambda i: 0 <= i < frames and low[i] is not None and low[i] > floor + lift_mm
    if not up(peak):
        return None
    first, last = peak, peak
    while up(first - 1):
        first -= 1
    while up(last + 1):
        last += 1
    best = (first, last)
    if best[1] - best[0] < 6:       # under 0.1 s at 60 Hz: not a jump
        return None
    angle, total, previous = None, 0., None
    for i in range(best[0], best[1] + 1):
        if i >= frames or not left[i] or not right[i]:
            continue
        angle = math.atan2(left[i][1] - right[i][1], left[i][0] - right[i][0])
        if previous is not None:
            step = (angle - previous + math.pi) % (2 * math.pi) - math.pi
            total += step
        previous = angle
    return best[0], best[1], abs(total) / (2 * math.pi)


def probe(video):
    out = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_frames', '-show_entries',
                          'stream=r_frame_rate,nb_read_frames', '-of', 'json', str(video)], check=True,
                         capture_output=True, text=True).stdout
    stream = json.loads(out)['streams'][0]
    num, den = (int(v) for v in stream['r_frame_rate'].split('/'))
    return num / den, int(stream['nb_read_frames'])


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


def score(jumps, found):
    """Each jump matched one to one to the found ``spin.jump`` (start, end, turns in seconds) whose air time overlaps
    it most: the rows, and the scores."""
    used, rows = set(), []
    for jump in jumps:
        options = [(min(e['end'], jump['landing_s']) - max(e['start'], jump['takeoff_s']), i)
                   for i, e in enumerate(found) if i not in used]
        overlap, i = max(options, default=(0, None))
        if i is not None and overlap > 0:
            used.add(i)
        rows.append(dict(jump, counted=found[i]['turns'] if i is not None and overlap > 0 else None))
    seen = [row for row in rows if row['counted'] is not None]
    errors = [abs(row['counted'] - row['turns']) for row in seen]
    return rows, dict(jumps=len(jumps), jumps_found=len(seen), extra_jumps=len(found) - len(used),
                      mean_abs_turn_error=round(sum(errors) / len(errors), 3) if errors else None,
                      within_half_turn=round(sum(e <= .5 for e in errors) / len(jumps), 3) if jumps else None,
                      rounded_equal=round(sum(round(r['counted']) == round(r['turns']) for r in seen) / len(jumps), 3)
                      if jumps else None)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--fsjump3d', required=True, help='folder with skater_X/cam_N/*.mp4 and json/Skater_X/')
    parser.add_argument('--skater', default='A')
    parser.add_argument('--cam', type=int, default=1)
    parser.add_argument('--lift-mm', type=float, default=100.)
    parser.add_argument('--stack', default='sota')
    parser.add_argument('--timing', choices=['realtime', 'post'], default='post')
    parser.add_argument('--out', required=True)
    parser.add_argument('--rescore', action='store_true', help='score the run already in --out again (no new run)')
    args, extra = parser.parse_known_args(argv)
    extra = [item for item in extra if item != '--']
    root, out = Path(args.fsjump3d), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    jumps, clips, at = [], [], 0.
    for video in sorted((root / f'skater_{args.skater}' / f'cam_{args.cam}').glob('*.mp4')):
        kind = video.stem.rsplit('_', 1)[0]
        capture = root / 'json' / f'Skater_{args.skater}' / kind / f'{video.stem}.json'
        if kind == 'Comb' or not capture.exists():      # combinations hold several jumps: left out
            continue
        fps, frames = probe(video)
        truth = capture_truth(capture, args.lift_mm)
        if truth is not None:
            jumps.append(dict(name=video.stem, kind=kind, takeoff_s=at + truth[0] / fps, landing_s=at + truth[1] / fps,
                              turns=round(truth[2], 3)))
        clips.append(video)
        at += frames / fps
    listing = out / 'clips.txt'
    listing.write_text(''.join(f"file '{clip.resolve()}'\n" for clip in clips))
    video = out / 'jumps.mp4'
    if not video.exists() and not args.rescore:
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', str(listing), '-c:v', 'libx264',
                        '-preset', 'veryfast', '-crf', '18', '-pix_fmt', 'yuv420p', '-an', str(video)], check=True)
    started, code = time.monotonic(), 0
    if not (args.rescore and (out / 'run.log').exists()):
        code = subprocess.call([sys.executable, '-c', RUN, 'run', 'body-rotation', '--stack', args.stack, '--timing',
                                args.timing, '--video', str(video), '--headless', '--max-records', '400000', '--store',
                                str(out / 'run.db'), '--report', str(out / 'report.json'), *extra],
                               stdout=open(out / 'run.log', 'w'), stderr=subprocess.STDOUT)
    wall = time.monotonic() - started
    report = json.loads((out / 'report.json').read_text()) if (out / 'report.json').exists() else {}
    start_ms = report.get('start_ms', 0)
    found = [dict(start=(e['start_ms'] - start_ms) / 1000, end=(e['end_ms'] - start_ms) / 1000, turns=e['turns'])
             for e in logged_events(out / 'run.log', 'sports.spin') if e.get('event') == 'spin.jump']
    rows, scores = score(jumps, found)
    summary = dict(stack=args.stack, timing=args.timing, skater=args.skater, cam=args.cam, **scores,
                   capture_turns=sorted(round(j['turns'], 2) for j in jumps), exit_code=code, wall_s=round(wall, 1),
                   run_s=report.get('run_s'), seconds=round(at, 1))
    (out / 'summary.json').write_text(json.dumps(dict(summary=summary, jumps=rows), indent=1))
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
