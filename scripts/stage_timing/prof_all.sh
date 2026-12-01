#!/bin/bash
# Every bottleneck run, one after the other, each through try-it/guard.sh (shared lock, memory guard), then the summary.
#   prof_all.sh TAG [man|gwan|both]      e.g. prof_all.sh quiet both   (after closing the other heavy apps)
# Writes testbed/rtgap/prof/TAG_<clip>_<variant>/ and prints prof_sum.py's table for each.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"; G=/Users/jinminseong/Desktop/catch-your-mind/.local-run/try-it/guard.sh
tag=${1:?TAG}; which=${2:-both}
clips=(man gwan); [ "$which" = man ] && clips=(man); [ "$which" = gwan ] && clips=(gwan)
names=()
for clip in "${clips[@]}"; do for variant in full nobind faceonly; do
  name=${tag}_${clip}_${variant}
  GAMST_SPILL_FLOOR_GB=5 "$G" "bn-$name" "$HERE/prof_run.sh" "$name" "$clip" "$variant" || echo "$name failed rc=$?"
  names+=("$name")
done; done
python3 "$HERE/prof_sum.py" "${names[@]}"
