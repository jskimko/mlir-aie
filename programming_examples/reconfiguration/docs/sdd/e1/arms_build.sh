#!/bin/bash
# usage: arms_build.sh <arms.txt> [jobs]  -- build every distinct builddir of a campaign arms file from scratch
# (make BUILDDIR=<dir> clean, then make BUILDDIR=<dir> <knobs> all; COND/WARMUP/ITERS/DATA_ENTRY/EMPTY_ENTRY/CFG_ENTRY are run knobs
# and are dropped), <jobs>-wide (default 4) with AIECC_JOBS=4 (AIECC_DEV=1: build/bin aiecc first). One log per dir in $TMPDIR/build_<arms>/<dir>.log;
# prints "<dir> rc=<rc>" per dir and a tally. Never run during a timed campaign.
source ${TMPDIR:?export TMPDIR=<workspace>/tmp}/env.sh >/dev/null 2>&1
arms=$1 jobs=${2:-4}
E1=$(cd "$(dirname "$0")" && pwd)
# AIECC_DEV=1: the repo's build/bin aiecc first on PATH (probe flags such as --cp-probe-commands exist only there)
[ "${AIECC_DEV:-0}" = 1 ] && export PATH=$(cd "$E1/../../../../.." && pwd)/build/bin:$PATH
R=$E1/../../..
L=$TMPDIR/build_$(basename "$arms" .txt); mkdir -p "$L"
declare -A RUNG=([17]=17-whole-array-matmul [18]=18-reconfig-scaling [19]=19-ctrl-multicast-bench [20]=20-decode-union)
grep -v '^#' "$arms" | grep . | while read -r rung lab knobs; do
  dir=${lab#*@}
  k=$(echo "$knobs" | tr ' ' '\n' | grep -v '^\(COND\|WARMUP\|ITERS\|DATA_ENTRY\|EMPTY_ENTRY\|CFG_ENTRY\)=' | tr '\n' ' ')
  echo "${RUNG[$rung]}|$dir|$k"
done | sort -u -t'|' -k2,2 | xargs -P "$jobs" -I{} bash -c '
  IFS="|" read -r rd dir k <<< "{}"
  cd '"$R"'/$rd && { make BUILDDIR=$dir clean && AIECC_JOBS=4 make BUILDDIR=$dir $k all; } > '"$L"'/$dir.log 2>&1
  echo "$dir rc=$?"' | tee "$L/tally.txt"
echo "tally: $(grep -c 'rc=0$' "$L/tally.txt")/$(wc -l < "$L/tally.txt") rc=0"
