##===- Makefile -----------------------------------------------------------===##
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
##===----------------------------------------------------------------------===##

name := decode-union

# LLM decode's own designs: the 12 distinct designs of amd-npu's folded decode runlist
# (llama-3.2-1B, AFOLDS=scale,softmax,rope,strided,kv; 178 dispatches per token), each
# emitted by amd-npu's gen_designs.py as a standalone module with one runtime sequence
# named after its class. Run from decode_env.sh (torch + amd-iron on PYTHONPATH).
#
#   make DECODE=<amd-npu root> gen    generate every class into $(GENDIR)/ and --check it
#   make CLS=<cls> single             fold one class alone into $(SINGLEDIR)/<cls>/<cls>.elf
#   make BUILDDIR=<dir> MODE=.. PARALLEL_SHIMS=.. all    the union + test.exe (see union)
#   make BUILDDIR=bw BW=1 all         the blockwrites ELFs + test.exe (see bw)
#   make ... ENTRY=<cls> [REF=1] run  time main:<cls> against its reference (see host)
#   make ... ENTRIES=<a>,<b>,<a> run  several classes in order in one context (see host)
DECODE     ?=
PROMPT_LEN ?= 2048
CLS        ?=

include ../common/common.mk

GENDIR    := build_gen
SINGLEDIR := build_single
gen_py     = $(DECODE)/llama-fold/decode-ctrlpkt/gen_designs.py

# Per-design fold: the ctrlpkt overlay of one class with control multicast off.
# Auto-packetize is aiecc's default (on).
single_flags := $(aiecc_flags) --get-full-elf --reconfig-method=ctrlpkt --ctrlpkt-multicast=off

# --- union: one aiecc call over every folded class -------------------------
#
#   make BUILDDIR=<dir> MODE=off|column|span PARALLEL_SHIMS=0|1 union
#
# Every class whose `single` fold PASSed (its build_single/<cls>/<cls>.elf on
# disk -- single only writes the ELF on success) goes into ONE aiecc call, its
# module and kernels copied into $(BUILDDIR)/ first (aiecc reads link_with
# relative to its cwd, as `single` does). Each class module already carries
# its own aie.runtime_sequence @<cls> and unplaced aie.logical_tiles inside a
# distinct named aie.device (aiecc's config_union.mlir wraps it @<cls>_config,
# see the README), so folding N of them collides only if two classes' kernel
# objects share a filename with different content -- Task 6 found none real
# (gemv_attn_out and gemv_out_head share byte-identical gemv_2048k_64vs.o).
MODE           ?= off
PARALLEL_SHIMS ?= 1
ifeq ($(filter $(MODE),off column span),)
$(error MODE must be off, column, or span (got $(MODE)))
endif

ALL_CLASSES := $(shell python3 -c "import json; \
  print(' '.join(json.load(open('$(GENDIR)/manifest.json'))['classes']))" 2>/dev/null)
CLASSES     := $(foreach c,$(ALL_CLASSES),$(if $(wildcard $(SINGLEDIR)/$(c)/$(c).elf),$(c)))

union_flags := $(aiecc_flags) --get-full-elf --reconfig-method=ctrlpkt \
	       --ctrlpkt-multicast=$(MODE) \
	       $(if $(filter 0,$(PARALLEL_SHIMS)),--ctrlpkt-parallel-shims=false)

# Copy class $1's module + kernels into $(BUILDDIR)/, failing on a same-name
# kernel whose content differs from what an earlier class already copied.
define copy_class
	cp $(GENDIR)/$(1).mlir $(BUILDDIR)/ || exit 1; \
	for f in $(GENDIR)/kernels/$(1)/*; do \
	  [ -e "$$f" ] || continue; \
	  b=$$(basename "$$f"); \
	  if [ -e $(BUILDDIR)/$$b ]; then \
	    cmp -s "$$f" $(BUILDDIR)/$$b || { echo "kernel conflict: $$b ($(1)) differs from an earlier copy"; exit 1; }; \
	  else cp "$$f" $(BUILDDIR)/; fi; \
	done;
endef

# The union's aiecc flags and class list, rewritten only when they change (cmp
# guard): union.elf rebuilds when a class module, a kernel or the aiecc binary is
# newer than it, when MODE / PARALLEL_SHIMS change, or when the folded class list
# does -- and a second make with none of those runs nothing.
UFLAGSTAMP := $(BUILDDIR)/.aiecc_union
# The aiecc binary on PATH is a prerequisite of union.elf and of every
# blockwrites ELF, so a toolchain install newer than an ELF rebuilds it.
AIECC_BIN  := $(shell command -v aiecc 2>/dev/null)
union_key  := $(strip $(union_flags)) classes: $(CLASSES)
union_deps := $(foreach c,$(CLASSES),$(GENDIR)/$(c).mlir $(wildcard $(GENDIR)/kernels/$(c)/*))

.PHONY: force-union-flags
force-union-flags:
$(UFLAGSTAMP): force-union-flags
	@mkdir -p $(BUILDDIR)
	@printf '%s\n' '$(union_key)' | cmp -s - $@ 2>/dev/null || \
	  printf '%s\n' '$(union_key)' > $@

union: $(BUILDDIR)/union.elf

# The copied modules and kernels are removed first, so a regenerated kernel
# never meets its stale copy in copy_class's conflict check.
$(BUILDDIR)/union.elf: $(union_deps) $(UFLAGSTAMP) $(AIECC_BIN)
	$(if $(CLASSES),,$(error union needs $(SINGLEDIR)/<cls>/<cls>.elf for at least one class; run make CLS=<cls> single))
	@echo "==>  aiecc    $(BUILDDIR)/union.elf  ($(words $(CLASSES)) classes, multicast=$(MODE), parallel_shims=$(PARALLEL_SHIMS))"
	$(Q)rm -rf $(BUILDDIR)/union.prj $(BUILDDIR)/union.elf && \
	  find $(BUILDDIR) -maxdepth 1 -type f \( -name '*.mlir' -o -name '*.o' -o -name '*.a' \) -delete
	$(Q)$(foreach c,$(CLASSES),$(call copy_class,$(c)))
	$(Q)cd $(BUILDDIR) && aiecc $(union_flags) \
	  --full-elf-name=union.elf --dump-intermediates --tmpdir=union.prj \
	  --output-dir=. $(CLASSES:%=%.mlir)

# --- mapunion: the union plus rung 17's C=8 whole-array matmul (map only) --
#
#   make BUILDDIR=umap_<mode> MODE=column|span mapunion
#
# Decides nothing (Task 7 step 2): folds an unrelated, differently-shaped
# design into the same union to see whether the Makefile's structure and
# aiecc's ctrlpkt fold admit a design outside decode's own 12 at COLS=8 (rung
# 17's whole_array matmul, NUM=1 so one module, its own unnamed
# aie.runtime_sequence -> entry "sequence"). Regenerated fresh into rung 17's
# own build dir (never reused from another rung's scratch) so it postdates
# this install/bin/aiecc.
R17      ?= ../17-whole-array-matmul
R17DIR   := mapc8
R17MLIR  := $(R17)/$(R17DIR)/design_c1.mlir

.PHONY: union mapunion
mapunion:
	$(if $(filter $(MODE),column span),,$(error mapunion needs MODE=column or span (got $(MODE))))
	$(if $(CLASSES),,$(error mapunion needs $(SINGLEDIR)/<cls>/<cls>.elf for at least one class; run make CLS=<cls> single))
	@echo "==>  aiecc    $(BUILDDIR)/union.elf  ($(words $(CLASSES)) decode classes + rung17 C=8 matmul, multicast=$(MODE))"
	$(Q)$(MAKE) -C $(R17) BUILDDIR=$(R17DIR) COLS=8 NUM=1 $(R17DIR)/design_c1.mlir $(R17DIR)/.kernel.stamp
	$(Q)rm -rf $(BUILDDIR) && mkdir -p $(BUILDDIR)
	$(Q)$(foreach c,$(CLASSES),$(call copy_class,$(c)))
	$(Q)cp $(R17MLIR) $(BUILDDIR)/r17_matmul_c8.mlir
	$(Q)for f in $(R17)/$(R17DIR)/*.o; do \
	  [ -e "$$f" ] || continue; \
	  b=$$(basename "$$f"); \
	  if [ -e $(BUILDDIR)/$$b ]; then \
	    cmp -s "$$f" $(BUILDDIR)/$$b || { echo "kernel conflict: $$b (rung17 matmul) differs from a decode copy"; exit 1; }; \
	  else cp "$$f" $(BUILDDIR)/; fi; \
	done
	$(Q)cd $(BUILDDIR) && aiecc $(union_flags) \
	  --full-elf-name=union.elf --dump-intermediates --tmpdir=union.prj \
	  --output-dir=. $(CLASSES:%=%.mlir) r17_matmul_c8.mlir

# --- bw: the blockwrites single-design ELFs (the oracle) --------------------
#
#   make BUILDDIR=bw BW=1 all
#
# Every class alone, compiled the way amd-iron's AieccFullElfCompilationRule
# compiles a full ELF: its runtime sequence opens with the design's own
# aiex.npu.load_pdi (what Program.resolve_program emits with _iron_full_elf
# set; gen leaves it out) and aiecc runs with --expand-load-pdis
# --get-scratchpad-parameters -j1, so main:<cls> writes the class's whole
# configuration as block writes on every dispatch. One work dir per class,
# $(BUILDDIR)/<cls>.prj/ (the module as aie.mlir plus its kernels, as iron's
# work dir holds them); the ELF lands at $(BUILDDIR)/<cls>.elf.
BW ?= 0
BWFLAGSTAMP := $(BUILDDIR)/.aiecc_bw
bw_flags    := $(aiecc_flags) -j1 --expand-load-pdis --get-scratchpad-parameters \
	       --get-full-elf --get-input-with-addresses

.PHONY: force-bw-flags
force-bw-flags:
$(BWFLAGSTAMP): force-bw-flags
	@mkdir -p $(BUILDDIR)
	@printf '%s\n' '$(bw_flags)' | cmp -s - $@ 2>/dev/null || \
	  printf '%s\n' '$(bw_flags)' > $@

define bw_rule
$(BUILDDIR)/$(1).elf: $(GENDIR)/$(1).mlir $(wildcard $(GENDIR)/kernels/$(1)/*) $(BWFLAGSTAMP) $(AIECC_BIN)
	@echo "==>  aiecc    $$@  (blockwrites, --expand-load-pdis)"
	$(Q)rm -rf $(BUILDDIR)/$(1).prj $$@ && mkdir -p $(BUILDDIR)/$(1).prj
	$(Q)sed '/aie.runtime_sequence @$(1)(/a\      aiex.npu.load_pdi {device_ref = @main}' \
	  $(GENDIR)/$(1).mlir > $(BUILDDIR)/$(1).prj/aie.mlir
	$(Q)test "$$$$(grep -c 'aiex.npu.load_pdi' $(BUILDDIR)/$(1).prj/aie.mlir)" = 1 || \
	  { echo "$(1).mlir: expected one aie.runtime_sequence @$(1)"; exit 1; }
	$(Q)$(if $(wildcard $(GENDIR)/kernels/$(1)/*),cp $(wildcard $(GENDIR)/kernels/$(1)/*) $(BUILDDIR)/$(1).prj/)
	$(Q)cd $(BUILDDIR)/$(1).prj && aiecc $(bw_flags) \
	  --full-elf-name=$(abspath $(BUILDDIR))/$(1).elf --tmpdir=. --output-dir=. aie.mlir
endef
$(foreach c,$(ALL_CLASSES),$(eval $(call bw_rule,$(c))))

# --- host: test.exe, run knobs ----------------------------------------------
#
#   make BUILDDIR=u_<mode>_ps<s> MODE=<mode> PARALLEL_SHIMS=<s> ENTRY=<cls> run
#   make BUILDDIR=bw BW=1 ENTRY=<cls> [REF=1] run
#   make BUILDDIR=u_<mode>_ps<s> MODE=<mode> PARALLEL_SHIMS=<s> ENTRIES=<a>,<b>,<a> run
#
# ENTRY (the class whose main:<cls> is timed), ENTRIES and REF are run-only: none
# is in an artifact name or a flags stamp, so switching them rebuilds nothing.
# ENTRIES (exclusive with ENTRY and BW=1) dispatches the listed classes in order
# inside one hardware context of union.elf, each checked against its reference.
# REF=1 (BW=1 only) dispatches the class's blockwrites ELF once and writes the
# reference instead of timing. Every build dir reads the same REFDIR:
# inputs_<cls>.bin (seed 1234, written on first use) and ref_<cls>.bin.
ENTRY   ?=
ENTRIES ?=
REF     ?= 0
REFDIR  ?= $(srcdir)/build_refs
comma   := ,

ifneq ($(filter run,$(MAKECMDGOALS)),)
ifneq ($(ENTRIES),)
ifneq ($(ENTRY),)
$(error ENTRY and ENTRIES are exclusive)
endif
ifneq ($(BW),0)
$(error ENTRIES runs union.elf only (no BW=1))
endif
$(foreach c,$(subst $(comma), ,$(ENTRIES)),$(if $(filter $(c),$(ALL_CLASSES)),,$(error ENTRIES: $(c) is not a class of $(GENDIR)/manifest.json)))
else
ifeq ($(ENTRY),)
$(error run needs ENTRY=<cls> or ENTRIES=<cls>,<cls>,...; the classes are the keys of $(GENDIR)/manifest.json)
endif
ifeq ($(filter $(ENTRY),$(ALL_CLASSES)),)
$(error ENTRY=$(ENTRY) is not a class of $(GENDIR)/manifest.json)
endif
endif
ifneq ($(REF),0)
ifneq ($(BW),1)
$(error REF=1 needs BW=1: the reference is the blockwrites ELF's output)
endif
endif
endif

run_desc := $(or $(ENTRIES),$(ENTRY)) from $(if $(filter 1,$(BW)),$(ENTRY).elf (blockwrites),union.elf (multicast=$(MODE), parallel_shims=$(PARALLEL_SHIMS)))$(if $(filter-out 0,$(REF)), -- write reference)
run_args := 1 --tag $(if $(filter 1,$(BW)),$(ENTRY),union) $(if $(ENTRIES),--entries $(ENTRIES),--entry $(ENTRY)) \
	    --gendir $(srcdir)/$(GENDIR) --refdir $(REFDIR)$(if $(filter 1,$(BW)), --bw 1)$(if $(filter-out 0,$(REF)), --ref 1) \
	    --warmup $(WARMUP) --iters $(ITERS) --timeout $(TIMEOUT)$(if $(SAMPLES), --samples $(SAMPLES))

.PHONY: gen single clean-gen clean-single

# BW=1: the blockwrites ELF of every class + the host; otherwise the union +
# the host.
all: $(if $(filter 1,$(BW)),$(ALL_CLASSES:%=$(BUILDDIR)/%.elf),$(BUILDDIR)/union.elf) $(BUILDDIR)/test.exe

gen:
	$(if $(DECODE),,$(error gen needs DECODE=<amd-npu root>))
	@echo "==>  gen      $(GENDIR)/  (prompt_len=$(PROMPT_LEN))"
	$(Q)python3 $(gen_py) --prompt-len $(PROMPT_LEN) --out $(srcdir)/$(GENDIR)
	$(Q)python3 $(gen_py) --prompt-len $(PROMPT_LEN) --check $(srcdir)/$(GENDIR)

# The class's module and the kernel objects it links, copied into its own dir so the
# fold sees only that design.
single:
	$(if $(CLS),,$(error single needs CLS=<class>; the classes are the keys of $(GENDIR)/manifest.json))
	@test -f $(GENDIR)/$(CLS).mlir || { echo "no $(GENDIR)/$(CLS).mlir (run make gen)"; exit 1; }
	@echo "==>  aiecc    $(SINGLEDIR)/$(CLS)/$(CLS).elf  (ctrlpkt, multicast off)"
	$(Q)rm -rf $(SINGLEDIR)/$(CLS) && mkdir -p $(SINGLEDIR)/$(CLS)
	$(Q)cp $(GENDIR)/$(CLS).mlir $(wildcard $(GENDIR)/kernels/$(CLS)/*) $(SINGLEDIR)/$(CLS)/
	$(Q)cd $(SINGLEDIR)/$(CLS) && aiecc $(single_flags) \
	  --full-elf-name=$(CLS).elf --dump-intermediates --tmpdir=$(CLS).prj \
	  --output-dir=. $(CLS).mlir

clean-gen:
	@echo "==>  clean    $(GENDIR)/"
	$(Q)rm -rf $(GENDIR)

clean-single:
	@echo "==>  clean    $(SINGLEDIR)/"
	$(Q)rm -rf $(SINGLEDIR)
