##===- Makefile -----------------------------------------------------------===##
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
##===----------------------------------------------------------------------===##

name := multicore

# Output dir (see common.mk). Set here too because DESIGN_STAMP below uses it BEFORE
# the common.mk include. Override BUILDDIR=build_<qual> to build geometry points in
# parallel out of this one rung dir with no collisions.
BUILDDIR ?= build

# Full-array multi-core reconfiguration benchmark: COLS independent column
# pipelines x ROWS cores each (gen.py), folded into ONE overlay ELF via aiecc
# --get-full-elf --reconfig-method=$(METHOD). NUM distinct configs (config i:
# out = in + 11*i), cycled per dispatch so EVERY method reconfigures on every
# dispatch (loadpdi's same-PDI dedup is defeated by alternating PDI addresses).
#
# Arms:
#   METHOD   loadpdi | write32 | ctrlpkt (default) | fused_bw | fused_cp  -- delivery method.
#            fused_bw / fused_cp: every config in ONE plain full ELF / one hw_context
#            (--expand-load-pdis / --load-pdi-to-ctrl-pkt); NUM must be even.
#   ROWS x COLS  geometry: ROWS=4 COLS=1 = one full column; ROWS=1 COLS=8 = one
#            full row; ROWS=2 COLS=2 = grid; ROWS=4 COLS=8 = full array (32 cores).
#   PARALLEL 0 | 1  -- ctrlpkt only: --ctrlpkt-parallel-shims (overlap the
#            per-column shim deliveries + tile-sort into 1 BD/tile). No-op for
#            loadpdi/write32.
#   CTRL_MCAST off (default) | column | span  -- ctrlpkt only: --ctrlpkt-multicast,
#            collapsing a column's (or, span, a group of columns') control-delivery
#            leg to one multi-dest packet_flow (rung 19). No-op for loadpdi/write32.
#            Any other value is a make error (the ELF name tags only these three).
#   EXPAND   0 | 1  -- cold/warm (wholectx) only: --expand-load-pdis on the
#            standalone design's self-load_pdi, expanding it into an @empty
#            reset + direct write32/blockwrite config ops (the reconf-0 03
#            "blockwrites" delivery) instead of a PDI reload. No-op for
#            loadpdi/write32/ctrlpkt (union arms).
#   DATA     0 | 1  -- ctrlpkt / write32 / fused_bw / fused_cp: --data-only-entries (config_<i>_cfg/_data[/_clr]
#            + main:nop; _data tag); DATA_ENTRY=1 times _data, EMPTY_ENTRY=1 times main:nop.
#   RESET_ONLY 0 | 1  -- fused_bw / fused_lp (E1 F1a-r; fused_lp: T-C's empty-image native load): every config's configuration is
#            emptied (reset_only_union.py: the config devices carry nothing and the
#            sequences run nothing), so each entry is only CTE's own empty-image
#            loads -- the leading load (skipped by the firmware, it repeats the
#            image the previous entry's trailing load left) and the trailing
#            opposite-parity load (the real reset). Writes nothing, computes
#            nothing: the host skips the output check (--no-output-check), the
#            arm is TIMING-ONLY. Tag _rst. Unset: every build is unchanged.
#   RL_REPEAT (unset) | R  -- fused_bw only (v6 RL probe): every entry's configure block is
#            followed by R copies (reset_only_union.py --repeat R), so an entry holds R + 1
#            per-config empty-image loads. With RESET_ONLY=1 the copies are empty (RL-a);
#            with RL_KEEP_RUN=1 (RESET_ONLY=0) each copy re-configures and re-runs the
#            entry's data path, a load between every two data ops (RL-b).
#            RL_FIXED_PARITY=1 adds aiecc --expand-probe-fixed-reset-parity: every reset
#            names @empty_0, so consecutive resets repeat one PDI address (RL-c).
#   NO_EMPTY_LOAD 0 | 1  -- fused_bw only (E1 F1a-r cross-check, "CTE-NR"): aiecc
#            --expand-probe-no-empty-load, so the expansion emits NO empty-image
#            load (neither the per-config leading one nor the trailing append) and
#            keeps CTE's configuration writes; CTE minus this arm = the reset CTE
#            pays. The partition is never reset, so the result need not be
#            correct: TIMING-ONLY (--no-output-check). Tag _nel. Excludes RESET_ONLY.
#            Unset: every build is unchanged.
#   PAD_COLS (unset) | N  -- with PAD: only the first N columns' cores carry the pad (gen.py --pad-cols;
#            model handoff P3, one busy column). Unset: every column, unchanged.
#   PAD_SPLIT (unset) | K  -- with PAD: each core's pad in K equal buffers, one CDO block-write
#            record each (gen.py --pad-split; v6 L2: records at fixed words). Unset: one buffer.
#   PRIM     (unset) | rtt  -- rtt: the round-trip primitive (E1 X5), gen.py --prim rtt,
#            a one-element shim -> memtile -> shim loopback per column with no core; needs
#            PAD=0; NELEM=1, the host checks out == in (--expect-identity 1); tag _rtt.
#   RTT_N    (unset) | N  -- PRIM=rtt: N transfers per column per dispatch, only the last
#            awaited (gen.py --rtt-n; v6 BD-exec probe). Unset: one, unchanged.
#   SPAN_GROUPS (unset) | e.g. 0-1/2-3/4-5/6-7  -- CTRL_MCAST=span only: aiecc
#            --ctrlpkt-span-groups (as rung 17), uniform groups of w adjacent columns
#            (w=2: 0-1/2-3/4-5/6-7, w=4: 0-3/4-7, w=8: 0-7); tag _sg<groups, / as _>.
#
# Changing ROWS/COLS changes the DESIGN, and the shared per-config
# build/design_c*.mlir names are geometry-agnostic, so `make clean` between
# geometry changes. METHOD and PARALLEL only change build flags / the ELF
# name (tagged), no clean needed.
NUM       ?= 8
ROWS      ?= 4
COLS      ?= 8
PARALLEL  ?= 0
CTRL_MCAST ?= off
ifneq ($(words $(filter off column span,$(CTRL_MCAST))) $(words $(CTRL_MCAST)),1 1)
$(error CTRL_MCAST must be off, column or span (got '$(CTRL_MCAST)'))
endif
EXPAND    ?= 0
# SUBSET   0 (off) | K  -- configs i >= K build on the first max(1, COLS/2) columns
#   only (a subset of the previous config's tiles); host --subset-from K.
SUBSET    ?= 0
# PARTITION  0 (default, the 8-column npu2 partition) | N  -- hold the device partition at N columns (npu2_Ncol); N >= COLS
PARTITION ?= 0
# CAP = the warm residency-pool size: how many hw_contexts the host keeps
# concurrently resident (warm arm only). Hardware holds <=32; the harness
# clamps at 32 (HW_CTX_CAP) regardless, so this default just keeps them in sync.
CAP       ?= 32
# TWO_INPUTS=1 builds gen.py's two-shim-ingress-legs-per-column design (a + b),
# forcing the ctrlpkt fold to auto-packetize one leg -- the wedge under test.
# Adds a 3rd per-column buffer set (3*COLS buffers) that test.exe must bind.
TWO_INPUTS ?= 0

# NUM sweep points for `make sweep` / `make stats`. Start at 2, not 1: NUM=1 is a
# single config repeated, which for loadpdi is the same-PDI dedup no-op (a
# non-linear outlier that corrupts the A*NUM+floor fit). Capped at 8 for 4x8
# (each config is a full 32-core PDI; NUM>=16 balloons the folded ELF).
SWEEP ?= 2 4 8

# Per-column buffer = ROWS cores x CHUNK(4) elements (matches gen.py coltot).
# PRIM=rtt moves one element.
PRIM ?=
ifneq ($(filter-out rtt,$(PRIM)),)
$(error PRIM must be unset or rtt (got '$(PRIM)'))
endif
NELEM    := $(if $(filter rtt,$(PRIM)),1,$(shell echo $$(( $(ROWS) * 4 ))))

# Feed the geometry into the shared build/design_c%.mlir pattern rule (which
# runs `gen.py --i $* --n $(NELEM) --dev $(DEV) $(GEN_FLAGS)`). Set before the
# include so common.mk's `GEN_FLAGS ?=` does not clobber it. Recursive (`=`, not
# `:=`): PADTILE is only defined by common.mk's `PADTILE ?= core` below this
# line, so an immediate (`:=`) expansion here would see it as empty and pass a
# bare `--pad-tile` with no argument to gen.py.
GEN_FLAGS = --cols $(COLS) --rows $(ROWS)$(if $(filter 1,$(TWO_INPUTS)), --two-inputs 1)$(if $(filter-out 0,$(PAD)), --pad $(PAD) --pad-tile $(PADTILE))$(if $(PAD_COLS), --pad-cols $(PAD_COLS))$(if $(PAD_SPLIT), --pad-split $(PAD_SPLIT))$(if $(filter-out 0,$(SUBSET)), --subset-from $(SUBSET))$(if $(filter rtt,$(PRIM)), --prim rtt)$(if $(RTT_N), --rtt-n $(RTT_N))$(if $(filter-out 0,$(PARTITION)), --partition $(PARTITION))

# Force per-config designs to rebuild when the design-determining flags (GEN_FLAGS
# above / NELEM below) change. common.mk's build/design_c%.mlir pattern rule keys
# only on gen.py/Makefile mtime, not on flag *values*, so a COLS/ROWS/PAD sweep that
# builds in-place (no `make clean` between points) would reuse stale MLIR (Task-6
# finding). DESIGN_STAMP wires this rung's stamp file into that shared pattern rule
# (see common.mk); it must be set (simple `:=`) before the include below.
DESIGN_STAMP := $(BUILDDIR)/.genflags

include ../common/common.mk

# D1 / D2 / D3 offline ablations (ctrlpkt; a knob per compile, fresh BUILDDIR per
# setting -- this rung does not track aiecc flags). PIN -- control-overlay
# pinning mode (adapt | blind | off), as rung 17. AUTOPKT=0 -- auto-packetize off
# (--ctrlpkt-auto-packetize=false), which exposes the shim-MM2S wall on a design
# whose columns carry two circuit inputs. Both default to the compiler's default
# and add no flag.
PIN     ?= adapt
AUTOPKT ?= 1
ifneq ($(PIN),adapt)
aiecc_flags += --ctrlpkt-pinned-overlay=$(PIN)
endif
ifeq ($(AUTOPKT),0)
aiecc_flags += --ctrlpkt-auto-packetize=false
endif

ifeq ($(PRIM),rtt)
ifneq ($(filter-out 0,$(PAD))|$(TWO_INPUTS)|$(SUBSET),|0|0)
$(error PRIM=rtt needs PAD=0 TWO_INPUTS=0 SUBSET=0 (core-less loopbacks))
endif
endif

# The stamp file itself: rewritten only when its content (GEN_FLAGS + NELEM) differs
# from what's on disk (cmp guard), so build/design_c%.mlir (via DESIGN_STAMP above)
# and build/design_c%_sa.mlir (prerequisite added directly below) rebuild exactly
# when the flags actually change, and NOT on every invocation.
.PHONY: force-genflags
force-genflags:
$(BUILDDIR)/.genflags: force-genflags
	@mkdir -p $(BUILDDIR)
	@printf '%s\n' '$(GEN_FLAGS) n=$(NELEM)' | cmp -s - $@ 2>/dev/null || \
	  printf '%s\n' '$(GEN_FLAGS) n=$(NELEM)' > $@

# `make sweep` / `make stats` (common.mk) need these. sweep_desc uses recursive
# = (not :=) to mirror rung 02's convention and lazily expand $(SWEEP)/$(ROWS)/
# $(COLS)/$(METHOD) at use time.
SWEEP_FLAGS :=
sweep_desc   = N (= NUM) $(SWEEP)  multi-core configs (add-K(i)), $(ROWS)x$(COLS) $(METHOD)

# common.mk's make_args/stats_args carry METHOD + timing but NOT geometry/arm, so
# the sweep's sub-makes would rebuild at Makefile defaults. Ride them along.
geom_args  := ROWS=$(ROWS) COLS=$(COLS) PARALLEL=$(PARALLEL) CTRL_MCAST=$(CTRL_MCAST) TWO_INPUTS=$(TWO_INPUTS) CAP=$(CAP) EXPAND=$(EXPAND) SUBSET=$(SUBSET)$(if $(PRIM), PRIM=$(PRIM))$(if $(SPAN_GROUPS), SPAN_GROUPS=$(SPAN_GROUPS))
make_args  += $(geom_args)
stats_args += $(geom_args)

# --ctrlpkt-parallel-shims is aiecc's default and meaningful only under ctrlpkt,
# so PARALLEL=0 with METHOD=ctrlpkt passes --ctrlpkt-parallel-shims=false.
par_flag := $(if $(filter 0,$(PARALLEL)),$(if $(filter ctrlpkt,$(METHOD)),--ctrlpkt-parallel-shims=false))
# --ctrlpkt-multicast is ctrlpkt-only and, at CTRL_MCAST=off (default), left out
# entirely (not passed as `=off`) so an off build is byte-identical to a build
# from before this knob existed.
mcast_on   := $(if $(filter ctrlpkt,$(METHOD)),$(filter-out off,$(CTRL_MCAST)))
mcast_flag := $(if $(mcast_on),--ctrlpkt-multicast=$(CTRL_MCAST))
# SPAN_GROUPS: span only (any other arm is a make error, not a silent no-op);
# unset adds no flag, so every existing arm's flag text is unchanged.
SPAN_GROUPS ?=
ifneq ($(SPAN_GROUPS),)
ifneq ($(filter ctrlpkt,$(METHOD))$(filter span,$(CTRL_MCAST)),ctrlpktspan)
$(error SPAN_GROUPS needs METHOD=ctrlpkt CTRL_MCAST=span)
endif
endif
span_flag  := $(if $(SPAN_GROUPS),--ctrlpkt-span-groups=$(SPAN_GROUPS))
span_tag   := $(if $(SPAN_GROUPS),_sg$(subst /,_,$(SPAN_GROUPS)))
# DATA -- compile knob (ctrlpkt / write32 / fused_bw / fused_cp): 1 adds aiecc
# --data-only-entries, so the ELF also carries main:config_<i>_cfg / _data /
# _clr (_clr only when the entry has a teardown), each config entry split into
# its configuration, its data path and its teardown, plus main:nop (no args, no
# ops: the empty dispatch). loadpdi / cold / warm are refused: their floors
# are T12's N1 arms. Tagged _data (rung 18 has no aiecc flag stamp).
# DATA_ENTRY -- run knob (default $(DATA), but 0 when EMPTY_ENTRY=1): 1 passes
# --data-entry 1, so the host times main:config_<i>_data between untimed _cfg
# and _clr dispatches; 0 times main:config_<i> (on the same ELF). EMPTY_ENTRY
# -- run knob (default 0): 1 passes --empty-entry 1, so the host times
# main:nop. The host refuses both at once, so `DATA=1 EMPTY_ENTRY=1` times
# only main:nop. Empty counts as 0.
# CFG_ENTRY -- run knob (default 0): 1 passes --cfg-entry 1, so the host times
# main:config_<i>_cfg alone (no _data, no _clr, no output check): the model
# handoff's M0 phase primitive (PROBE_PHASES). Like EMPTY_ENTRY it turns
# DATA_ENTRY off.
DATA        ?= 0
EMPTY_ENTRY ?= 0
CFG_ENTRY   ?= 0
DATA_ENTRY  ?= $(if $(filter 1,$(EMPTY_ENTRY) $(CFG_ENTRY)),0,$(DATA))
data_on    := $(filter-out 0,$(strip $(DATA)))
ifneq ($(data_on),)
ifeq ($(filter ctrlpkt write32 fused_bw fused_cp,$(METHOD)),)
$(error DATA=1 needs METHOD=ctrlpkt, write32, fused_bw or fused_cp: loadpdi/cold/warm floors are T12's N1 arms)
endif
endif
# RESET_ONLY -- see the header. A fused_bw build whose union module is passed
# through reset_only_union.py before the plain aiecc; adds no aiecc flag.
RESET_ONLY ?= 0
reset_on   := $(filter 1,$(strip $(RESET_ONLY)))
ifneq ($(strip $(RESET_ONLY)),0)
ifneq ($(strip $(RESET_ONLY)),1)
$(error RESET_ONLY must be 0 or 1 (got '$(RESET_ONLY)'))
endif
ifeq ($(filter fused_bw fused_lp,$(METHOD)),)
$(error RESET_ONLY=1 needs METHOD=fused_bw or fused_lp)
endif
endif
# RL_REPEAT / RL_KEEP_RUN / RL_FIXED_PARITY -- see the header.
RL_REPEAT ?=
RL_KEEP_RUN ?= 0
RL_FIXED_PARITY ?= 0
rl_keep    := $(filter 1,$(strip $(RL_KEEP_RUN)))
ifneq ($(strip $(RL_REPEAT)),)
ifneq ($(METHOD),fused_bw)
$(error RL_REPEAT needs METHOD=fused_bw)
endif
ifeq ($(reset_on)$(rl_keep),)
$(error RL_REPEAT needs RESET_ONLY=1 (RL-a/RL-c) or RL_KEEP_RUN=1 (RL-b))
endif
ifneq ($(reset_on),)
ifneq ($(rl_keep),)
$(error RL_KEEP_RUN=1 and RESET_ONLY=1 are exclusive)
endif
endif
endif
rl_flag    := $(if $(filter 1,$(strip $(RL_FIXED_PARITY))),--expand-probe-fixed-reset-parity)
# NO_EMPTY_LOAD -- see the header; one aiecc probe flag, nothing else changes.
NO_EMPTY_LOAD ?= 0
nel_on     := $(filter 1,$(strip $(NO_EMPTY_LOAD)))
ifneq ($(strip $(NO_EMPTY_LOAD)),0)
ifneq ($(strip $(NO_EMPTY_LOAD)),1)
$(error NO_EMPTY_LOAD must be 0 or 1 (got '$(NO_EMPTY_LOAD)'))
endif
ifneq ($(METHOD),fused_bw)
$(error NO_EMPTY_LOAD=1 needs METHOD=fused_bw)
endif
ifneq ($(reset_on),)
$(error NO_EMPTY_LOAD=1 and RESET_ONLY=1 are exclusive)
endif
endif
# NO_OUTPUT_CHECK -- run knob, default 1 under RESET_ONLY / NO_EMPTY_LOAD (the
# timing-only arms), else 0 (no flag). NO_EMPTY_LOAD=1 NO_OUTPUT_CHECK=0 runs the
# NR arm WITH the output check, to report whether it computes correctly.
NO_OUTPUT_CHECK ?= $(if $(reset_on)$(nel_on),1,0)
nel_flag   := $(if $(nel_on),--expand-probe-no-empty-load)
reset_tag  := $(if $(reset_on),_rst)$(if $(nel_on),_nel)
union_mlir := fused_union$(if $(reset_on),_rst)$(if $(strip $(RL_REPEAT)),_rl$(strip $(RL_REPEAT))$(if $(rl_keep),k)).mlir
data_flag  := $(if $(data_on),--data-only-entries)
data_tag   := $(if $(data_on),_data)
# strip so an off/unset build's flag text is byte-identical to before this knob
# existed (a bare $(par_flag) $(mcast_flag) would add a stray space when both
# are empty).
overlay_sel := --get-full-elf --reconfig-method=$(METHOD) $(strip $(par_flag) $(mcast_flag) $(span_flag) $(data_flag))

# cold/warm dispatch is whole-context (N separate full ELFs); everything else is
# the union overlay (main:config_i on a persistent context).
MODEL := $(if $(filter cold warm,$(METHOD)),wholectx,union)

# EXPAND=1 (wholectx cold/warm only): expand the standalone design's self-load_pdi
# into an @empty reset + direct write32/blockwrite config ops (reconf-0 03
# "blockwrites" delivery) via PLAIN --get-full-elf --expand-load-pdis (no fold),
# instead of a PDI reload. The warm arm's resident timing isolates this delivery
# cost (incremental: no context create/destroy). Union arms ignore EXPAND.
ifeq ($(MODEL),wholectx)
sa_sel := $(if $(filter 1,$(EXPAND)),--expand-load-pdis)
bw_tag := $(if $(filter 1,$(EXPAND)),_bw)
endif

# ELF/artifact name carries method (arm_tag) + the serial schedule, so serial vs
# shim-parallel ctrlpkt build side by side: ctrlpkt PARALLEL=0 (serial) tags
# _ser, as rung 17 does; shim-parallel carries no schedule tag. (Until
# 2026-09-26 the serial arm was tagged _par, a copy of rung 15's PARALLEL=1 tag
# with the condition inverted.) Geometry is NOT in the name (see clean note
# above). Built from arm_tag (NOT tag): rung 15 never independently sweeps
# NELEM/PAD, so tag's _n<NELEM>/_pad suffixes would just be clutter there.
ser_tag  := $(if $(filter 0,$(PARALLEL)),$(if $(filter ctrlpkt,$(METHOD)),_ser))
# CTRL_MCAST=column tags _mcast (rung 19's convention); span tags _mcast_span
# so the two multicast modes, and the off baseline, never share an ELF name.
mcast_tag := $(if $(mcast_on),_mcast$(if $(filter span,$(CTRL_MCAST)),_span))
# Rung 18 sweeps PAD, so include the payload tag (_pad_<tile>_<size>) in the
# artifact name -- different PAD builds must not collide. (Rung 15 used arm_tag.)
# SORT=on (common.mk) changes only the ctrlpkt serial off arm (every other
# ctrlpkt arm already sorts), so only that arm is tagged _sort.
sort_tag := $(if $(and $(filter ctrlpkt,$(METHOD)),$(filter 0,$(PARALLEL)),$(filter off,$(CTRL_MCAST)),$(filter on,$(SORT))),_sort)
sub_tag  := $(if $(filter-out 0,$(SUBSET)),_sub$(SUBSET))
prim_tag := $(if $(filter rtt,$(PRIM)),_rtt)
elf_tag  := $(tag)$(ser_tag)$(bw_tag)$(mcast_tag)$(span_tag)$(sort_tag)$(data_tag)$(sub_tag)$(prim_tag)$(reset_tag)
overlay_elf := overlay_$(NUM)$(elf_tag).elf
overlay_prj := overlay_$(NUM)$(elf_tag).prj
# What the overlay build keeps of aiecc's work directory: by default the two intermediates the reconfiguration
# harness's event decoder reads beyond aiecc's own outputs (--get writes them to the output dir; the recipe moves them
# into the project, beside the rest); KEEP=all persists every intermediate (--dump-intermediates, about 1.5 GB a
# build) for debugging. The ELF is the same either way.
KEEP ?= decoder
comma := ,
keep_flag := $(if $(filter all,$(KEEP)),--dump-intermediates,--get=npu_materialized.mlir$(comma)input_physical.mlir)
keep_mv = $(if $(filter all,$(KEEP)),,$(Q)cd $(BUILDDIR) && mv npu_materialized.mlir input_physical.mlir $(1)/)

# Standalone (non-union) design variant for the whole-context arms: gen.py
# --standalone => specialize(full_elf=True), so the design carries its OWN
# aiex.npu.load_pdi and self-configures under a PLAIN --get-full-elf (no fold).
$(BUILDDIR)/design_c%_sa.mlir: gen.py $(MAKEFILE_LIST) $(BUILDDIR)/.genflags
	@echo "==>  gen.py   $@  (standalone)"
	$(Q)mkdir -p $(BUILDDIR) && python3 gen.py --standalone --i $* --n $(NELEM) --dev $(DEV) $(GEN_FLAGS) > $@

# Whole-context arms compile each config to its OWN standalone full ELF via a
# genuine non-union path: gen.py --standalone (specialize(full_elf=True)) makes the
# design self-load its PDI, so a PLAIN --get-full-elf (no --reconfig-method fold)
# stands up + runs the array. full_c<i><tag>.elf exposes main:config_i.
# (cold/warm measure the whole-context lifecycle around it.)
full_elfs := $(foreach A,$(shell seq 1 $(NUM)),$(BUILDDIR)/full_c$(A)$(elf_tag).elf)

$(BUILDDIR)/full_c%$(elf_tag).elf: $(BUILDDIR)/design_c%_sa.mlir
	@echo "==>  aiecc    $@  (wholectx $(METHOD) ROWS=$(ROWS) COLS=$(COLS))"
	$(Q)cd $(BUILDDIR) && aiecc $(aiecc_flags) --get-full-elf $(sa_sel) \
	  --full-elf-name=full_c$*$(elf_tag).elf --dump-intermediates \
	  --tmpdir=full_c$*$(elf_tag).prj --output-dir=. design_c$*_sa.mlir

# test.cpp binds 2*COLS per-column buffers (COLS inputs then COLS outputs), each
# NELEM int32, and checks each out_c == in_c + 11*i. With TWO_INPUTS=1 it binds
# 3*COLS buffers (a, b, o) and checks out_c == a_c + b_c + 11*i.
run_args := $(NUM) --cols $(COLS) --n $(NELEM) --two-inputs $(TWO_INPUTS) \
	    --pad $(PAD) --tag "$(elf_tag)" --warmup $(WARMUP) --iters $(ITERS) \
	    --timeout $(TIMEOUT) --model $(MODEL) --cap $(CAP)$(if $(SAMPLES), --samples $(SAMPLES))$(if $(filter-out 0,$(strip $(DATA_ENTRY))), --data-entry 1)$(if $(filter 1,$(EMPTY_ENTRY)), --empty-entry 1)$(if $(filter 1,$(CFG_ENTRY)), --cfg-entry 1)$(if $(filter-out 0,$(SUBSET)), --subset-from $(SUBSET))$(if $(filter rtt,$(PRIM)), --expect-identity 1)$(if $(filter 1,$(NO_OUTPUT_CHECK)), --no-output-check 1)

CONFIG_DESIGNS := $(foreach A,$(shell seq 1 $(NUM)),$(BUILDDIR)/design_c$(A).mlir)

ifeq ($(MODEL),wholectx)
all: $(full_elfs) $(BUILDDIR)/test.exe
else
all: $(BUILDDIR)/$(overlay_elf) $(BUILDDIR)/test.exe
endif

# fused_bw / fused_cp: the fold writes its union module (a tile-less host
# @main with one @config_i sequence = aiex.configure of @config_i_config) to
# <tmpdir>/config_union.mlir before any pass runs. With the method marker
# stripped, a PLAIN aiecc builds it into one ELF, one hw_context, per-config
# entries main:config_i -- no --reconfig-method pass runs. The fold used to
# write it is loadpdi (the only one that adds nothing to the union module).
FUSED := $(filter fused_bw fused_cp fused_lp,$(METHOD))
ifneq ($(FUSED),)
ifneq ($(shell echo $$(( $(NUM) % 2 ))),0)
$(error METHOD=$(METHOD) needs an even NUM: the reset/overlay PDIs alternate parity per entry, and an odd NUM wraps config_1 onto the PDI config_NUM just loaded, which the firmware skips)
endif
# fused_lp: no flag -- each entry keeps its native load_pdi (RESET_ONLY=1: an empty-image PDI per entry).
fused_flag := $(if $(filter fused_bw,$(METHOD)),--expand-load-pdis,$(if $(filter fused_lp,$(METHOD)),,--load-pdi-to-ctrl-pkt --get-ctrlpkt))
$(BUILDDIR)/fused_union.mlir: $(CONFIG_DESIGNS)
	@echo "==>  aiecc    $@  (union module for $(METHOD))"
	$(Q)cd $(BUILDDIR) && aiecc $(aiecc_flags) --get-full-elf --reconfig-method=loadpdi \
	  --full-elf-name=fused_scratch.elf --tmpdir=fused_union.prj --output-dir=fused_scratch \
	  $(notdir $(CONFIG_DESIGNS))
	$(Q)sed 's/ {aiex.entry_device = {[^}]*}}//' $(BUILDDIR)/fused_union.prj/config_union.mlir > $@
	$(Q)! grep -q entry_device $@
# RESET_ONLY=1: the union module with every configuration emptied.
$(BUILDDIR)/fused_union_rst.mlir: $(BUILDDIR)/fused_union.mlir reset_only_union.py
	@echo "==>  reset-only $@  (configs emptied)"
	$(Q)python3 reset_only_union.py $< > $@
# RL_REPEAT=R: the union module with every entry's configure block repeated.
$(BUILDDIR)/fused_union$(if $(reset_on),_rst)_rl%.mlir: $(BUILDDIR)/fused_union.mlir reset_only_union.py
	@echo "==>  rl-repeat $@  (R=$(RL_REPEAT)$(if $(rl_keep), keep-run))"
	$(Q)python3 reset_only_union.py --repeat $(RL_REPEAT)$(if $(rl_keep), --keep-run) $< > $@
$(BUILDDIR)/$(overlay_elf): $(BUILDDIR)/$(union_mlir)
	@echo "==>  aiecc    $@  ($(METHOD) ROWS=$(ROWS) COLS=$(COLS), plain $(fused_flag))"
	$(Q)cd $(BUILDDIR) && aiecc $(aiecc_flags) --get-full-elf $(fused_flag) $(strip $(data_flag) $(nel_flag) $(rl_flag)) \
	  --full-elf-name=$(overlay_elf) $(keep_flag) --tmpdir=$(overlay_prj) \
	  --output-dir=. $(union_mlir)
	$(call keep_mv,$(overlay_prj))
else
$(BUILDDIR)/$(overlay_elf): $(CONFIG_DESIGNS)
	@echo "==>  aiecc    $@  (ROWS=$(ROWS) COLS=$(COLS) METHOD=$(METHOD) PARALLEL=$(PARALLEL))"
	$(Q)cd $(BUILDDIR) && aiecc $(aiecc_flags) $(overlay_sel) \
	  --full-elf-name=$(overlay_elf) $(keep_flag) --tmpdir=$(overlay_prj) \
	  --output-dir=. $(notdir $(CONFIG_DESIGNS))
	$(call keep_mv,$(overlay_prj))
endif
