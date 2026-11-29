#!/bin/bash
# One post-mode run of the 2026-11-28 realtime-post-gap configuration with stage timing (hook/sitecustomize.py),
# the uptime load sampled every 10 s, and the top CPU processes at the start. Run it through try-it/guard.sh:
#   guard.sh NAME prof_run.sh NAME gwan|man full|nobind|faceonly
#     full     = Main's chosen configuration (RTMW-l + YOLOX-m, SCRFD + LVFace + PersonViT binding), the post control
#     nobind   = --without person_binding (pose + rule/examples only; a speed ablation, not an accuracy option)
#     faceonly = person_binding.body=off (SCRFD + LVFace, no PersonViT; a speed ablation)
# Outputs: try-it/testbed/rtgap/prof/NAME/ (prof/*.jsonl per process, load.txt, top.txt, log, report). Summary: prof_sum.py NAME.
# Measured with it: docs/measurements/realtime-post-gap-2026-11-28.md, section "해석 (사장님과 함께, 2026-11-30)".
set -u
T=/Users/jinminseong/Desktop/catch-your-mind/.local-run/try-it
TB="/Users/jinminseong/Desktop/홍명보/gamst/GAMST TestBed"
HERE="$(cd "$(dirname "$0")" && pwd)"
W=${GAMST_SRC:-$(cd "$HERE/../.." && pwd)}      # the GAMST checkout whose code runs (default: this one)
n=$1; short=$2; variant=$3
if [ "$short" = man ]; then V="$TB/감스트 맨까송 - 맨가대(가습기X김바쏘).mp4"; EX=$T/testbed/action_eval/man_best.json
else V="$TB/감스트-관제탑 모음집.mp4"; EX=$T/testbed/gemini_live/gamst/gwan_search.json; fi
O=$T/testbed/rtgap/prof/$n; rm -rf "$O"; mkdir -p "$O/prof"
free_kb=$(df -k ~ | tail -1 | awk '{print $4}'); floor_gb=${GAMST_SPILL_FLOOR_GB:-5}
echo "$(date +%T) free $((free_kb / 1024)) MB on ~ (floor ${floor_gb} GB)" > "$O/df.txt"
if [ "$free_kb" -lt $((floor_gb * 1024 * 1024 + 300 * 1024)) ]; then echo "STOP: $((free_kb / 1024)) MB free"; exit 3; fi
uptime > "$O/uptime_before.txt"
ps -Ao pcpu,pmem,comm -r | head -15 > "$O/top.txt"
( while true; do echo "$(date +%s) $(sysctl -n vm.loadavg)"; sleep 10; done ) > "$O/load.txt" 2>/dev/null &
sampler=$!
trap 'kill $sampler 2>/dev/null' EXIT
export PYTHONPATH=$HERE/hook:$W GAMST_PROF_DIR=$O/prof GAMST_NO_STAR_PROMPT=1 GAMST_SPILL_FLOOR_GB=5
BIND=(--person testbed/identity/clips/감스트.person.json
  --set person_binding.face_threshold=0.15 --set person_binding.face_reject=0.1 --set person_binding.reject_after=2
  --set person_binding.body_threshold=0.85 --set person_binding.reach_back=true)
case "$variant" in
  full) ARGS=("${BIND[@]}") ;;
  faceonly) ARGS=("${BIND[@]}" --set person_binding.body=off) ;;
  nobind) ARGS=(--without person_binding) ;;
  *) echo "variant is full|nobind|faceonly"; exit 2 ;;
esac
cd "$T"
start=$(python3 -c 'import time; print(time.time())')
host/bin/python -m gamst.eval.pose_dump record "$O/dump.jsonl.gz" -- person-action-count --video "$V" --timing post \
  --headless --max-records 200000 --report "$O/report.json" --exemplar "$EX" \
  --profile testbed/idrecall/profile-identity-scrfd.json "${ARGS[@]}" ${EXTRA:-} > "$O/log" 2>&1
rc=$?
python3 -c "import time,sys; print(round(time.time()-float(sys.argv[1]),1))" "$start" > "$O/wall_s"
uptime > "$O/uptime_after.txt"
df -k ~ | tail -1 | awk '{print "free after", int($4/1024), "MB"}' >> "$O/df.txt"
# dump.jsonl.gz kept: score.py can check that timing did not change the events
echo "$n rc=$rc wall_s=$(cat "$O/wall_s")"
exit $rc
