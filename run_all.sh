#!/usr/bin/env bash
# The whole benchmark: every workload at SF10 and SF100, JOB once.
#   MO_PORT=6001 DATA=/nvme/graph-bench ./run_all.sh            # SF10 and SF100
#   SCALES="1" RUN_ARGS="--runs 2 --params 2" ./run_all.sh       # a quick debugging pass
# Finished steps are skipped, so it can be started again after a failure.
set -euo pipefail
cd "$(dirname "$0")"

DATA=${DATA:-data}
SCALES=${SCALES:-10 100}
OUT=${OUT:-results/$(date +%Y%m%d-%H%M%S)}
read -r -a run_args <<< "${RUN_ARGS:-}"
status=0

for sf in $SCALES; do
  uv run graphbench all --workloads bi,interactive,lsqb,path --sf "$sf" --data "$DATA" \
    --out "$OUT" ${run_args[@]+"${run_args[@]}"} || status=1
done
uv run graphbench all --workloads job --data "$DATA" --out "$OUT" ${run_args[@]+"${run_args[@]}"} || status=1
echo "report: $OUT/report.md"
exit "$status"
