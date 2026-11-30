#!/bin/bash
# run.sh NAME gwan|man post|realtime [prof]   (the 2026-11-28 realtime-post-gap configuration; EXTRA="--set ..." adds)
# Inputs under ~/g: clips/{gwan,man}.mp4, testbed/{man_best.json,gwan_search.json,감스트.person.json}, the profile from
# setup.sh. prof: the scripts/stage_timing hook (summary: PROF_ROOT=~/g/out/prof python3 scripts/stage_timing/prof_sum.py NAME).
set -u
G=$HOME/g; n=$1; clip=$2; timing=$3; prof=${4:-}
V=$G/clips/$clip.mp4
if [ "$clip" = man ]; then EX=$G/testbed/man_best.json; else EX=$G/testbed/gwan_search.json; fi
O=$G/out; mkdir -p $O
export GAMST_NO_STAR_PROMPT=1 GAMST_SPILL_FLOOR_GB=5
PP=$G/code
if [ -n "$prof" ]; then
  P=$O/prof/$n; rm -rf $P; mkdir -p $P/prof; PP=$G/code/scripts/stage_timing/hook:$G/code; export GAMST_PROF_DIR=$P/prof
  uptime > $P/uptime_before.txt
  ( while true; do echo "$(date +%s) { $(cut -d' ' -f1-3 /proc/loadavg) }"; sleep 10; done ) > $P/load.txt 2>/dev/null &
  sampler=$!
fi
export PYTHONPATH=$PP
if [ "$timing" = post ]; then TIMING="--timing post"; else TIMING="--realtime"; fi
nvidia-smi --query-gpu=timestamp,utilization.gpu,memory.used --format=csv,noheader -l 2 > $O/$n.gpu.csv 2>/dev/null &
gsm=$!
df -k $HOME | tail -1 | awk '{print "free before", int($4/1024), "MB"}' > $O/$n.df
start=$(date +%s.%N)
$G/host/bin/python -m gamst.eval.pose_dump record "$O/$n.jsonl.gz" -- person-action-count --video "$V" $TIMING \
  --headless --max-records 200000 --report "$O/$n.report.json" --exemplar "$EX" \
  --person $G/testbed/감스트.person.json --profile ${PROFILE:-$G/testbed/profile-cuda.json} \
  --set person_binding.face_threshold=0.15 --set person_binding.face_reject=0.1 --set person_binding.reject_after=2 \
  --set person_binding.body_threshold=0.85 --set person_binding.reach_back=true ${EXTRA:-} > "$O/$n.log" 2>&1
rc=$?
python3 -c "import time,sys; print(round(time.time()-float(sys.argv[1]),1))" "$start" > "$O/$n.wall_s"
kill $gsm 2>/dev/null
df -k $HOME | tail -1 | awk '{print "free after", int($4/1024), "MB"}' >> $O/$n.df
if [ -n "$prof" ]; then kill $sampler 2>/dev/null; cp "$O/$n.report.json" $P/report.json; cp "$O/$n.wall_s" $P/wall_s; uptime > $P/uptime_after.txt; fi
echo "$n rc=$rc wall_s=$(cat "$O/$n.wall_s")"
exit $rc
