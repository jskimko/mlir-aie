//===- ctrlpkt_overlay_spill.mlir -------------------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Spill fixture: a design that occupies column 0 only, with six circuit flows crossing from rows 2-3 to rows 4-5
// of column 0 (DMA and Core ports), more than column 0's north channels between rows 3 and 4 carry, so the router
// detours some through column 1. Column 1 is then configured (relay switchboxes) without any placed resource.
module {
  aie.device(npu2) @main {
    aie.runtime_sequence @seq(%a : memref<4xi32>) {
      aiex.configure @cfg {
        aiex.run @cfg_run(%a) : (memref<4xi32>)
      }
    }
  }
  aie.device(npu2) @cfg {
    %s = aie.tile(0, 0)
    %t2 = aie.tile(0, 2)
    %t3 = aie.tile(0, 3)
    %t4 = aie.tile(0, 4)
    %t5 = aie.tile(0, 5)
    aie.flow(%t2, DMA : 0, %t4, DMA : 0)
    aie.flow(%t2, DMA : 1, %t5, DMA : 0)
    aie.flow(%t3, DMA : 0, %t4, DMA : 1)
    aie.flow(%t3, DMA : 1, %t5, DMA : 1)
    aie.flow(%t2, Core : 0, %t5, Core : 0)
    aie.flow(%t3, Core : 0, %t4, Core : 0)
    aie.runtime_sequence @cfg_run(%a : memref<4xi32>) {
    }
  }
}
