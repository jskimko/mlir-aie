##===- common.mk ----------------------------------------------------------===##
#
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
##===----------------------------------------------------------------------===##
#
# Shared build knobs and rules for the reconfiguration class-isolation ladder. A rung's
# Makefile sets its name / run_args and its overlay artifact rules and `all` target, then
# includes this file for the knobs, host build, the shared design_c<i> pattern rule, and
# the run / sweep / clean targets. A rung appends its defining aiecc flag(s) to aiecc_flags
# after the include, branching on $(ARM) (the delivery arm; see below).

srcdir     := $(shell dirname $(realpath $(firstword $(MAKEFILE_LIST))))
common     := $(srcdir)/../common
XILINX_XRT ?= /opt/xilinx/xrt

# Output directory. Default `build` preserves the existing single-dir layout; override
# per invocation (BUILDDIR=build_<qual>) to build many configs in parallel out of one
# rung dir with no collisions (device runs still serialize).
BUILDDIR   ?= build

NUM      ?= 8
PAD      ?= 0
PADTILE  ?= core
NELEM    ?= 4
DEV      ?= npu2
WARMUP   ?= 1                              # fast default: 1 warmup + 6 timed iters, giving a 95%
ITERS    ?= 6                              # within-invocation CI; `make stats` adds reps
TIMEOUT  ?= 60000                          # per-dispatch timeout (ms). >= 60s so a wedge surfaces
                                           # as a captured on-device timeout (event table + METRICS)
                                           # rather than an XRT throw before the diagnostic prints.
SAMPLES  ?=                                # per-dispatch sample file (--samples); empty = off
SWEEP    ?= 1 2 4 8 16 32                  # NUM axis (reconfigure count)
PADSWEEP ?= 0 1000 2000 4000 8000 16000    # PAD axis (payload, i32/config; core-tile range)

# `make stats` runs the NUM sweep at statistics-backed settings: enough warmup to clear the
# CREATE_HWCTX transient, enough timed iters for a stable per-invocation median, and REPS
# independent invocations for a between-invocation bootstrap CI. SEED fixes the run order.
STATS_WARMUP ?= 5
STATS_ITERS  ?= 30
STATS_REPS   ?= 10
SEED         ?= 0

V ?= 0
Q := $(if $(filter 1,$(V)),,@)

# Reconfiguration delivery method (spec section 3). Default = ctrlpkt (in-band persistent
# overlay). A rung reads $(ARM) after the include and appends the matching aiecc flag(s):
#   METHOD=loadpdi -> arm 1: out-of-band, non-persistent -- each config a full reload; the oracle.
#   METHOD=write32 -> arm 2: out-of-band, persistent -- direct-write config vs a resident overlay.
#   METHOD=ctrlpkt -> arm 3: in-band, persistent -- baked control-packet overlay (+ switch self-clear).
#   METHOD=fused_bw -> arm 6: every config in ONE plain full ELF, --expand-load-pdis (llama's shipped packaging).
#   METHOD=fused_cp -> arm 7: every config in ONE plain full ELF, --load-pdi-to-ctrl-pkt (#3332 as upstream, L0).
#   METHOD=fused_lp -> arm 8: every config in ONE plain full ELF, native load_pdi per entry (rung 18 RESET_ONLY: the empty-image load).
# cold/warm -> whole-context baselines (N separate full ELFs; not a --reconfig-method).
# arm_tag lands in every artifact name so the three methods never collide in build/.
METHOD ?= ctrlpkt

ifeq ($(filter $(METHOD),loadpdi write32 ctrlpkt cold warm fused_bw fused_cp fused_lp),)
$(error METHOD must be loadpdi, write32, ctrlpkt, cold, warm, fused_bw, fused_cp or fused_lp)
endif

ifeq ($(METHOD),loadpdi)
ARM      := 1
arm_tag  := _loadpdi
arm_desc := arm1 loadpdi (OOB non-persistent)
else ifeq ($(METHOD),write32)
ARM      := 2
arm_tag  := _write32
arm_desc := arm2 write32 (OOB persistent)
else ifeq ($(METHOD),cold)
ARM      := 4
arm_tag  := _cold
arm_desc := arm4 cold (whole-context baseline)
else ifeq ($(METHOD),warm)
ARM      := 5
arm_tag  := _warm
arm_desc := arm5 warm (whole-context baseline)
else ifeq ($(METHOD),fused_bw)
ARM      := 6
arm_tag  := _fbw
arm_desc := arm6 fused blockwrites (one context, @empty reset + blockwrites per config)
else ifeq ($(METHOD),fused_cp)
ARM      := 7
arm_tag  := _fcp
arm_desc := arm7 fused #3332 (one context, overlay reload + serial ctrl packets per config)
else ifeq ($(METHOD),fused_lp)
ARM      := 8
arm_tag  := _flp
arm_desc := arm8 fused native load_pdi (one context, one PDI load per config)
else
ARM      := 3
arm_tag  := _ctrlpkt
arm_desc := arm3 ctrlpkt (IB persistent)
endif

host_flags := -std=c++17 -lrt -lm -lstdc++ \
              -I$(XILINX_XRT)/include -L$(XILINX_XRT)/lib -luuid -lxrt_coreutil

# aiecc flags common to every rung and arm. Peano is aiecc's default on main, so no
# --no-xchesscc / --no-xbridge here. A rung appends its defining flag(s) after the include.
# AIECC_JOBS=N adds aiecc -j N (bounds build RSS; run_campaign.sh sets it).
aiecc_flags := --no-progress$(if $(AIECC_JOBS), -j $(AIECC_JOBS))

# G1 (cleanup spec): MERGE_ENABLE=1 removes each proved configuration's enable
# epoch (aiecc --ctrlpkt-merge-enable). Rungs 18 and 20 do not track aiecc flags:
# build it in a fresh BUILDDIR.
ifeq ($(MERGE_ENABLE),1)
aiecc_flags += --ctrlpkt-merge-enable
endif

# M0 measurement probes (not supported options; cleanup spec revision 5, M0):
# PROBE_WAVES=W splits the enable epoch into W drained waves at an unchanged op
# count; PROBE_IDREP=K repeats every token push's controller-id maskwrite K extra
# times at an unchanged epoch count. Fresh BUILDDIR per setting on rungs 18, 20.
ifneq ($(filter-out 0 1,$(PROBE_WAVES)),)
aiecc_flags += --ctrlpkt-probe-enable-waves=$(PROBE_WAVES)
endif
ifneq ($(filter-out 0,$(PROBE_IDREP)),)
aiecc_flags += --ctrlpkt-probe-ctrl-id-repeats=$(PROBE_IDREP)
endif

# K1 (cleanup spec): SORT=on sorts the control packets by tile under serial
# delivery too (aiecc --ctrlpkt-sort-tiles=on), so a serial arm is compared at
# matched sort. auto (default) adds no flag. Rung 18 tags its serial off arm
# _sort; rungs 17, 19 and 20 track it in their flag stamps.
SORT ?= auto
ifeq ($(filter auto on,$(SORT)),)
$(error SORT must be auto or on (got '$(SORT)'))
endif
ifeq ($(SORT),on)
aiecc_flags += --ctrlpkt-sort-tiles=on
endif

# T4 measurement probe (paper T4; not a supported option): PROBE_SPLIT=k cuts
# each column's chain in every phase into k awaited sub-chains (capped at its
# BDs in the phase) over an unchanged payload. 0 or 1 adds no flag. Fresh
# BUILDDIR per setting on rungs 18 and 20.
ifneq ($(filter-out 0 1,$(PROBE_SPLIT)),)
aiecc_flags += --ctrlpkt-probe-split-await=$(PROBE_SPLIT)
endif
# Model-handoff M0 probe (not a supported option): PROBE_PHASES=k replaces each
# _cfg part's control packets by k rounds of one one-word packet per column
# (aiecc --ctrlpkt-probe-phase-primitive; needs DATA=1 for the _cfg parts).
# With PROBE_SPLIT=k each round is one awaited phase. Unset adds no flag; 0 is a
# real setting (no control packets in the part). Fresh BUILDDIR per setting.
ifneq ($(strip $(PROBE_PHASES)),)
aiecc_flags += --ctrlpkt-probe-phase-primitive=$(PROBE_PHASES)
endif
# Probe: PROBE_PHASE_COLS=N gives PROBE_PHASES rounds to columns below N only
# (aiecc --ctrlpkt-probe-phase-columns); the other columns get no packets and no
# awaits. Unset or 0 adds no flag. Fresh BUILDDIR per setting.
ifneq ($(filter-out 0,$(strip $(PROBE_PHASE_COLS))),)
aiecc_flags += --ctrlpkt-probe-phase-columns=$(PROBE_PHASE_COLS)
endif
# T-R2 probe: PROBE_WORDS=W data words per column per PROBE_PHASES round (one
# BD of ceil(W/4) packets; aiecc --ctrlpkt-probe-phase-words). Unset or 1 adds no flag.
ifneq ($(filter-out 1,$(strip $(PROBE_WORDS))),)
aiecc_flags += --ctrlpkt-probe-phase-words=$(PROBE_WORDS)
endif
# Model-handoff M5/M5c probe (not a supported option): PROBE_CP=<kind>:<count>[:<words>]
# adds <count> CP commands of one kind to each _cfg part after DMA lowering
# (aiecc --cp-probe-commands; kinds write | mask | maskshim | bw | bd | bdpatch,
# see aie-cp-probe-commands; needs DATA=1 and a non-ctrlpkt method). Unset adds
# no flag. Fresh BUILDDIR per setting.
ifneq ($(strip $(PROBE_CP)),)
aiecc_flags += --cp-probe-commands=$(PROBE_CP)
endif
# T12 probe (not a supported option): PROBE_COLSEQ=1 delivers every phase's
# column chains one column at a time (column-sequential chained delivery, the
# paper's C3 split). Fresh BUILDDIR.
ifeq ($(PROBE_COLSEQ),1)
aiecc_flags += --ctrlpkt-probe-column-seq
endif
# E3 falsifier probe (not a supported option): PROBE_NODMARESET=1 omits
# self-clear's DMA channel reset (ctrlpkt and write32). Fresh BUILDDIR.
ifeq ($(PROBE_NODMARESET),1)
aiecc_flags += --ctrlpkt-probe-no-dma-reset
endif
# E3 falsifier probes (not supported options), one obligation each; fresh
# BUILDDIR (or make clean) per setting. PROBE_NOCIRCUIT=1 omits the circuit
# teardown; PROBE_NOPORT=1 omits the packet-switch port and rule-slot teardown
# (circuit teardown kept); PROBE_UNFOLDMASK=1 skips the masked-write fold
# everywhere (ctrlpkt);
# PROBE_MERGETILES=1 lets a control BD carry several tiles; PROBE_MERGEIDS=1
# drops the routing id from the control BD key.
ifeq ($(PROBE_NOCIRCUIT),1)
aiecc_flags += --ctrlpkt-probe-no-circuit-teardown
endif
ifeq ($(PROBE_NOPORT),1)
aiecc_flags += --ctrlpkt-probe-no-port-teardown
endif
# PROBE_NOAUTOPKT=1 skips auto-packetize and the shim-MM2S wall, so control
# ingress co-tenants a circuit data leg's channel (ctrlpkt; rung 17).
ifeq ($(PROBE_NOAUTOPKT),1)
aiecc_flags += --ctrlpkt-probe-no-autopacketize
endif
# D2 / D3 ablation probes (not supported options; auto-packetize, ctrlpkt).
# PROBE_AUTOPKT_MOST=1 packetizes the shim-ingress leg with the MOST consumers
# (ties: the larger one) instead of the fewest; PROBE_NORELAY=1 keeps a packetized
# single-hop shim -> core leg bare (no memtile relay). Fresh BUILDDIR per setting
# on rungs 18 and 20.
ifeq ($(PROBE_AUTOPKT_MOST),1)
aiecc_flags += --ctrlpkt-probe-autopacketize-most
endif
ifeq ($(PROBE_NORELAY),1)
aiecc_flags += --ctrlpkt-probe-no-relay
endif
ifeq ($(PROBE_UNFOLDMASK),1)
aiecc_flags += --ctrlpkt-probe-unfolded-maskwrite
endif
ifeq ($(PROBE_MERGETILES),1)
aiecc_flags += --ctrlpkt-probe-merge-tiles
endif
ifeq ($(PROBE_MERGEIDS),1)
aiecc_flags += --ctrlpkt-probe-merge-routing-ids
endif
# V1 probe (not a supported option): PROBE_MSYNC=1 merges each phase's
# per-column awaits into one multi-column sync per run of consecutive columns;
# PROBE_MSYNC=2 is the semantics discriminator (merged, then redundant
# single-column syncs). 0 adds no flag. Fresh BUILDDIR per setting.
ifneq ($(filter-out 0,$(PROBE_MSYNC)),)
aiecc_flags += --ctrlpkt-probe-merge-sync=$(PROBE_MSYNC)
endif
# Drain merge (span's residual chains ride the first base batch, no drain) is the
# default under ctrlpkt. NO_DRAIN_MERGE=1 keeps every drain (aiecc
# --ctrlpkt-no-drain-merge), the ablation. PROBE_S2=1 is a no-op kept so old build
# recipes still parse; it adds no flag. Fresh BUILDDIR per setting.
ifeq ($(NO_DRAIN_MERGE),1)
aiecc_flags += --ctrlpkt-no-drain-merge
endif

# Control-overlay coverage of the overlay flows (ctrlpkt and the fused_cp / fused_lp
# load-pdi-to-ctrl-pkt arms): unset = tight, aiecc's default (the columns the designs
# occupy plus every column the routed designs configure); OVERLAY_COV=whole covers
# every column, as builds before tight coverage did (aiecc
# --ctrlpkt-overlay-coverage=whole). Fresh BUILDDIR per setting.
ifneq ($(OVERLAY_COV),)
aiecc_flags += --ctrlpkt-overlay-coverage=$(OVERLAY_COV)
endif

# Echo suffixes; a rung overrides these before the include if its knobs differ.
run_desc      ?= $(NUM) configs  ($(arm_desc))
sweep_desc    ?= NUM $(SWEEP)  ($(arm_desc))
SWEEP_FLAGS   ?=
make_args     := PAD=$(PAD) PADTILE=$(PADTILE) NELEM=$(NELEM) WARMUP=$(WARMUP) ITERS=$(ITERS) TIMEOUT=$(TIMEOUT) METHOD=$(METHOD)
stats_args    := PAD=$(PAD) PADTILE=$(PADTILE) NELEM=$(NELEM) WARMUP=$(STATS_WARMUP) ITERS=$(STATS_ITERS) TIMEOUT=$(TIMEOUT) METHOD=$(METHOD)

# Artifact-name suffix so every knob that changes the DESIGN lands in the elf name and a
# change of it rebuilds cleanly. The delivery method (arm_tag) plus the payload tag
# (_pad_<tile>_<size>, empty at PAD=0) plus _n<NELEM> when NELEM differs from its 4 default.
tag := $(arm_tag)$(if $(filter-out 0,$(PAD)),_pad_$(PADTILE)_$(PAD))$(if $(filter-out 4,$(NELEM)),_n$(NELEM))

.DEFAULT_GOAL := all
.DELETE_ON_ERROR:
.SECONDARY:

.PHONY: all run stats sweep clean sizes padsweep padstats sizesweep fullsweep

# Shared per-config emitter rule: a rung's gen.py emits config <i> as one single-config
# module with collision-free symbols (aiecc folds N of them into the overlay). The class
# index $* drives only the symbol suffix; the class payload is a gen.py concern. A rung
# passes extra generator flags via GEN_FLAGS.
GEN_FLAGS ?=
# A rung whose GEN_FLAGS-affecting knobs can change without `make clean` between
# points (e.g. a COLS/ROWS/PAD sweep that builds in-place) sets DESIGN_STAMP to a
# stamp file (rewritten only when the flag *values* change) before its `include` of
# this file, so this pattern rule reruns gen.py exactly when the flags actually
# change. Empty by default: this line is then a no-op prerequisite for every rung
# that doesn't opt in, so existing rungs are unaffected. (A separate rule of the
# form `build/design_c%.mlir: $(DESIGN_STAMP)` added AFTER this include would NOT
# work -- GNU Make does not merge extra prerequisites into an existing PATTERN rule
# the way it does for an explicit target, so the dependency must be baked directly
# into this rule's own prerequisite list.)
$(BUILDDIR)/design_c%.mlir: gen.py $(MAKEFILE_LIST) $(DESIGN_STAMP)
	@echo "==>  gen.py   $@"
	$(Q)mkdir -p $(BUILDDIR) && python3 gen.py --i $* --n $(NELEM) --dev $(DEV) $(GEN_FLAGS) > $@

$(BUILDDIR)/test.exe: test.cpp $(wildcard $(common)/*.h) $(MAKEFILE_LIST)
	@echo "==>  clang    $@"
	$(Q)mkdir -p $(BUILDDIR) && clang -o $@ $< $(host_flags)

run: all
	@echo "==>  run      test.exe  [$(name)]  $(run_desc)"
	$(Q)cd $(BUILDDIR) && ./test.exe $(run_args)

sweep:
	@echo "==>  sweep    $(sweep_desc)"
	$(Q)python3 $(common)/sweep.py --var NUM --nums "$(SWEEP)" $(SWEEP_FLAGS) --make-args "$(make_args)"

# The statistics-backed sweep: STATS_REPS independent invocations per point (randomized),
# a nonparametric bootstrap CI per point + on the fit slope, and the floor-free per-reconf
# read off the plateau. See common/sweep.py for the method.
stats:
	@echo "==>  stats    nonparametric sweep  (W=$(STATS_WARMUP) I=$(STATS_ITERS) reps=$(STATS_REPS))"
	$(Q)python3 $(common)/sweep.py --var NUM --nums "$(SWEEP)" --reps $(STATS_REPS) --seed $(SEED) $(SWEEP_FLAGS) --make-args "$(stats_args)"

padsweep:
	@echo "==>  padsweep $(PADSWEEP)"
	$(Q)python3 $(common)/sweep.py --var PAD --nums "$(PADSWEEP)" --fit-slope --make-args "$(make_args)"

padstats:
	@echo "==>  padstats nonparametric pad sweep  (W=$(STATS_WARMUP) I=$(STATS_ITERS) reps=$(STATS_REPS))"
	$(Q)python3 $(common)/sweep.py --var PAD --nums "$(PADSWEEP)" --reps $(STATS_REPS) --seed $(SEED) --fit-slope --make-args "$(stats_args)"

clean:
	@echo "==>  clean    $(BUILDDIR)/"
	$(Q)rm -rf $(BUILDDIR)

# Offline size metrics for the just-built overlay (no device). A rung sets
# SIZE_OVERLAY to its overlay-ELF name (default the union overlay).
SIZE_OVERLAY ?= overlay_$(NUM)$(elf_tag).elf
sizes:
	@echo "==>  sizes    $(SIZE_OVERLAY)  ($(arm_desc) $(ROWS)x$(COLS) pad=$(PAD))"
	$(Q)python3 $(common)/sizes.py --dir $(BUILDDIR) --overlay $(SIZE_OVERLAY) \
	  --method $(METHOD) --num $(NUM) --pad $(PAD) --rows $(ROWS) --cols $(COLS)

# Offline size/payload sweep over an arbitrary axis (VAR in {COLS,ROWS,PAD,NUM}),
# no device. Builds each point (Step-1 stamp rebuilds designs on flag change) and
# collects its SIZES line. NUM axis needs no design rebuild; COLS/ROWS/PAD do.
VAR    ?= PAD
VALUES ?= $(PADSWEEP)
sizesweep:
	@echo "==>  sizesweep $(VAR) = $(VALUES)  ($(arm_desc) $(ROWS)x$(COLS))"
	@for v in $(VALUES); do \
	  $(MAKE) --no-print-directory $(VAR)=$$v all >/dev/null 2>&1 && \
	  $(MAKE) --no-print-directory $(VAR)=$$v sizes 2>/dev/null | grep SIZES ; \
	done

# Combined DEVICE latency + offline size sweep over an arbitrary axis (VAR/VALUES as
# sizesweep). Per point: `make run` builds ONCE and measures device latency (METRICS
# lat_med_us + within-run CI), then `make sizes` reads the SAME build for size metrics
# (no rebuild) -- so latency and payload_bytes land side by side per point (the us/KB
# bandwidth comparison). One build/point since latency needs the binary anyway.
# reps=1 (within-run CI is tight for the union arms); for the bimodal whole-context
# arms (warm/cold) use `make stats` for between-invocation reps. Emits a METRICS line
# then a SIZES line per point, each prefixed with the axis value.
fullsweep:
	@echo "==>  fullsweep $(VAR) = $(VALUES)  ($(arm_desc) $(ROWS)x$(COLS))  [device latency + size]"
	@mkdir -p $(BUILDDIR); for v in $(VALUES); do \
	  $(MAKE) --no-print-directory $(VAR)=$$v run > $(BUILDDIR)/fullsweep_run_$(VAR)_$$v.log 2>&1; \
	  grep METRICS $(BUILDDIR)/fullsweep_run_$(VAR)_$$v.log | sed "s/^/$(VAR)=$$v /" ; \
	  $(MAKE) --no-print-directory $(VAR)=$$v sizes 2>/dev/null | grep SIZES | sed "s/^/$(VAR)=$$v /" ; \
	done
