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
