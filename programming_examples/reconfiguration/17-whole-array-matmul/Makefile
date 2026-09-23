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
# below). COLS=2 is the device-verified fixture; COLS=4|8 are offline congested
# vehicles (see the COLS block below).
NUM   ?= 1
NELEM ?= 4

# The kernel's stamp. kernels.mm() gives the kernel a content digest
# symbol_prefix/object_file_name (the same one as rung 13: the micro-tile
# (m=8, k=4, n=16) and dtypes (i16, i32) match), which moves with the kernel
# source or its compile configuration. gen.py --kernel-dir writes the object
# under the name the design's link_with references, so make tracks the compile
# by this stamp, not by the digest name.
KSTAMP := .kernel.stamp

# Offline congested vehicles (docs/xcol-multicast-spec.md): COLS=4|8 widen
# the whole_array design. The host (test.cpp) is sized for COLS=2, so those
# builds are offline-only.
BUILDDIR ?= build
COLS ?= 2
GEN_FLAGS = $(if $(filter-out 2,$(COLS)), --cols $(COLS))
DESIGN_STAMP := $(BUILDDIR)/.genflags

include ../common/common.mk

ifneq ($(NUM),1)
$(error 17-whole-array-matmul is a single-configuration fixture: NUM must be 1 (got $(NUM)).)
endif

# COLS=4|8 widen the design past what test.cpp (sized for COLS=2) can drive,
# so a device target at those widths is refused before any prerequisite builds.
ifneq ($(COLS),2)
ifneq ($(filter run wall wall-auto,$(MAKECMDGOALS)),)
$(error 17-whole-array-matmul: COLS=$(COLS) is an offline vehicle; the host is sized for COLS=2)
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

# PARALLEL_SHIMS -- control delivery schedule: 1 (default) = shim-parallel, 0 =
# serial (--ctrlpkt-parallel-shims=false; each control transfer is pushed and
# synced on its own shim channel before the next). A ctrlpkt delivery mode, as
# in rung 19; the serial arm carries _ser in its artifact names.
PARALLEL_SHIMS ?= 1
ser_tag := $(if $(filter ctrlpkt,$(METHOD)),$(if $(filter 0,$(PARALLEL_SHIMS)),_ser))
ifneq ($(ser_tag),)
aiecc_flags += --ctrlpkt-parallel-shims=false
endif

overlay_sel := --get-full-elf --reconfig-method=$(METHOD)

overlay_elf := overlay_$(NUM)$(tag)$(ser_tag).elf
overlay_prj := overlay_$(NUM)$(tag)$(ser_tag).prj
run_args    := $(NUM) --tag "$(tag)$(ser_tag)" --warmup $(WARMUP) --iters $(ITERS) --timeout $(TIMEOUT)

CONFIG_DESIGNS := $(BUILDDIR)/design_c1.mlir

all: $(BUILDDIR)/$(overlay_elf) $(BUILDDIR)/test.exe

# Compile the design's external matmul kernel (aie2p mm.cc) to the exact link_with
# object name via gen.py --kernel-dir (IRON's compile_external_kernel gives the
# digest-renamed symbol the design references). --kernel-dir must be absolute.
$(BUILDDIR)/$(KSTAMP): gen.py $(MAKEFILE_LIST)
	@echo "==>  kernel   $@"
	$(Q)mkdir -p $(BUILDDIR) && python3 gen.py --i 1 --dev $(DEV) --kernel-dir $(srcdir)/$(BUILDDIR) && touch $@

$(BUILDDIR)/$(overlay_elf): $(CONFIG_DESIGNS) $(BUILDDIR)/$(KSTAMP)
	@echo "==>  aiecc    $@"
	$(Q)cd $(BUILDDIR) && aiecc $(aiecc_flags) $(overlay_sel) \
	  --full-elf-name=$(overlay_elf) --dump-intermediates --tmpdir=$(overlay_prj) \
	  --output-dir=. $(notdir $(CONFIG_DESIGNS))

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
