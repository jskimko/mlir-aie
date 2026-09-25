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

union:
	$(if $(CLASSES),,$(error union needs $(SINGLEDIR)/<cls>/<cls>.elf for at least one class; run make CLS=<cls> single))
	@echo "==>  aiecc    $(BUILDDIR)/union.elf  ($(words $(CLASSES)) classes, multicast=$(MODE), parallel_shims=$(PARALLEL_SHIMS))"
	$(Q)rm -rf $(BUILDDIR) && mkdir -p $(BUILDDIR)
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

.PHONY: gen single clean-gen clean-single

all: gen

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
