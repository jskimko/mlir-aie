#!/bin/bash
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Stale-ELF check: a copy of an existing build dir must run no aiecc step for its own flags, and must run one
# when only <knob> changes. Usage: test_flagstamp.sh <rung dir> <builddir> "<base flags>" <KNOB=value>
#
# Real make, not make -n: the .genflags and per-ELF stamps hang off a phony force target, which make -n always
# counts as remade, so -n plans aiecc for every dir. aiecc is shadowed by a no-op on PATH, so a planned aiecc step
# prints its "==>  aiecc" line and costs nothing.
set -u
cd "$1" || exit 2
src=$2 base=$3 knob=$4 tmp=zz_flagstamp_$$
rm -rf $tmp && cp -a "$src" $tmp
mkdir -p $tmp/.fakebin && printf '#!/bin/sh\nexit 0\n' > $tmp/.fakebin/aiecc && chmod +x $tmp/.fakebin/aiecc
fakepath=$PWD/$tmp/.fakebin:$PATH
same=$(PATH=$fakepath make BUILDDIR=$tmp $base all 2>&1 | grep -c '==>  aiecc')
changed=$(PATH=$fakepath make BUILDDIR=$tmp $base $knob all 2>&1 | grep -c '==>  aiecc')
rm -rf $tmp
echo "same=$same changed=$changed"
[ "$same" = 0 ] && [ "$changed" -ge 1 ]
