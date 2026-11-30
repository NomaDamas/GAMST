#!/bin/bash
# Ablations on 맨까송 post: where does GPU post differ from the Mac's? (run.sh takes PROFILE=...)
# allcpu stalled at clip second 16 on the L4 VM (docs/measurements/realtime-gpu-gcp-2026-11-30.md 4).
cd ~/g
python3 - <<'PY'
import json, os
G = os.path.expanduser('~/g'); base = json.load(open(f'{G}/testbed/profile-cuda.json'))
def variant(name, rtmw, emb):
    d = json.loads(json.dumps(base))
    for e in (d['roles']['vision.pose'], d['candidates']['rtmw.l_384x288']):
        e['config']['device'] = rtmw
    for r in ('vision.face_identity', 'vision.body_identity'):
        d['roles'][r]['config']['device'] = emb
    json.dump(d, open(f'{G}/testbed/profile-{name}.json', 'w'), indent=1, ensure_ascii=False)
variant('embcpu', 'cuda', 'cpu')     # = the Mac's split (face/body on the CPU), RTMW on CUDA instead of CoreML
variant('allcpu', 'cpu', 'cpu')      # fp32 CPU reference for everything
PY
for v in embcpu allcpu; do
  echo "$(date -u +%T) start man_$v"; PROFILE=$HOME/g/testbed/profile-$v.json bash run.sh man_post_$v man post; echo "$(date -u +%T) done"
done
echo ABLDONE
