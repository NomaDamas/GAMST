"""Stage timing of one prof_run.sh run -> summary.json (and a printed table).

    python3 prof_sum.py NAME [NAME ...]

Per frame: a stage's ms that belong to one capture frame (a batched model call is shared by its frames: the pose
session by crops, the detector and the rest evenly). mean = total / frames of the clip; p95 over frames.
Per call: each model call's own wall and the CPU time of its process during it (CPU << wall: ran on the GPU/ANE)."""
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(os.environ.get("PROF_ROOT", "/Users/jinminseong/Desktop/catch-your-mind/.local-run/try-it/testbed/rtgap/prof"))


def pct(values, q):
    if not values:
        return None
    values = sorted(values)
    return values[min(len(values) - 1, int(round(q * (len(values) - 1))))]


def stats(values):
    return dict(n=len(values), mean=round(sum(values) / len(values), 2) if values else None,
                p50=round(pct(values, .5), 2) if values else None, p95=round(pct(values, .95), 2) if values else None,
                total_s=round(sum(values) / 1000, 1))


def load(name):
    d = ROOT / name
    procs = {}
    for f in sorted((d / 'prof').glob('*.jsonl')):
        rows = []
        for line in f.open():
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
        kinds = {r['s'] for r in rows}
        role = 'host' if 'h.decode' in kinds else 'pose' if 'w.rtmw.batch' in kinds else \
            'face' if 'w.face.total' in kinds else 'body' if 'w.personvit' in kinds else None
        if role:
            procs.setdefault(role, []).append(rows)
    report = json.loads((d / 'report.json').read_text())
    loads = [float(line.split()[2]) for line in (d / 'load.txt').read_text().splitlines() if len(line.split()) > 3]
    return d, procs, report, loads


def summarize(name):
    d, procs, report, loads = load(name)
    frames, run_s = report['frames'], report['run_s']
    fps = (report['pipeline']['inputs']['camera'].get('start') or {}).get('fps') or 30.
    host = [r for rows in procs['host'] for r in rows]
    decode = [r for r in host if r['s'] == 'h.decode']
    fps_guess = 1000 * (len(decode) - 1) / (decode[-1]['ts'] - decode[0]['ts']) if len(decode) > 1 else 30.
    clip_s = frames / fps_guess
    per = defaultdict(lambda: defaultdict(float))     # ts -> stage -> ms
    persons = {}
    calls = defaultdict(list)                          # stage -> [(wall, cpu)]
    # ---- pose worker: detector and session calls come before their batch's record
    for rows in procs.get('pose', ()):
        pending = defaultdict(list)
        for r in rows:
            s = r['s']
            if s in ('w.yolox', 'w.yolox.session', 'w.rtmw.session'):
                pending[s].append(r)
                calls[s].append((r['w'], r['c']))
            elif s == 'w.rtmw.batch':
                calls[s].append((r['w'], r['c']))
                ts, crops = r['ts'], r['crops']
                det = sum(x['w'] for x in pending['w.yolox'])
                ses = sum(x['w'] for x in pending['w.rtmw.session'])
                rest = r['w'] - det - ses
                total_crops = sum(crops) or 1
                for t, c in zip(ts, crops):
                    per[t]['yolox'] += det / len(ts)
                    per[t]['rtmw'] += ses * c / total_crops
                    per[t]['pose_prepost'] += rest / len(ts)
                    persons[t] = c
                calls['yolox_per_batch'].append(len(pending['w.yolox']))
                pending.clear()
    for role, stages in (('face', ('w.scrfd', 'w.lvface', 'w.face.total')), ('body', ('w.personvit',))):
        for rows in procs.get(role, ()):
            for r in rows:
                if r['s'] in stages:
                    calls[r['s'] + ('.err' if r.get('err') else '')].append((r['w'], r['c']))
    # warm-up calls of the face/body models at load (one each) are in the counts; negligible at this scale
    rt_call = {}
    for r in host:
        s = r['s']
        if s == 'h.decode':
            per[r['ts']]['decode'] += r['w']
        elif s == 'h.binding':
            per[r['ts']]['binding'] += r['w']
            per[r['ts']]['identity_wait'] += r['wait']
            calls['h.binding.wait'].append((r['wait'], 0)) if r['wait'] > 0 else None
        elif s in ('h.exemplar', 'h.pose_channels', 'h.repetition'):
            per[r['ts']][s[2:]] += r['w']
        elif s == 'h.store':
            calls[s].append((r['w'], r['c']))
            if r.get('ts') is not None:
                per[r['ts']]['store'] += r['w']
        elif s == 'h.rtmw.call':
            calls[s].append((r['w'], r['c']))
            rt_call[r['ts'][0]] = r
        elif s == 'h.pose.module':
            calls[s].append((r['w'], r['c']))
            call = rt_call.get(r['ts'][0])
            if call:
                for t in r['ts']:
                    per[t]['pose_tracker_host'] += (r['w'] - call['w']) / len(r['ts'])
        elif s == 'h.embed.call':
            calls['h.embed.' + r.get('p', '?') + ('.err' if r.get('err') else '')].append((r['w'], r['c']))
    # pose IPC: host call minus worker batch, matched in order
    pose_batches = [r for rows in procs.get('pose', ()) for r in rows if r['s'] == 'w.rtmw.batch']
    by_first = {b['ts'][0]: b for b in pose_batches}
    for t0, call in rt_call.items():
        b = by_first.get(t0)
        if b:
            for t in call['ts']:
                per[t]['pose_ipc'] += (call['w'] - b['w']) / len(call['ts'])
    totals = [r for r in host if r['s'] == '_total']
    idle_ms = totals[-1]['idle_ms'] if totals else None
    host_cpu = totals[-1]['c'] if totals else None
    proc_cpu = {}
    for role, runs in procs.items():
        for rows in runs:
            t = [r for r in rows if r['s'] == '_total']
            if t:
                proc_cpu[role] = proc_cpu.get(role, 0) + t[-1]['c']
    stages = ['decode', 'yolox', 'rtmw', 'pose_prepost', 'pose_ipc', 'pose_tracker_host', 'identity_wait', 'binding',
              'exemplar', 'pose_channels', 'repetition', 'store']
    keys = sorted(per)
    if not any('store' in per[t] for t in keys) and calls.get('h.store'):     # a run before store records had ts
        share = sum(x[0] for x in calls['h.store']) / len(keys)
        for t in keys:
            per[t]['store'] = share
    table = {}
    for st in stages:
        values = [per[t].get(st, 0.) for t in keys]
        table[st] = dict(mean=round(sum(values) / frames, 2), p95=round(pct(values, .95) or 0, 2),
                         total_s=round(sum(values) / 1000, 1))
    by_n = defaultdict(lambda: defaultdict(list))
    for t in keys:
        n = persons.get(t)
        if n is None:
            continue
        row = per[t]
        by_n[n]['pose'].append(row['yolox'] + row['rtmw'] + row['pose_prepost'])
        by_n[n]['rtmw'].append(row['rtmw'])
        by_n[n]['identity_wait'].append(row['identity_wait'])
        by_n[n]['binding'].append(row['binding'])
        by_n[n]['exemplar'].append(row['exemplar'])
        by_n[n]['sum'].append(sum(row.get(k, 0.) for k in stages))
    persons_table = {n: dict(frames=len(v['pose']), **{k: round(sum(x) / len(x), 2) for k, x in v.items()},
                             identity_p95=round(pct(v['identity_wait'], .95), 1))
                     for n, v in sorted(by_n.items())}
    call_table = {}
    for s, values in calls.items():
        if s == 'yolox_per_batch':
            continue
        w = [x[0] for x in values]
        c = [x[1] for x in values]
        call_table[s] = dict(stats(w), cpu_mean=round(sum(c) / len(c), 2) if c else None,
                             cpu_over_wall=round(sum(c) / sum(w), 2) if sum(w) else None, per_frame=round(len(w) / frames, 3))
    modules = report['pipeline']['modules']
    result = dict(
        name=name, frames=frames, clip_s=round(clip_s, 1), run_s=run_s, wall_s=float((d / 'wall_s').read_text()),
        ms_per_frame=round(1000 * run_s / frames, 2), budget_ms=round(1000 / fps_guess, 2), rtf=round(run_s / clip_s, 3),
        host_idle_s=round(idle_ms / 1000, 1) if idle_ms is not None else None,
        host_idle_ms_per_frame=round(idle_ms / frames, 2) if idle_ms is not None else None,
        process_cpu_s={k: round(v / 1000, 1) for k, v in proc_cpu.items()},
        load_1min=dict(mean=round(sum(loads) / len(loads), 2) if loads else None, max=max(loads) if loads else None,
                       samples=len(loads)),
        uptime_before=(d / 'uptime_before.txt').read_text().strip(),
        per_frame=table, persons=persons_table, calls=call_table,
        busy_ms={k: v.get('busy_ms') for k, v in modules.items()},
        binding_state={k: (modules.get('person_binding') or {}).get('state', {}).get(k)
                       for k in ('face_embeddings', 'body_embeddings', 'jobs', 'scored_frames')},
        counts=report.get('counts'))
    (d / 'summary.json').write_text(json.dumps(result, indent=1, ensure_ascii=False))
    return result


def show(r):
    print(f"== {r['name']}: {r['frames']} frames, clip {r['clip_s']} s, run {r['run_s']} s, "
          f"{r['ms_per_frame']} ms/frame (budget {r['budget_ms']}), RTF {r['rtf']}, load1 {r['load_1min']}")
    print(f"   host idle (waiting on workers) {r['host_idle_s']} s = {r['host_idle_ms_per_frame']} ms/frame; "
          f"process CPU s {r['process_cpu_s']}")
    print('   per frame (ms): ' + ', '.join(f"{k} {v['mean']}/{v['p95']}" for k, v in r['per_frame'].items()))
    for n, v in r['persons'].items():
        print(f'   persons {n}: {v}')
    for s, v in sorted(r['calls'].items()):
        print(f'   call {s}: {v}')
    print(f"   busy_ms {r['busy_ms']}  binding {r['binding_state']}")


if __name__ == '__main__':
    for name in sys.argv[1:]:
        show(summarize(name))
