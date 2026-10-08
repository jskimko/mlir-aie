##===- Makefile -----------------------------------------------------------===##
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
##===----------------------------------------------------------------------===##

name := whole-array-matmul

# Single-configuration fixture: the real basic/matrix_multiplication/whole_array
# design at a small multi-column geometry (n_aie_cols=COLS, M=K=64, N grows with
# COLS, micro-tile m=8/k=4/n=16), folded verbatim into one overlay ELF via aiecc's
# idiomatic-input auto-conform (--reconfig-method=$(METHOD) synthesizes @main:init
# and the design's @sequence config entry). This is the DENSE, tiled-BD,
# multi-column stress of auto-packetize + design-aware freeze: each column
# streams A + B (2 shim ingress), so aiecc auto-packetizes one shim-ingress leg
# per column and control time-shares it. NUM is not a sweep axis here (guarded
# below). COLS=2, 4 and 8 all run on device (the host takes --cols and checks
# it against .genflags; see the COLS block below).
NUM   ?= 1
NELEM ?= 4

# The kernel's stamp. kernels.mm() gives the kernel a content digest
# symbol_prefix/object_file_name (the same one as rung 13: the micro-tile
# (m=8, k=4, n=16) and dtypes (i16, i32) match), which moves with the kernel
# source or its compile configuration. gen.py --kernel-dir writes the object
# under the name the design's link_with references, so make tracks the compile
# by this stamp, not by the digest name.
KSTAMP := .kernel.stamp

# Congested vehicles (docs/xcol-multicast-spec.md): COLS=4|8 widen the
# whole_array design. The host (test.cpp) takes the same value as --cols and
# derives N from it.
BUILDDIR ?= build
COLS ?= 2
# MM_M / MM_K: the problem's M and K (gen.py --M / --K; 64 = gen.py's default).
MM_M ?= 64
MM_K ?= 64
GEN_FLAGS = $(if $(filter-out 2,$(COLS)), --cols $(COLS))$(if \
  $(filter-out 64,$(MM_M)), --M $(MM_M))$(if $(filter-out 64,$(MM_K)), --K $(MM_K))
DESIGN_STAMP := $(BUILDDIR)/.genflags

include ../common/common.mk

# One design: NUM is 1, except for the fused methods, which configure the design twice (NUM=2, see the fused rule).
ifeq ($(filter fused_bw fused_cp fused_lp,$(METHOD)),)
ifneq ($(NUM),1)
$(error 17-whole-array-matmul is a single-configuration fixture: NUM must be 1 (got $(NUM)).)
endif
else ifneq ($(NUM),2)
$(error 17-whole-array-matmul: METHOD=$(METHOD) configures the design twice: NUM must be 2 (got $(NUM)).)
endif

# wall / wall-auto are the two-column shim-MM2S gates; they are defined at COLS=2.
ifneq ($(COLS),2)
ifneq ($(filter wall wall-auto,$(MAKECMDGOALS)),)
$(error 17-whole-array-matmul: wall and wall-auto are defined at COLS=2 (got COLS=$(COLS)))
endif
endif

# The stamp file: rewritten only when GEN_FLAGS changes (cmp guard).
.PHONY: force-genflags
force-genflags:
$(BUILDDIR)/.genflags: force-genflags
	@mkdir -p $(BUILDDIR)
	@printf '%s\n' '$(GEN_FLAGS)' | cmp -s - $@ 2>/dev/null || \
	  printf '%s\n' '$(GEN_FLAGS)' > $@

.PHONY: sweep stats
sweep stats:
	@echo "17-whole-array-matmul is a single-configuration fixture -- no NUM sweep. Use: make run | make wall | make wall-auto" && exit 1

# AUTOPKT -- auto-packetize toggle (on by default in aiecc). AUTOPKT=0 disables it
# (--ctrlpkt-auto-packetize=false) to expose the raw per-column shim-MM2S wall
# (make wall). See rung 13 / rung 16 for the toggle rationale.
AUTOPKT ?= 1
ifeq ($(AUTOPKT),0)
aiecc_flags += --ctrlpkt-auto-packetize=false
endif

# CTRL_MCAST -- control-packet multicast grouping (off | column | span | array);
# PIN -- control-overlay pinning mode (adapt | blind | off). See docs/xcol-multicast-spec.md.
CTRL_MCAST ?= off
PIN        ?= adapt
ifneq ($(CTRL_MCAST),off)
aiecc_flags += --ctrlpkt-multicast=$(CTRL_MCAST)
endif
ifneq ($(PIN),adapt)
aiecc_flags += --ctrlpkt-pinned-overlay=$(PIN)
endif
# SPAN_SRC_COL -- multicast=span: the column whose shim sources the prefix
# (-1 = lowest core column).
SPAN_SRC_COL ?= -1
ifneq ($(SPAN_SRC_COL),-1)
aiecc_flags += --ctrlpkt-span-src-col=$(SPAN_SRC_COL)
endif
# SPAN_GROUPS -- multicast=span: '/'-separated column ranges (e.g. 0-3/4-7),
# each one multicast group sourced from its lowest column's shim (empty = one
# group of every core column).
SPAN_GROUPS ?=
ifneq ($(SPAN_GROUPS),)
aiecc_flags += --ctrlpkt-span-groups=$(SPAN_GROUPS)
endif

# PARALLEL_SHIMS -- control delivery schedule: 1 (default) = shim-parallel, 0 =
# serial (--ctrlpkt-parallel-shims=false; each control transfer is pushed and
# synced on its own shim channel before the next). A ctrlpkt delivery mode, as
# in rung 19; the serial arm carries _ser in its artifact names.
PARALLEL_SHIMS ?= 1
ser_tag := $(if $(filter ctrlpkt,$(METHOD)),$(if $(filter 0,$(PARALLEL_SHIMS)),_ser))
ifneq ($(ser_tag),)
aiecc_flags += --ctrlpkt-parallel-shims=false
endif

# DATA -- compile knob: 1 adds --data-only-entries, so the ELF also carries
# main:sequence_cfg / main:sequence_data / main:sequence_clr, main:sequence
# split into its configuration, data path and teardown. Not in the ELF name;
# the flags stamp rebuilds on a toggle.
# DATA_ENTRY -- run knob (default $(DATA)): 1 passes --data-entry 1, so the host
# times main:sequence_data between untimed main:sequence_cfg and
# main:sequence_clr dispatches; 0 times main:sequence. Needs a DATA=1 build.
DATA       ?= 0
DATA_ENTRY ?= $(DATA)
# An empty DATA (`make DATA=`) counts as 0.
ifneq ($(filter-out 0,$(strip $(DATA))),)
aiecc_flags += --data-only-entries
endif

overlay_sel := --get-full-elf --reconfig-method=$(METHOD)

overlay_elf := overlay_$(NUM)$(tag)$(ser_tag).elf
overlay_prj := overlay_$(NUM)$(tag)$(ser_tag).prj
run_args    := $(NUM) --tag "$(tag)$(ser_tag)" --cols $(COLS) --warmup $(WARMUP) --iters $(ITERS) --timeout $(TIMEOUT)$(if $(SAMPLES), --samples $(SAMPLES))$(if $(filter-out 0,$(DATA_ENTRY)), --data-entry $(DATA_ENTRY))

CONFIG_DESIGNS := $(foreach A,$(shell seq 1 $(NUM)),$(BUILDDIR)/design_c$(A).mlir)

all: $(BUILDDIR)/$(overlay_elf) $(BUILDDIR)/test.exe

# Compile the design's external matmul kernel (aie2p mm.cc) to the exact link_with
# object name via gen.py --kernel-dir (IRON's compile_external_kernel gives the
# digest-renamed symbol the design references). --kernel-dir must be absolute.
$(BUILDDIR)/$(KSTAMP): gen.py $(MAKEFILE_LIST)
	@echo "==>  kernel   $@"
	$(Q)mkdir -p $(BUILDDIR) && python3 gen.py --i 1 --dev $(DEV) --kernel-dir $(srcdir)/$(BUILDDIR) && touch $@

# The ELF's aiecc flags, rewritten only when they change (cmp guard), so a
# compile-only knob (CTRL_MCAST, PIN, AUTOPKT, SPAN_SRC_COL, SPAN_GROUPS, DATA)
# that is not in the ELF name still rebuilds it. One stamp per ELF name, so
# toggling between names in one BUILDDIR rebuilds neither.
elf_flags  := $(strip $(aiecc_flags) $(overlay_sel))
FLAGSTAMP  := $(BUILDDIR)/.aiecc_$(basename $(overlay_elf))
.PHONY: force-aiecc-flags
force-aiecc-flags:
$(FLAGSTAMP): force-aiecc-flags
	@mkdir -p $(BUILDDIR)
	@printf '%s\n' '$(elf_flags)' | cmp -s - $@ 2>/dev/null || \
	  printf '%s\n' '$(elf_flags)' > $@

# fused_bw / fused_cp / fused_lp, as on rung 18: the fold writes its union module (a tile-less host @main with
# one @config_i sequence = aiex.configure of @config_i_config) to <tmpdir>/config_union.mlir; with the method
# marker stripped, a PLAIN aiecc builds it into one ELF with entries main:config_i (fused_bw: --expand-load-pdis,
# CTE; fused_cp: --load-pdi-to-ctrl-pkt; fused_lp: native load_pdi). NUM must be even (the reset images alternate
# parity per entry; an odd NUM repeats the image just loaded, which the firmware skips); gen.py emits the same
# design for every i, so NUM=2 is this design configured twice. Each copy's runtime sequence is named config_<i>
# (design_f<i>.mlir), as rung 18's gen.py names its own: the fold rejects two sequences of one name.
FUSED := $(filter fused_bw fused_cp fused_lp,$(METHOD))
ifneq ($(FUSED),)
ifneq ($(shell echo $$(( $(NUM) % 2 ))),0)
$(error METHOD=$(METHOD) needs an even NUM (NUM=2: the design twice), see the fused rule)
endif
fused_flag := $(if $(filter fused_bw,$(METHOD)),--expand-load-pdis,$(if $(filter fused_lp,$(METHOD)),,--load-pdi-to-ctrl-pkt --get-ctrlpkt))
fused_data := $(if $(filter-out 0,$(strip $(DATA))),--data-only-entries)
FUSED_DESIGNS := $(foreach A,$(shell seq 1 $(NUM)),$(BUILDDIR)/design_f$(A).mlir)
$(BUILDDIR)/design_f%.mlir: $(BUILDDIR)/design_c%.mlir
	$(Q)sed 's/aie\.runtime_sequence(/aie.runtime_sequence @config_$*(/' $< > $@
	$(Q)test $$(grep -c 'aie.runtime_sequence @config_$*(' $@) = 1
$(BUILDDIR)/fused_union.mlir: $(FUSED_DESIGNS) $(BUILDDIR)/$(KSTAMP) $(FLAGSTAMP)
	@echo "==>  aiecc    $@  (union module for $(METHOD))"
	$(Q)cd $(BUILDDIR) && aiecc $(filter-out --data-only-entries,$(aiecc_flags)) --get-full-elf --reconfig-method=loadpdi \
	  --full-elf-name=fused_scratch.elf --tmpdir=fused_union.prj --output-dir=fused_scratch \
	  $(notdir $(FUSED_DESIGNS))
	$(Q)sed 's/ {aiex.entry_device = {[^}]*}}//' $(BUILDDIR)/fused_union.prj/config_union.mlir > $@
	$(Q)! grep -q entry_device $@
$(BUILDDIR)/$(overlay_elf): $(BUILDDIR)/fused_union.mlir
	@echo "==>  aiecc    $@  ($(METHOD) COLS=$(COLS), plain $(fused_flag))"
	$(Q)cd $(BUILDDIR) && aiecc $(filter-out --data-only-entries,$(aiecc_flags)) --get-full-elf $(fused_flag) $(fused_data) \
	  --full-elf-name=$(overlay_elf) --dump-intermediates --tmpdir=$(overlay_prj) \
	  --output-dir=. fused_union.mlir
else
$(BUILDDIR)/$(overlay_elf): $(CONFIG_DESIGNS) $(BUILDDIR)/$(KSTAMP) $(FLAGSTAMP)
	@echo "==>  aiecc    $@"
	$(Q)cd $(BUILDDIR) && aiecc $(aiecc_flags) $(overlay_sel) \
	  --full-elf-name=$(overlay_elf) --dump-intermediates --tmpdir=$(overlay_prj) \
	  --output-dir=. $(notdir $(CONFIG_DESIGNS))
endif

# Executable red test: the both-circuit (A, B) design MUST fail to route the IB
# control overlay per column (3 shim MM2S demanded, 2 available). Auto-packetize is
# on by default and clears it, so the wall is only reachable with AUTOPKT=0.
.PHONY: wall
wall:
	@echo "==>  wall     expect whole_array (auto-packetize OFF) to fail at the shim-MM2S wall"
	$(Q)mkdir -p $(BUILDDIR) && rm -f $(BUILDDIR)/design_c1.mlir $(BUILDDIR)/$(overlay_elf) $(BUILDDIR)/wall.log && rm -rf $(BUILDDIR)/$(overlay_prj)
	$(Q)if $(MAKE) NUM=1 AUTOPKT=0 > $(BUILDDIR)/wall.log 2>&1; then \
	    echo "FAIL: whole_array build unexpectedly succeeded -- the shim-MM2S wall is gone"; exit 1; fi; \
	  if grep -q "shim mm2s dma channels for column 0 are reserved by circuit-switched flows" $(BUILDDIR)/wall.log; then \
	    echo "PASS: whole_array hit the wall with the expected shim-MM2S diagnostic"; \
	  else echo "FAIL: whole_array failed, but not with the expected diagnostic:"; cat $(BUILDDIR)/wall.log; exit 1; fi

# Positive counterpart: the SAME design routes with auto-packetize ON (default).
.PHONY: wall-auto
wall-auto:
	@echo "==>  wall-auto  expect whole_array to ROUTE via auto-packetize (AUTOPKT=1)"
	$(Q)mkdir -p $(BUILDDIR) && rm -f $(BUILDDIR)/design_c1.mlir $(BUILDDIR)/$(overlay_elf) $(BUILDDIR)/wall-auto.log && rm -rf $(BUILDDIR)/$(overlay_prj)
	$(Q)if $(MAKE) NUM=1 AUTOPKT=1 > $(BUILDDIR)/wall-auto.log 2>&1; then \
	    echo "PASS: whole_array routed with auto-packetize"; \
	  else echo "FAIL: auto-packetize did not make whole_array route"; cat $(BUILDDIR)/wall-auto.log; exit 1; fi
