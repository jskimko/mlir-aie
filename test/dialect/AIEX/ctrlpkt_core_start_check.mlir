//===- ctrlpkt_core_start_check.mlir ---------------------*- MLIR -*-===//
//
// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// RUN: aie-opt --aie-ctrlpkt-core-start-check --split-input-file --verify-diagnostics %s | FileCheck %s

// proved_memtile_relay: shim MM2S 1 (runtime-driven) -> memtile S2MM 0 -> memtile MM2S 0 -> tile S2MM 0; the core's
// first acquire is on the consumer lock (init 0), then a producer acquire, then the store.
// CHECK-LABEL: @proved_memtile_relay
// CHECK: aie.core(%[[T:.*]]) {
// CHECK: } {ctrl_pkt_core_gated}
aie.device(npu2) @proved_memtile_relay {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// proved_cross_column_feed: the shim and memtile are in column 1, the core in column 0 (the rung 20 / llama GEMV
// relay shape).
// CHECK-LABEL: @proved_cross_column_feed
// CHECK: aie.core(%[[T:.*]]) {
// CHECK: } {ctrl_pkt_core_gated}
aie.device(npu2) @proved_cross_column_feed {
  %shim = aie.tile(1, 0)
  %mt = aie.tile(1, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// proved_packet_flow_relay: the shim -> memtile leg is a packet flow, and the allocation carries its packet info.
// CHECK-LABEL: @proved_packet_flow_relay
// CHECK: aie.core(%[[T:.*]]) {
// CHECK: } {ctrl_pkt_core_gated}
aie.device(npu2) @proved_packet_flow_relay {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.packet_flow(0) {
    aie.packet_source<%shim, DMA : 1>
    aie.packet_dest<%mt, DMA : 0>
  }
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1, <pkt_type = 0, pkt_id = 0>)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// proved_producer_core: a second core on (0, 3), gated on its own shim feed, releases a lock %x on the consumer's
// tile (0, 2) (init 0), which the first core acquires first: the core-to-core shape, gated on the consumer's own
// tile.
// CHECK-LABEL: @proved_producer_core
// CHECK: aie.core(%[[T3:.*]]) {
// CHECK: } {ctrl_pkt_core_gated}
// CHECK: aie.core(%[[T:.*]]) {
// CHECK: } {ctrl_pkt_core_gated}
aie.device(npu2) @proved_producer_core {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %t3 = aie.tile(0, 3)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  %x = aie.lock(%t, 4) {init = 0 : i32}
  %ib3 = aie.buffer(%t3) : memref<4xi32>
  %i3prod = aie.lock(%t3, 0) {init = 1 : i32}
  %i3cons = aie.lock(%t3, 1) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.flow(%shim, DMA : 0, %t3, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  aie.shim_dma_allocation @in3(%shim, MM2S, 0)
  %core3 = aie.core(%t3) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 7 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%i3cons, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ib3[%c0] : memref<4xi32>
      aie.use_lock(%i3prod, Release, %c1_i32)
      aie.use_lock(%x, Release, %c1_i32)
    }
    aie.end
  }
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%x, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mem3 = aie.mem(%t3) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%i3prod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib3 : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%i3cons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    aie.end
  }
}

// -----

// FG1-a unproved_store_first: a store to the input buffer %ib before the first acquire; %ib's S2MM BD waits on
// %iprod (init 1), which does not gate.
// CHECK-LABEL: @unproved_store_first
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_store_first {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{core (0, 2) not proved gated: a BD on a pre-gate buffer that does not wait}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      memref.store %v, %ib[%c0] : memref<4xi32>
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// FG1-b proved_produce_first_store: the first acquire is the producer lock (init 1, acquire >= 1: does not gate),
// then the store to %ob, then the consumer acquire. %ob is guarded: its only BD (MM2S) waits on %ocons (init 0),
// which only this core releases.
// CHECK-LABEL: @proved_produce_first_store
// CHECK: aie.core(%[[T:.*]]) {
// CHECK: } {ctrl_pkt_core_gated}
aie.device(npu2) @proved_produce_first_store {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// FG1-c unproved_neighbour_column_lock: the core on (1, 2) acquires first a lock on (0, 2) (init 0) released by
// tile (0, 2)'s S2MM BD.
// CHECK-LABEL: @unproved_neighbour_column_lock
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_neighbour_column_lock {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %t12 = aie.tile(1, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{core (1, 2) not proved gated: a lock on another tile}}
  %core = aie.core(%t12) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_same_column_other_tile_lock: the core on (0, 3) acquires first a lock on (0, 2) (init 0) released by
// tile (0, 2)'s S2MM BD, fed from the shim through the memtile.
// CHECK-LABEL: @unproved_same_column_other_tile_lock
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_same_column_other_tile_lock {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %t3 = aie.tile(0, 3)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{core (0, 3) not proved gated: a lock on another tile}}
  %core = aie.core(%t3) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// proved_acquire_equal_init_above: the first acquire is acquire-equal 1 on %iprod (init 1, so init < v fails: not a
// gate), then the store to the guarded %ob, then the gate on %icons. Taking %iprod as the gate would refuse the core
// (%iprod has no releaser).
// CHECK-LABEL: @proved_acquire_equal_init_above
// CHECK: aie.core(%[[T:.*]]) {
// CHECK: } {ctrl_pkt_core_gated}
aie.device(npu2) @proved_acquire_equal_init_above {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%iprod, Acquire, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_nonblocking: the first acquire is non-blocking.
// CHECK-LABEL: @unproved_nonblocking
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_nonblocking {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{a non-blocking acquire}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32, NonBlocking)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_host_write32: the runtime sequence writes a register of the core's tile.
// CHECK-LABEL: @unproved_host_write32
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_host_write32 {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{a host MMIO write to the core's tile}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  aie.runtime_sequence @seq() {
    %a = arith.constant 1024 : i32
    %v = arith.constant 0 : i32
    aiex.npu.write32(%a, %v) {column = 0 : i32, row = 2 : i32} : i32, i32
  }
}

// -----

// unproved_bd_acq_disabled: the memtile MM2S BD's acquire does not wait (acq_en = false).
// CHECK-LABEL: @unproved_bd_acq_disabled
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_bd_acq_disabled {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{a BD acquire that does not wait}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32) {acq_en = false}
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// FG1-d unproved_ungated_producer_core: as proved_producer_core, but the producer core stores before its first
// acquire.
// CHECK-LABEL: @unproved_ungated_producer_core
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_ungated_producer_core {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %t3 = aie.tile(0, 3)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  %x = aie.lock(%t, 4) {init = 0 : i32}
  %ib3 = aie.buffer(%t3) : memref<4xi32>
  %i3prod = aie.lock(%t3, 0) {init = 1 : i32}
  %i3cons = aie.lock(%t3, 1) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.flow(%shim, DMA : 0, %t3, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  aie.shim_dma_allocation @in3(%shim, MM2S, 0)
  // expected-remark @below {{core (0, 3) not proved gated: a BD on a pre-gate buffer that does not wait}}
  %core3 = aie.core(%t3) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 7 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      memref.store %v, %ib3[%c0] : memref<4xi32>
      aie.use_lock(%i3cons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%i3prod, Release, %c1_i32)
      aie.use_lock(%x, Release, %c1_i32)
    }
    aie.end
  }
  // expected-remark @below {{core (0, 2) not proved gated: released by core (0, 3), not proved}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%x, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mem3 = aie.mem(%t3) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%i3prod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib3 : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%i3cons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    aie.end
  }
}

// -----

// unproved_host_set_lock: the runtime sequence also sets the gating lock.
// CHECK-LABEL: @unproved_host_set_lock
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_host_set_lock {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{released by a host set_lock (runtime parameter)}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  aie.runtime_sequence @seq() {
    aiex.set_lock(%icons, 1)
  }
}

// -----

// unproved_call_first: an external kernel call on the input buffer %ib before the first acquire.
// CHECK-LABEL: @unproved_call_first
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_call_first {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  func.func private @k(memref<4xi32>)
  // expected-remark @below {{a BD on a pre-gate buffer that does not wait}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      func.call @k(%ib) : (memref<4xi32>) -> ()
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_dynamic_loop (1 of 2): the upper bound is effect-free index math, allowed before the loop, but not a
// constant op.
// CHECK-LABEL: @unproved_dynamic_loop_ub
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_dynamic_loop_ub {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{a loop that may not run before the gating acquire}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    %c4 = arith.constant 4 : index
    %ub = arith.addi %c4, %c0 : index
    scf.for %i = %c0 to %ub step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_dynamic_loop (2 of 2): a zero-trip loop.
// CHECK-LABEL: @unproved_dynamic_loop_zero_trip
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_dynamic_loop_zero_trip {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{a loop that may not run before the gating acquire}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c1 to %c0 step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_static_shim: the shim also has a statically configured MM2S (an aie.shim_dma region).
// CHECK-LABEL: @unproved_static_shim
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_static_shim {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{a shim MM2S channel the runtime sequence does not drive}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %shimdma = aie.shim_dma(%shim) {
    %0 = aie.dma_start(MM2S, 1, ^bb1, ^bb2)
  ^bb1:
    %ext = aie.external_buffer {sym_name = "ext_in"} : memref<16xi32>
    aie.dma_bd(%ext : memref<16xi32> offset = 0 len = 16)
    aie.next_bd ^bb2
  ^bb2:
    aie.end
  }
}

// -----

// unproved_lock_select_release: a core on (0, 3) releases the gating lock through arith.select; a lock operand not
// defined by aie.lock refuses every core of the device.
// CHECK-LABEL: @unproved_lock_select_release
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_lock_select_release {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %t3 = aie.tile(0, 3)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{core (0, 3) not proved gated: a lock not resolved to aie.lock}}
  %core3 = aie.core(%t3) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %c1_i32 = arith.constant 1 : i32
    %true = arith.constant true
    %l = arith.select %true, %icons, %ocons : index
    aie.use_lock(%l, Release, %c1_i32)
    aie.end
  }
  // expected-remark @below {{core (0, 2) not proved gated: a lock not resolved to aie.lock}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_lock_iter_arg_release: a core on (0, 3) releases the gating lock through an scf.for iter_arg.
// CHECK-LABEL: @unproved_lock_iter_arg_release
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_lock_iter_arg_release {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %t3 = aie.tile(0, 3)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{core (0, 3) not proved gated: a lock not resolved to aie.lock}}
  %core3 = aie.core(%t3) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %c1_i32 = arith.constant 1 : i32
    %r = scf.for %i = %c0 to %c1 step %c1 iter_args(%l = %icons) -> (index) {
      aie.use_lock(%l, Release, %c1_i32)
      scf.yield %l : index
    }
    aie.end
  }
  // expected-remark @below {{core (0, 2) not proved gated: a lock not resolved to aie.lock}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_lock_func_arg_release: a core on (0, 3) calls a function that releases its lock argument, the gating
// lock.
// CHECK-LABEL: @unproved_lock_func_arg_release
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_lock_func_arg_release {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %t3 = aie.tile(0, 3)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  func.func @rel(%l: index) {
    %c1_i32 = arith.constant 1 : i32
    aie.use_lock(%l, Release, %c1_i32)
    return
  }
  // expected-remark @below {{core (0, 3) not proved gated: a lock not resolved to aie.lock}}
  %core3 = aie.core(%t3) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %c1_i32 = arith.constant 1 : i32
    func.call @rel(%icons) : (index) -> ()
    aie.end
  }
  // expected-remark @below {{core (0, 2) not proved gated: a lock not resolved to aie.lock}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_lock_passed_to_call: a core on (0, 3) passes the gating lock to an external function.
// CHECK-LABEL: @unproved_lock_passed_to_call
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_lock_passed_to_call {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %t3 = aie.tile(0, 3)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  func.func private @k2(index)
  // expected-remark @below {{core (0, 3) not proved gated: a lock passed to a non-lock op: func.call}}
  %core3 = aie.core(%t3) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %c1_i32 = arith.constant 1 : i32
    func.call @k2(%icons) : (index) -> ()
    aie.end
  }
  // expected-remark @below {{core (0, 2) not proved gated: a lock passed to a non-lock op: func.call}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_lock_select_acquire: the core's first acquire goes through arith.select: a remark, not a crash.
// CHECK-LABEL: @unproved_lock_select_acquire
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_lock_select_acquire {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{core (0, 2) not proved gated: a lock not resolved to aie.lock}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      %true = arith.constant true
      %l = arith.select %true, %icons, %ocons : index
      aie.use_lock(%l, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_unsigned_zero_trip: an unsigned loop from -1 (2^64 - 1) to 0 runs zero times; the store after it is
// the first thing the core does.
// CHECK-LABEL: @unproved_unsigned_zero_trip
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_unsigned_zero_trip {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{a loop that may not run before the gating acquire}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    %cm1 = arith.constant -1 : index
    scf.for unsigned %i = %cm1 to %c0 step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    memref.store %v, %ob[%c0] : memref<4xi32>
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// proved_configure_run: a host device's sequence configures this device and runs its sequence, with no other host
// op: the core stays proved.
// CHECK-LABEL: @proved_configure_run
// CHECK: aie.core(%[[T:.*]]) {
// CHECK: } {ctrl_pkt_core_gated}
aie.device(npu2) @proved_configure_run {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  aie.runtime_sequence @seq(%a: memref<16xi32>) {
    aiex.npu.dma_memcpy_nd(%a[0, 0, 0, 0][1, 1, 1, 16][0, 0, 0, 1]) {id = 0 : i64, metadata = @in} : memref<16xi32>
  }
}
aie.device(npu2) @main_proved_configure_run {
  %shim = aie.tile(0, 0)
  aie.runtime_sequence @run(%a: memref<16xi32>) {
    aiex.configure @proved_configure_run {
      aiex.run @seq(%a) : (memref<16xi32>)
    }
  }
}

// -----

// unproved_host_write_configuring_seq: the host device's sequence that configures this device writes a register of
// the core's tile (0x1F010, the gating lock's value) after the configure, in the same entry.
// CHECK-LABEL: @unproved_host_write_configuring_seq
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_host_write_configuring_seq {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{core (0, 2) not proved gated: a host MMIO write to the core's tile}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  aie.runtime_sequence @seq(%a: memref<16xi32>) {
    aiex.npu.dma_memcpy_nd(%a[0, 0, 0, 0][1, 1, 1, 16][0, 0, 0, 1]) {id = 0 : i64, metadata = @in} : memref<16xi32>
  }
}
aie.device(npu2) @main_unproved_host_write_configuring_seq {
  %shim = aie.tile(0, 0)
  aie.runtime_sequence @run(%a: memref<16xi32>) {
    aiex.configure @unproved_host_write_configuring_seq {
      aiex.run @seq(%a) : (memref<16xi32>)
    }
    %addr = arith.constant 0x1F010 : i32
    %one = arith.constant 1 : i32
    aiex.npu.write32(%addr, %one) {column = 0 : i32, row = 2 : i32} : i32, i32
  }
}

// -----

// unproved_host_write_in_configure (the review's h1 reproducer): the same write both inside the aiex.configure
// region and after it; an op in a configure region other than aiex.run is unmodelled.
// CHECK-LABEL: @unproved_host_write_in_configure
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_host_write_in_configure {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{core (0, 2) not proved gated: an unmodelled op in an aiex.configure region: aiex.npu.write32}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  aie.runtime_sequence @seq(%a: memref<16xi32>) {
    aiex.npu.dma_memcpy_nd(%a[0, 0, 0, 0][1, 1, 1, 16][0, 0, 0, 1]) {id = 0 : i64, metadata = @in} : memref<16xi32>
  }
}
aie.device(npu2) @main_unproved_host_write_in_configure {
  %shim = aie.tile(0, 0)
  aie.runtime_sequence @run(%a: memref<16xi32>) {
    aiex.configure @unproved_host_write_in_configure {
      %addr = arith.constant 0x1F010 : i32
      %one = arith.constant 1 : i32
      aiex.npu.write32(%addr, %one) {column = 0 : i32, row = 2 : i32} : i32, i32
      aiex.run @seq(%a) : (memref<16xi32>)
    }
    %addr2 = arith.constant 0x1F010 : i32
    %one2 = arith.constant 1 : i32
    aiex.npu.write32(%addr2, %one2) {column = 0 : i32, row = 2 : i32} : i32, i32
  }
}

// -----

// unproved_host_write_load_pdi_seq: a sequence that loads this device's PDI writes a register of the core's tile.
// CHECK-LABEL: @unproved_host_write_load_pdi_seq
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_host_write_load_pdi_seq {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{core (0, 2) not proved gated: a host MMIO write to the core's tile}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  aie.runtime_sequence @seq(%a: memref<16xi32>) {
    aiex.npu.dma_memcpy_nd(%a[0, 0, 0, 0][1, 1, 1, 16][0, 0, 0, 1]) {id = 0 : i64, metadata = @in} : memref<16xi32>
  }
}
aie.device(npu2) @main_unproved_host_write_load_pdi_seq {
  %shim = aie.tile(0, 0)
  aie.runtime_sequence @run(%a: memref<16xi32>) {
    aiex.npu.load_pdi {device_ref = @unproved_host_write_load_pdi_seq}
    %addr = arith.constant 0x1F010 : i32
    %one = arith.constant 1 : i32
    aiex.npu.write32(%addr, %one) {column = 0 : i32, row = 2 : i32} : i32, i32
  }
}

// -----

// unproved_host_set_lock_configuring_seq: the configuring sequence sets a lock of its own device on tile (0, 2),
// the core's tile.
// CHECK-LABEL: @unproved_host_set_lock_configuring_seq
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_host_set_lock_configuring_seq {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{core (0, 2) not proved gated: a host MMIO write to the core's tile}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  aie.runtime_sequence @seq(%a: memref<16xi32>) {
    aiex.npu.dma_memcpy_nd(%a[0, 0, 0, 0][1, 1, 1, 16][0, 0, 0, 1]) {id = 0 : i64, metadata = @in} : memref<16xi32>
  }
}
aie.device(npu2) @main_unproved_host_set_lock_configuring_seq {
  %shim = aie.tile(0, 0)
  %ht = aie.tile(0, 2)
  %hl = aie.lock(%ht, 1)
  aie.runtime_sequence @run(%a: memref<16xi32>) {
    aiex.configure @unproved_host_set_lock_configuring_seq {
      aiex.run @seq(%a) : (memref<16xi32>)
    }
    aiex.set_lock(%hl, 1)
  }
}

// -----

// proved_host_write_unrelated_device: another device's sequence, which neither configures nor loads this device,
// writes tile (0, 2): it runs in another entry, so the core stays proved.
// CHECK-LABEL: @proved_host_write_unrelated_device
// CHECK: aie.core(%[[T:.*]]) {
// CHECK: } {ctrl_pkt_core_gated}
aie.device(npu2) @proved_host_write_unrelated_device {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  aie.runtime_sequence @seq(%a: memref<16xi32>) {
    aiex.npu.dma_memcpy_nd(%a[0, 0, 0, 0][1, 1, 1, 16][0, 0, 0, 1]) {id = 0 : i64, metadata = @in} : memref<16xi32>
  }
}
aie.device(npu2) @other_proved_host_write_unrelated_device {
  %shim = aie.tile(0, 0)
  aie.runtime_sequence @run(%a: memref<16xi32>) {
    %addr = arith.constant 0x1F010 : i32
    %one = arith.constant 1 : i32
    aiex.npu.write32(%addr, %one) {column = 0 : i32, row = 2 : i32} : i32, i32
  }
}

// -----

// unproved_memref_read_before_gate (the review's h2 reproducer): aievec.upd is Pure but reads its memref operand,
// here the west neighbour's buffer in column 0, before the gating acquire.
// CHECK-LABEL: @unproved_memref_read_before_gate
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_memref_read_before_gate {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(1, 2)
  %w = aie.tile(0, 2)
  %wb = aie.buffer(%w) {sym_name = "west_buf"} : memref<16xi32>
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{core (1, 2) not proved gated: a memref operand before the gating acquire: aievec.upd}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    %x = aievec.upd %wb[%c0] {index = 0 : i8, offset = 0 : i32} : memref<16xi32>, vector<16xi32>
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      vector.store %x, %wb[%c0] : memref<16xi32>, vector<16xi32>
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_s2mm_zero_length: the S2MM BD that releases the gating lock has len = 0.
// CHECK-LABEL: @unproved_s2mm_zero_length
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_s2mm_zero_length {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{core (0, 2) not proved gated: a zero-length S2MM BD}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 0) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// proved_view_before_gate: a memref.collapse_shape (a view: address computation, no access) before the gating
// acquire; the store through it comes after the gate.
// CHECK-LABEL: @proved_view_before_gate
// CHECK: aie.core(%[[T:.*]]) {
// CHECK: } {ctrl_pkt_core_gated}
aie.device(npu2) @proved_view_before_gate {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  %vb = aie.buffer(%t) : memref<2x2xi32>
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    %cs = memref.collapse_shape %vb [[0, 1]] : memref<2x2xi32> into memref<4xi32>
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %cs[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_unranked_memref_operand: a view to an unranked memref is allowed, but memref.rank, effect-free and not a
// view, takes a memref operand before the gating acquire, here a view of the input buffer %ib.
// CHECK-LABEL: @unproved_unranked_memref_operand
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_unranked_memref_operand {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{core (0, 2) not proved gated: a memref operand before the gating acquire: memref.rank: a BD on a pre-gate buffer that does not wait}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    %u = memref.cast %ib : memref<4xi32> to memref<*xi32>
    %r = memref.rank %u : memref<*xi32>
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// proved_objfifo_select_call (MatMul's shape after dynamic objectFifo lowering): a non-gating producer acquire, an
// scf.index_switch selecting between %ob and %ob2, a collapse_shape of the selection, and an external call on it,
// then the gate. Both buffers are guarded (each read only by an MM2S BD that waits on %ocons).
// CHECK-LABEL: @proved_objfifo_select_call
// CHECK: aie.core(%[[T:.*]]) {
// CHECK: } {ctrl_pkt_core_gated}
aie.device(npu2) @proved_objfifo_select_call {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  func.func private @k(memref<?xi32>)
  %ob2 = aie.buffer(%t) : memref<4xi32>
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      %c0_i32 = arith.constant 0 : i32
      %s = arith.index_cast %c0_i32 : i32 to index
      %b = scf.index_switch %s -> memref<4xi32>
      case 0 {
        scf.yield %ob : memref<4xi32>
      }
      case 1 {
        scf.yield %ob2 : memref<4xi32>
      }
      default {
        scf.yield %ob : memref<4xi32>
      }
      %f = memref.cast %b : memref<4xi32> to memref<?xi32>
      func.call @k(%f) : (memref<?xi32>) -> ()
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 2 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb5
  ^bb5:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob2 : memref<4xi32> offset = 0 len = 4) {bd_id = 2 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_select_unguarded_branch: as proved_objfifo_select_call, but one case yields the input buffer %ib.
// CHECK-LABEL: @unproved_select_unguarded_branch
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_select_unguarded_branch {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  func.func private @k(memref<?xi32>)
  // expected-remark @below {{core (0, 2) not proved gated: a BD on a pre-gate buffer that does not wait}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      %c0_i32 = arith.constant 0 : i32
      %s = arith.index_cast %c0_i32 : i32 to index
      %b = scf.index_switch %s -> memref<4xi32>
      case 0 {
        scf.yield %ob : memref<4xi32>
      }
      case 1 {
        scf.yield %ib : memref<4xi32>
      }
      default {
        scf.yield %ob : memref<4xi32>
      }
      %f = memref.cast %b : memref<4xi32> to memref<?xi32>
      func.call @k(%f) : (memref<?xi32>) -> ()
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_guard_lock_released_elsewhere: a store to %ob before the gate, but a second core on (0, 3) also releases
// %ocons, so %ob's MM2S BD can run before this core passes its gate.
// CHECK-LABEL: @unproved_guard_lock_released_elsewhere
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_guard_lock_released_elsewhere {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  %t3 = aie.tile(0, 3)
  // expected-remark @below {{core (0, 3) not proved gated: a release before the gating acquire}}
  %core3 = aie.core(%t3) {
    %c1_i32 = arith.constant 1 : i32
    aie.use_lock(%ocons, Release, %c1_i32)
    aie.end
  }
  // expected-remark @below {{core (0, 2) not proved gated: a BD on a pre-gate buffer whose lock another agent releases}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_guard_lock_host_set: a store to %ob before the gate, and the runtime sequence sets %ocons.
// CHECK-LABEL: @unproved_guard_lock_host_set
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_guard_lock_host_set {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  aie.runtime_sequence() {
    aiex.set_lock(%ocons, 1)
  }
  // expected-remark @below {{core (0, 2) not proved gated: a BD on a pre-gate buffer that does not wait}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_call_core_sends: an external call on the guarded %ob, but the core's port 0 is a flow source: a kernel
// could send through it.
// CHECK-LABEL: @unproved_call_core_sends
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_call_core_sends {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  func.func private @k(memref<4xi32>)
  aie.flow(%t, Core : 0, %mt, DMA : 1)
  // expected-remark @below {{core (0, 2) not proved gated: a call before the gating acquire on a core that sends on a stream or cascade}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      func.call @k(%ob) : (memref<4xi32>) -> ()
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_call_with_body: the called function has a body in the module.
// CHECK-LABEL: @unproved_call_with_body
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_call_with_body {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  func.func private @k(%m: memref<4xi32>) {
    return
  }
  // expected-remark @below {{core (0, 2) not proved gated: a call to a function with a body before the gating acquire}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      func.call @k(%ob) : (memref<4xi32>) -> ()
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_lock_in_region: an scf.if before the gate holds a release.
// CHECK-LABEL: @unproved_lock_in_region
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_lock_in_region {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{core (0, 2) not proved gated: a lock op inside a region before the gating acquire}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      %true = arith.constant true
      scf.if %true {
        aie.use_lock(%ocons, Release, %c1_i32)
      }
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_foreign_core_reach: a store to the guarded %ob before the gate, but another configuration in the module
// has a core on (0, 3) that names a buffer on (0, 2): nothing orders it against this core's start.
// CHECK-LABEL: @unproved_foreign_core_reach
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @foreign_reach_other {
  %t = aie.tile(0, 2)
  %t3 = aie.tile(0, 3)
  %fb = aie.buffer(%t) : memref<4xi32>
  // expected-remark @below {{core (0, 3) not proved gated: an access to another tile's buffer before the gating acquire}}
  %core3 = aie.core(%t3) {
    %c0 = arith.constant 0 : index
    %v = arith.constant 5 : i32
    memref.store %v, %fb[%c0] : memref<4xi32>
    aie.end
  }
}
aie.device(npu2) @unproved_foreign_core_reach {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  // expected-remark @below {{core (0, 2) not proved gated: a core of another configuration reaches the tile's memory}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_guard_buffer_other_core: a store to %ob before the gate, and a second core on (0, 3) of the same device
// also stores to %ob.
// CHECK-LABEL: @unproved_guard_buffer_other_core
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_guard_buffer_other_core {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  %t3 = aie.tile(0, 3)
  // expected-remark @below {{core (0, 3) not proved gated: an access to another tile's buffer before the gating acquire}}
  %core3 = aie.core(%t3) {
    %c0 = arith.constant 0 : index
    %v = arith.constant 5 : i32
    memref.store %v, %ob[%c0] : memref<4xi32>
    aie.end
  }
  // expected-remark @below {{core (0, 2) not proved gated: a pre-gate buffer also used by memref.store}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}

// -----

// unproved_scratchpad_param_sync: the runtime sequence syncs a scratchpad parameter into a buffer on the core's tile
// (Llama's Softmax shape); the host writes are not ordered after the configuration.
// CHECK-LABEL: @unproved_scratchpad_param_sync
// CHECK-NOT: ctrl_pkt_core_gated
aie.device(npu2) @unproved_scratchpad_param_sync {
  %shim = aie.tile(0, 0)
  %mt = aie.tile(0, 1)
  %t = aie.tile(0, 2)
  %mb = aie.buffer(%mt) : memref<16xi32>
  %mprod = aie.lock(%mt, 0) {init = 1 : i32}
  %mcons = aie.lock(%mt, 1) {init = 0 : i32}
  %ib = aie.buffer(%t) : memref<4xi32>
  %ob = aie.buffer(%t) : memref<4xi32>
  %iprod = aie.lock(%t, 0) {init = 1 : i32}
  %icons = aie.lock(%t, 1) {init = 0 : i32}
  %oprod = aie.lock(%t, 2) {init = 1 : i32}
  %ocons = aie.lock(%t, 3) {init = 0 : i32}
  aie.flow(%shim, DMA : 1, %mt, DMA : 0)
  aie.flow(%mt, DMA : 0, %t, DMA : 0)
  aie.flow(%t, DMA : 0, %shim, DMA : 0)
  aie.shim_dma_allocation @in(%shim, MM2S, 1)
  aie.shim_dma_allocation @out(%shim, S2MM, 0)
  %p = aie.buffer(%t) {sym_name = "p"} : memref<2xi32>
  aie.runtime_sequence() {
    aiex.npu.create_scratchpad {size = 8 : ui32}
    aiex.npu.update_from_scratchpad {address = 0 : ui32, buffer = @p, state_table_idx = 1 : ui8}
  }
  // expected-remark @below {{core (0, 2) not proved gated: a host parameter sync (scratchpad), not ordered after the configuration}}
  %core = aie.core(%t) {
    %c0 = arith.constant 0 : index
    %c1 = arith.constant 1 : index
    %cmax = arith.constant 9223372036854775807 : index
    %c1_i32 = arith.constant 1 : i32
    %v = arith.constant 11 : i32
    scf.for %i = %c0 to %cmax step %c1 {
      aie.use_lock(%icons, AcquireGreaterEqual, %c1_i32)
      aie.use_lock(%oprod, AcquireGreaterEqual, %c1_i32)
      memref.store %v, %ob[%c0] : memref<4xi32>
      aie.use_lock(%iprod, Release, %c1_i32)
      aie.use_lock(%ocons, Release, %c1_i32)
    }
    aie.end
  }
  %mem = aie.mem(%t) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%iprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ib : memref<4xi32> offset = 0 len = 4) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%icons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%ocons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%ob : memref<4xi32> offset = 0 len = 4) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%oprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
  %mtdma = aie.memtile_dma(%mt) {
    %c1_i32 = arith.constant 1 : i32
    %0 = aie.dma_start(S2MM, 0, ^bb1, ^bb2)
  ^bb1:
    aie.use_lock(%mprod, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 0 : i32, next_bd_id = 0 : i32}
    aie.use_lock(%mcons, Release, %c1_i32)
    aie.next_bd ^bb1
  ^bb2:
    %1 = aie.dma_start(MM2S, 0, ^bb3, ^bb4)
  ^bb3:
    aie.use_lock(%mcons, AcquireGreaterEqual, %c1_i32)
    aie.dma_bd(%mb : memref<16xi32> offset = 0 len = 16) {bd_id = 1 : i32, next_bd_id = 1 : i32}
    aie.use_lock(%mprod, Release, %c1_i32)
    aie.next_bd ^bb3
  ^bb4:
    aie.end
  }
}
