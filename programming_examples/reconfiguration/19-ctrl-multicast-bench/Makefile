##===- Makefile -----------------------------------------------------------===##
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
##===----------------------------------------------------------------------===##

name := ctrl_multicast_bench

# Output dir (see common.mk). Override BUILDDIR=build_<qual> to build in parallel
# out of this one rung dir with no collisions.
BUILDDIR ?= build

# Rung 19: the DEVICE make-or-break for WITHIN-COLUMN control multicast. ONE
# resident reconfigure design -- shim(0,0) -> memtile(0,1) -split-> FANOUT cores
# (0,2)..(0,1+FANOUT) -join-> memtile -> shim, each core out = in + 11*i (rung
# 18's oracle, NO external kernel) -- folded into ONE overlay ELF via aiecc
# --get-full-elf --reconfig-method=ctrlpkt. CTRL_MCAST=column (default) makes
# aiecc thread --ctrlpkt-multicast into the column-control-overlay pass,
# so the column's control DELIVERY leg collapses to ONE multi-dest packet_flow
# (a vertical multicast spine). `make run` dispatches the NUM configs in
# turn for WARMUP untimed + ITERS timed passes (the shared engine in
# common/harness.h) and the host (test.cpp) asserts every core's per-row output
# sentinel on every dispatch: all correct = multicast delivers; still-poison =
# transport-incomplete (localized); wrong value = mis-delivery. The latency it
# reports counts only correct dispatches, and the first failure stops the run.
# A refutation is a first-class result. Device-proven at FANOUT=2/3/4 over NUM=4 configs for
# every CLASS -- see the README's result and class-coverage tables.
#
# METHOD    loadpdi | write32 | ctrlpkt (default) -- delivery method (see common.mk).
# CTRL_MCAST off | column (default) | xroute | array -- overlay control grouping;
#           xroute (experimental) sources every controlled core from column 0's
#           shim, array (experimental) also multicasts to all of them from it.
# FANOUT    number of controlled core tiles in column 0 (rows 2..1+FANOUT); npu2
#           has 4 core rows (2..5), so FANOUT in 1..4. Start the device run at 2.
# PAD       int32 zero buffer per core (common.mk; PADTILE must be core): grows
#           the control payload without changing the result. Every core's pad is
#           identical, so it rides the multicast prefix.
NUM     ?= 1
FANOUT  ?= 2
# COLS columns 0..COLS-1 each hold the FANOUT core rows, all fed and drained
# through column 0's memtile (gen.py --cols). 1 (default) = one column.
COLS    ?= 1
DEPTH   ?= 1
CTRL_MCAST ?= column
# Delivery schedule: 1 (default) = shim-parallel, 0 = serial
# (--ctrlpkt-parallel-shims=false). Multicast works under both.
PARALLEL_SHIMS ?= 1
# Reconfiguration class config i varies (gen.py --class): core (default; the
# add constant), dma (every core's output gather order, rung 03's patterns on a
# 16-element slice), switch (which input slice's route reaches which core) or
# full (all three at once).
CLASS ?= core
ifneq ($(filter dma full,$(CLASS)),)
NELEM ?= 16
endif

# gen.py's --fanout DRIVES the design (FANOUT core tiles). --depth > FANOUT
# lifts the LAST core to row 1+DEPTH so the multicast spans NON-CONTIGUOUS rows
# at an unchanged destination count (the contrast that separates a destination-
# count ceiling from a trunk-depth one); it also sets --emit-ctrl-spine's spine
# (checkspine below). Recursive (`=`) and set BEFORE the include so common.mk's
# `GEN_FLAGS ?=` does not clobber it.
GEN_FLAGS = --fanout $(FANOUT) --depth $(DEPTH) --class $(CLASS)$(if $(filter-out 0,$(PAD)), --pad $(PAD))$(if $(filter-out 1,$(COLS)), --cols $(COLS))

# Force per-config designs to rebuild when FANOUT changes (common.mk's
# design_c%.mlir pattern rule keys only on gen.py/Makefile mtime; the stamp wires
# the flag VALUES in). Must be a simple `:=` set before the include.
DESIGN_STAMP := $(BUILDDIR)/.genflags

include ../common/common.mk

ifneq ($(PADTILE),core)
$(error rung 19 pads core tiles only (PADTILE=core), got PADTILE=$(PADTILE))
endif

# common.mk's make_args/stats_args carry PAD, METHOD and timing but not this
# rung's design knobs, so the sweep's sub-makes would rebuild at Makefile
# defaults. Ride them along (as rung 15 does).
SPAN_SRC_COL ?= -1
SPAN_GROUPS  ?=
r19_args   := NUM=$(NUM) FANOUT=$(FANOUT) COLS=$(COLS) DEPTH=$(DEPTH) CLASS=$(CLASS) \
	      CTRL_MCAST=$(CTRL_MCAST) PARALLEL_SHIMS=$(PARALLEL_SHIMS) SPAN_SRC_COL=$(SPAN_SRC_COL) \
	      SPAN_GROUPS=$(SPAN_GROUPS)
make_args  += $(r19_args)
stats_args += $(r19_args)

# The stamp file: rewritten only when GEN_FLAGS changes (cmp guard).
.PHONY: force-genflags
force-genflags:
$(BUILDDIR)/.genflags: force-genflags
	@mkdir -p $(BUILDDIR)
	@printf '%s\n' '$(GEN_FLAGS)' | cmp -s - $@ 2>/dev/null || \
	  printf '%s\n' '$(GEN_FLAGS)' > $@

# `make sweep`/`make stats` (common.mk) description string.
sweep_desc = N (= NUM) $(SWEEP)  ctrl-multicast configs, fanout=$(FANOUT) mcast=$(CTRL_MCAST) $(arm_desc)

# Overlay build: fold the NUM single-config designs into one overlay ELF and
# pass --ctrlpkt-multicast through aiecc (CTRL_MCAST default column => the
# column control-delivery leg is one multi-dest multicast; CTRL_MCAST=off =>
# the byte-identical per-tile single-dest baseline). Multicast is a ctrlpkt
# delivery mode (aiecc rejects it with any other method), so the multicast
# flags and tag apply only under METHOD=ctrlpkt.
mcast_on    := $(if $(filter ctrlpkt,$(METHOD)),$(filter column,$(CTRL_MCAST)))
overlay_sel := --get-full-elf --reconfig-method=$(METHOD) \
	       $(if $(filter ctrlpkt,$(METHOD)),--ctrlpkt-multicast=$(CTRL_MCAST) \
	       $(if $(filter 0,$(PARALLEL_SHIMS)),--ctrlpkt-parallel-shims=false))
# multicast=span: the column whose shim sources the prefix (-1 = lowest core
# column). It changes only aiecc flags, which the ELF's flags stamp tracks.
ifneq ($(SPAN_SRC_COL),-1)
overlay_sel += --ctrlpkt-span-src-col=$(SPAN_SRC_COL)
endif
# multicast=span: '/'-separated column ranges (e.g. 0-1/2-3), each one group
# sourced from its lowest column's shim (empty = one group of every core
# column). Also aiecc-only, tracked by the same stamp.
ifneq ($(SPAN_GROUPS),)
overlay_sel += --ctrlpkt-span-groups=$(SPAN_GROUPS)
endif
# Artifact name carries method (arm_tag) + multicast mode so column and off
# builds never collide in build/.
mcast_tag   := $(if $(mcast_on),_mcast)$(if $(filter ctrlpkt,$(METHOD)),$(if $(filter xroute array span,$(CTRL_MCAST)),_$(CTRL_MCAST)))
class_tag   := $(if $(filter-out core,$(CLASS)),_$(CLASS))
cols_tag    := $(if $(filter-out 1,$(COLS)),_c$(COLS))
ser_tag     := $(if $(filter ctrlpkt,$(METHOD)),$(if $(filter 0,$(PARALLEL_SHIMS)),_ser))
elf_tag     := $(tag)$(cols_tag)$(class_tag)$(mcast_tag)$(ser_tag)
overlay_elf := overlay_$(NUM)$(elf_tag).elf
overlay_prj := overlay_$(NUM)$(elf_tag).prj

# test.cpp: ONE input + ONE output buffer, each FANOUT*COLS*NELEM int32 (--cols
# is the controlled-core count across all COLS columns). After
# main:init stands up the resident overlay, it sentinel-prefills the output
# before every dispatch of main:config_i and classifies every core row's output
# slice.
run_args := $(NUM) --cols $(shell echo $$(($(FANOUT) * $(COLS))))$(if $(filter-out 1,$(COLS)), --ccols $(COLS)) --depth $(DEPTH) --n $(NELEM) --class $(CLASS) \
	    --tag "$(elf_tag)" --pad $(PAD) \
	    --warmup $(WARMUP) --iters $(ITERS) --timeout $(TIMEOUT)$(if $(SAMPLES), --samples $(SAMPLES))

CONFIG_DESIGNS := $(foreach A,$(shell seq 1 $(NUM)),$(BUILDDIR)/design_c$(A).mlir)

all: $(BUILDDIR)/$(overlay_elf) $(BUILDDIR)/test.exe

# The ELF's aiecc flags, rewritten only when they change (cmp guard), so a
# compile-only knob (SPAN_SRC_COL, SPAN_GROUPS) that is not in the ELF name
# still rebuilds it. One stamp per ELF name, so toggling between names in one
# BUILDDIR rebuilds neither.
elf_flags  := $(strip $(aiecc_flags) $(overlay_sel))
FLAGSTAMP  := $(BUILDDIR)/.aiecc_$(basename $(overlay_elf))
.PHONY: force-aiecc-flags
force-aiecc-flags:
$(FLAGSTAMP): force-aiecc-flags
	@mkdir -p $(BUILDDIR)
	@printf '%s\n' '$(elf_flags)' | cmp -s - $@ 2>/dev/null || \
	  printf '%s\n' '$(elf_flags)' > $@

$(BUILDDIR)/$(overlay_elf): $(CONFIG_DESIGNS) $(FLAGSTAMP)
	@echo "==>  aiecc    $@  (METHOD=$(METHOD) fanout=$(FANOUT) mcast=$(CTRL_MCAST))"
	$(Q)cd $(BUILDDIR) && aiecc $(aiecc_flags) $(overlay_sel) \
	  --full-elf-name=$(overlay_elf) --dump-intermediates --tmpdir=$(overlay_prj) \
	  --output-dir=. $(notdir $(CONFIG_DESIGNS))

# Offline BD invariant on the built overlay: every control BD starts on a packet
# boundary and carries ONE packet id (check_bd_ids.py). Free; run before device.
.PHONY: bdcheck
bdcheck: $(BUILDDIR)/$(overlay_elf)
	$(Q)python3 check_bd_ids.py $(BUILDDIR)/$(overlay_prj)

# ---------------------------------------------------------------------------
# Offline masterset check for the hand-authored control MULTICAST spine (kept as
# the independent offline proof). gen.py --emit-ctrl-spine emits the standalone
# one-packet_flow / N-TileControl-dest vehicle plus its RUN/CHECK lines; we lower
# it through the SAME control-freeze + pathfinder passes the reconfigure flow uses
# and prove the N destinations collapse onto ONE is_ctrl_pkt_overlay masterset at
# the shim (a genuine switchbox multicast, NOT N unicast routes).
SPINE_PASSES := --aie-pin-control-overlay="mode=adapt" --aie-create-pathfinder-flows
FILECHECK    := $(firstword $(wildcard $(dir $(shell command -v aie-opt))FileCheck) \
                            $(shell command -v FileCheck 2>/dev/null) \
                            $(wildcard $(srcdir)/../../../my_install/mlir/bin/FileCheck))

.PHONY: checkspine spinesweep
checkspine:
	@mkdir -p $(BUILDDIR)
	@echo "==>  spine    fanout=$(FANOUT) depth=$(DEPTH)  (multicast masterset check)"
	$(Q)python3 gen.py --fanout $(FANOUT) --depth $(DEPTH) --dev $(DEV) --emit-ctrl-spine \
	  > $(BUILDDIR)/spine_f$(FANOUT).mlir
	$(Q)aie-opt $(BUILDDIR)/spine_f$(FANOUT).mlir $(SPINE_PASSES) \
	  > $(BUILDDIR)/spine_f$(FANOUT).lowered.mlir
	$(Q)ndest=$$(grep -c 'packet_dest<.*TileControl' $(BUILDDIR)/spine_f$(FANOUT).mlir); \
	  nshim=$$(awk '/switchbox\(%shim_noc_tile_0_0\)/{f=1} f&&/packet_rules/{f=0} f&&/masterset\(North.*is_ctrl_pkt_overlay/{c++} END{print c+0}' $(BUILDDIR)/spine_f$(FANOUT).lowered.mlir); \
	  ntc=$$(grep -c 'masterset(TileControl : 0,.*is_ctrl_pkt_overlay' $(BUILDDIR)/spine_f$(FANOUT).lowered.mlir); \
	  echo "     dests=$$ndest  shim-North-mastersets=$$nshim  TileControl-mastersets=$$ntc"; \
	  if [ "$$nshim" = "1" ] && [ "$$ntc" = "$$ndest" ]; then \
	    echo "     GREP-PROOF: PASS (one coherent trunk, all $$ndest dests reached)"; \
	  else \
	    echo "     GREP-PROOF: FAIL (expected 1 shim master and $$ndest TileControl masters)"; exit 1; \
	  fi
	$(Q)if [ -x "$(FILECHECK)" ]; then \
	    aie-opt $(BUILDDIR)/spine_f$(FANOUT).mlir $(SPINE_PASSES) \
	      | "$(FILECHECK)" $(BUILDDIR)/spine_f$(FANOUT).mlir \
	      && echo "     FILECHECK:  PASS"; \
	  else echo "     FILECHECK:  skipped (FileCheck not found; grep-proof stands)"; fi

# Sweep the fan-out width offline. A build/route FAILURE at some N is a first-
# class finding (an oversized fan-out exceeds the npu2 column height).
SPINE_SWEEP ?= 1 2 4 8
spinesweep:
	@for f in $(SPINE_SWEEP); do \
	  echo "======== FANOUT=$$f ========"; \
	  $(MAKE) --no-print-directory FANOUT=$$f checkspine || true; \
	done
