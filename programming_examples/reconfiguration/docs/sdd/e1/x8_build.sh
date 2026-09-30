#!/bin/bash
# usage: x8_build.sh <run dir> <method|expand> <tag> [iron root]: build-only llama fused decode ELF; AIECC_EXTRA_FLAGS from env
# Workspace: TMPDIR must be the workspace tmp dir (it holds env.sh, llama_env.sh, x8_build_only.py, c_llama_stamp.py,
# which are workspace-local and untracked). S is this script's directory (the tracked siblings). IRON_LLAMA is the
# amd-iron-ctrlpkt llama_3.2_1b dir (commit 12fcfbd, branch ctrl-pkt-reconf-bcast-0-llama); default: beside the workspace.
T=${TMPDIR:?export TMPDIR=<workspace>/tmp}
S=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
IRON_LLAMA=${IRON_LLAMA:-$T/../amd-iron-ctrlpkt/iron/applications/llama_3.2_1b}
source $T/env.sh >/dev/null 2>&1; source $T/llama_env.sh >/dev/null 2>&1
if [ -n "$4" ]; then source $4/iron/applications/llama_3.2_1b/reconfig_env.sh 2>/dev/null; export X8_LLAMA_DIR=$4/iron/applications/llama_3.2_1b; fi
cd $1
{ echo "flags=[$AIECC_EXTRA_FLAGS] iron=$(python -c 'import iron;print(iron.__file__)') mlir-aie=$(git -C $MLIR_AIE rev-parse --short HEAD)"; AIECC_JOBS=${AIECC_JOBS:-4} python $T/x8_build_only.py $2; echo "rc=$?"; } > $T/x8_build_$3.log 2>&1
