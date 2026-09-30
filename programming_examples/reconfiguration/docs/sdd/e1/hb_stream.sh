#!/usr/bin/env bash
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# E1 revision 4, HB: the host-memory-bandwidth co-runner (an aggressor, not a measurement).
#
#   hb_stream.sh <level> <duration_s> <log>
#
# Runs McCalpin's STREAM (the reference stream.c, fetched once into $TMPDIR/hb_stream and compiled there with
# gcc -O3 -fopenmp -DSTREAM_ARRAY_SIZE=80000000: 3 x 640 MB arrays, far past the L3) back to back for duration_s
# seconds at an intensity level, and appends one line per STREAM run to <log>:
#   <epoch_s> level=<L> threads=<T> cpus=<list> copy=<MB/s> scale=<MB/s> add=<MB/s> triad=<MB/s>
# (each STREAM function's best rate over its NTIMES passes), then a summary line:
#   <epoch_s> level=<L> SUMMARY runs=<n> triad_median=<MB/s> copy_median=<MB/s>
# Levels: 0 = no co-runner (logs that and sleeps the duration, so a campaign starts every level the same way),
# 1/2/3 = 4/8/16 OpenMP threads of the 32 (16 cores x 2 SMT; CPU c and c+16 share a core; cores 0-7 are CCD 0,
# 8-15 CCD 1), pinned (taskset + OMP_PROC_BIND), one thread per core first, never on core 0 (CPUs 0, 16: the NPU
# host thread's, e.g. lv_campaign COND=pin0). One CCD's fabric link caps STREAM near 62 GB/s triad, both near
# 117 GB/s (2026-09-29, this SoC), so the levels ramp by CCDs, not only threads:
#   1: 4 threads, CPUs 12-15 (CCD 1)            ~62 GB/s triad
#   2: 8 threads, CPUs 4-7,12-15 (4 per CCD)    ~117 GB/s
#   3: 16 threads, CPUs 1-15,24 (every core but 0, one SMT sibling)  the fabric saturated (~101-116 GB/s), the most
#      outstanding requests
# It never runs during a build: it refuses to start, and stops (exit 3), while a compile runs (HB_BUILD_PATTERN, a
# pgrep -f pattern; default aiecc, clang, xchesscc, peano's opt/llc, gcc/cc1, cmake, ninja). Run it in the
# background for the length of one campaign invocation. No run outlasts the duration (a run the previous one's
# length says would overrun is not started, and timeout(1) cuts one that does, discarded); SIGTERM/INT/HUP end it,
# kill its STREAM child and still write the SUMMARY. The downloaded stream.c must match the reference sha256.
# Test hooks: HB_STREAM_BIN (a STREAM-compatible binary; skips the fetch and build), HB_BUILD_PATTERN, HB_GPU_BIN (an executable taking <duration_s> <log>, in place of hb_gpu.py).
set -euo pipefail

usage() {
  echo "usage: hb_stream.sh <level 0-3|g|g2> <duration_s> <log>" >&2
  exit 2
}
[ $# -eq 3 ] || usage
level=$1 dur=$2 log=$3
gpu=0
case "$level" in 0) thr=0 cpus="" ;; 1) thr=4 cpus=12-15 ;; 2) thr=8 cpus=4-7,12-15 ;; 3) thr=16 cpus=1-15,24 ;;
  g) thr=0 cpus="" gpu=1 ;; g2) thr=8 cpus=4-7,12-15 gpu=1 ;; *) usage ;; esac
[[ "$dur" =~ ^[0-9]+$ ]] || usage

pat=${HB_BUILD_PATTERN:-'[a]iecc|[c]lang |[x]chesscc|bin/[o]pt |bin/[l]lc |[c]c1 |[c]c1plus|[c]make|[n]inja'}
building() { pgrep -f "$pat" > /dev/null 2>&1; }
now() { date +%s; }
STREAM_SHA256=a52bae5e175bea3f7832112af9c085adab47117f7d2ce219165379849231692b
if building; then
  echo "$(now) level=$level REFUSED: a build is running ($(pgrep -af "$pat" | head -1))" >> "$log"
  exit 3
fi

if [ "$level" = 0 ]; then
  echo "$(now) level=0 threads=0 no co-runner" >> "$log"
  sleep "$dur"
  exit 0
fi

bin=${HB_STREAM_BIN:-}
if [ -z "$bin" ] && [ "$level" != g ]; then
  d="${TMPDIR:?TMPDIR must be the workspace tmp}/hb_stream"
  mkdir -p "$d"
  [ -s "$d/stream.c" ] || curl -fsSL https://www.cs.virginia.edu/stream/FTP/Code/stream.c -o "$d/stream.c"
  # the reference stream.c, v5.10 (2013/01/17), as fetched 2026-09-29
  if ! echo "$STREAM_SHA256  $d/stream.c" | sha256sum -c --quiet - > /dev/null 2>&1; then
    echo "$(now) level=$level ERROR: $d/stream.c sha256 $(sha256sum "$d/stream.c" | cut -d' ' -f1) is not the reference $STREAM_SHA256" >> "$log"
    exit 4
  fi
  bin="$d/stream_80M"
  if [ ! -x "$bin" ] || [ "$d/stream.c" -nt "$bin" ]; then
    gcc -O3 -fopenmp -DSTREAM_ARRAY_SIZE=80000000 "$d/stream.c" -o "$bin"
  fi
fi

child="" gpuchild="" done_=0
raw=$(mktemp "${TMPDIR:?}/hb_stream_raw.XXXXXX")
triads=() copies=()
med() {
  [ $# -gt 0 ] || { echo NA; return; }
  printf '%s\n' "$@" | sort -g | awk '{v[NR]=$1} END {print (NR%2 ? v[(NR+1)/2] : (v[NR/2]+v[NR/2+1])/2)}'
}
# Every way out (the duration, SIGTERM/INT/HUP, a build starting, an error) kills the STREAM child and writes the
# SUMMARY of the runs completed so far.
finish() {
  [ -n "$child" ] && { kill "$child" 2> /dev/null || true; }
  [ -n "$gpuchild" ] && { kill "$gpuchild" 2> /dev/null || true; }
  rm -f "$raw"
  if [ "$done_" = 0 ]; then
    done_=1
    echo "$(now) level=$level SUMMARY runs=${#triads[@]} triad_median=$(med "${triads[@]}") copy_median=$(med "${copies[@]}")" >> "$log"
  fi
}
trap finish EXIT
trap 'exit 0' TERM INT HUP
end=$(($(now) + dur))
last=0
# levels g / g2: the integrated-GPU streaming co-runner (hb_gpu.py, pinned to CPU 8, which STREAM levels 1-3 do not use),
# alone (g) or beside STREAM level 2 (g2). Its per-2-s copy rate goes to the same log.
gpu_dead() {  # the GPU child is gone before the duration: log an ERROR and fail (a campaign must not run silently unloaded)
  local rc=${1:-0}
  if [ -n "$gpuchild" ]; then wait "$gpuchild" || rc=$?; gpuchild=""; fi
  echo "$(now) level=$level ERROR: the GPU co-runner exited (rc=$rc) before the duration" >> "$log"
  exit 1
}
if [ "$gpu" = 1 ]; then
  if [ -n "${HB_GPU_BIN:-}" ]; then gpucmd=("$HB_GPU_BIN"); else gpucmd=(python3 "$(dirname "${BASH_SOURCE[0]}")/hb_gpu.py"); fi
  taskset -c 8 "${gpucmd[@]}" "$dur" "$log" &
  gpuchild=$!
  if [ "$level" = g ]; then
    grc=0
    wait "$gpuchild" || grc=$?
    gpuchild=""
    # a clean exit at the full duration is the normal end; anything earlier, or a nonzero rc, is a failure
    if [ "$grc" = 0 ] && [ "$(now)" -ge "$end" ]; then exit 0; fi
    gpu_dead "$grc"
  fi
  # g2: give the GPU child until its first rate line (or death) before STREAM starts, so a failed start is seen by the caller's warm-up check
  for _ in $(seq 1 100); do
    kill -0 "$gpuchild" 2> /dev/null || gpu_dead
    grep -q "level=g gpu copy=" "$log" 2> /dev/null && break
    sleep 0.1
  done
fi
rate() { awk -v f="$1:" '$1 == f { print $2 }' <<< "$2"; }
while :; do
  rem=$((end - $(now)))
  # bound the last run within the duration: never start one the previous run's length says would overrun
  [ "$rem" -gt 0 ] && [ "$last" -le "$rem" ] || break
  if building; then
    echo "$(now) level=$level STOPPED: a build started" >> "$log"
    exit 3
  fi
  if [ "$gpu" = 1 ] && ! kill -0 "$gpuchild" 2> /dev/null; then gpu_dead; fi
  t0=$(now)
  OMP_NUM_THREADS=$thr OMP_PROC_BIND=true timeout -s TERM "$rem" taskset -c "$cpus" "$bin" > "$raw" 2>&1 &
  child=$!
  rc=0
  wait "$child" || rc=$?
  child=""
  if [ "$gpu" = 1 ] && [ "$(now)" -lt "$end" ] && ! kill -0 "$gpuchild" 2> /dev/null; then gpu_dead; fi
  last=$(($(now) - t0))
  if [ "$rc" = 124 ]; then
    echo "$(now) level=$level run cut at the duration (discarded)" >> "$log"
    break
  fi
  out=$(cat "$raw")
  c=$(rate Copy "$out") s=$(rate Scale "$out") a=$(rate Add "$out") t=$(rate Triad "$out")
  if [ -z "$t" ]; then
    echo "$(now) level=$level ERROR: no Triad line from $bin" >> "$log"
    exit 1
  fi
  echo "$(now) level=$level threads=$thr cpus=$cpus copy=$c scale=$s add=$a triad=$t" >> "$log"
  triads+=("$t") copies+=("$c")
done
