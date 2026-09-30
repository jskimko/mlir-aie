//===- AIEPasses.h ----------------------------------------------*- C++ -*-===//
//
// Copyright (C) 2021-2022 Xilinx, Inc.
// Copyright (C) 2022-2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

#ifndef AIE_PASSES_H
#define AIE_PASSES_H

#include "aie/Dialect/AIE/IR/AIEDialect.h"
#include "aie/Dialect/AIE/Transforms/AIEPathFinder.h"
#include "aie/Dialect/AIE/Transforms/AIEPlacer.h"

#include "mlir/Dialect/LLVMIR/LLVMDialect.h"
#include "mlir/Dialect/SCF/IR/SCF.h"
#include "mlir/Pass/Pass.h"

#include "llvm/ADT/DenseMap.h"
#include "llvm/ADT/MapVector.h"
#include "llvm/ADT/SmallVector.h"

namespace xilinx::AIE {

/// Discardable attribute set by `--aie-objectfifo-lower-cores` on `scf.for`
/// loops containing ObjectFifo accesses -- the loop unroll factor (the least
/// common multiple of the depths of the objectFifos accessed within the
/// loop) consumed by the `AIEObjectFifoUnroll` pass.
inline constexpr llvm::StringLiteral kObjectFifoUnrollHintAttrName =
    "aie.unroll_hint";

/// Discardable attribute `aie-create-pathfinder-flows` sets on the
/// `aie.packet_rules` op whose slave port needs more rules than the switchbox
/// has slots, just before it fails: a dictionary {existing, needed, limit}.
inline constexpr llvm::StringLiteral kRuleOverflowAttrName =
    "aie.rule_overflow";

#define GEN_PASS_DECL
#define GEN_PASS_DEF_AIEROUTEPATHFINDERFLOWS
#include "aie/Dialect/AIE/Transforms/AIEPasses.h.inc"

std::unique_ptr<mlir::OperationPass<DeviceOp>> createAIEPlaceTilesPass();
std::unique_ptr<mlir::OperationPass<DeviceOp>>
createAIEPlaceTilesPass(const AIEPlaceTilesOptions &options);
std::unique_ptr<mlir::OperationPass<DeviceOp>>
createAIEAssignBufferAddressesPass();
std::unique_ptr<mlir::OperationPass<DeviceOp>>
createAIEAssignBufferAddressesPass(
    const AIEAssignBufferAddressesOptions &options);
std::unique_ptr<mlir::OperationPass<DeviceOp>>
createAIEAssignCoreLinkFilesPass();
std::unique_ptr<mlir::OperationPass<DeviceOp>> createAIEAssignLockIDsPass();
std::unique_ptr<mlir::OperationPass<mlir::ModuleOp>>
createAIECanonicalizeDevicePass();
std::unique_ptr<mlir::OperationPass<mlir::ModuleOp>>
createAIECoreToStandardPass();
std::unique_ptr<mlir::OperationPass<mlir::ModuleOp>>
createAIECoreToStandardPass(const AIECoreToStandardOptions &options);
std::unique_ptr<mlir::OperationPass<DeviceOp>> createAIEFindFlowsPass();
std::unique_ptr<mlir::OperationPass<DeviceOp>> createAIELocalizeLocksPass();
std::unique_ptr<mlir::OperationPass<DeviceOp>>
createAIENormalizeAddressSpacesPass();
std::unique_ptr<mlir::OperationPass<mlir::ModuleOp>> createAIERouteFlowsPass();
std::unique_ptr<mlir::OperationPass<DeviceOp>>
createAIEVectorToPointerLoopsPass();
std::unique_ptr<mlir::OperationPass<DeviceOp>>
createAIEVectorTransferLoweringPass();
std::unique_ptr<mlir::OperationPass<mlir::ModuleOp>>
createAIEHoistVectorTransferPointersPass();
std::unique_ptr<mlir::OperationPass<DeviceOp>> createAIEPathfinderPass();
std::unique_ptr<mlir::OperationPass<DeviceOp>> createAIEObjectFifoUnrollPass();
std::unique_ptr<mlir::OperationPass<DeviceOp>> createAIEObjectFifoSplitPass();
std::unique_ptr<mlir::OperationPass<DeviceOp>>
createAIEObjectFifoSplitPass(bool dmaFenceSharedMem,
                             bool warnUnfencedSharedMem);
std::unique_ptr<mlir::OperationPass<DeviceOp>> createAIEObjectFifoVerifyPass();
std::unique_ptr<mlir::OperationPass<DeviceOp>>
createAIEObjectFifoAllocatePass();
std::unique_ptr<mlir::OperationPass<DeviceOp>>
createAIEObjectFifoAllocatePass(bool packetSwitched);
std::unique_ptr<mlir::OperationPass<DeviceOp>>
createAIEObjectFifoAllocatePass(bool packetSwitched,
                                bool reserveControllerPacketIds);
std::unique_ptr<mlir::OperationPass<DeviceOp>>
createAIEObjectFifoLowerDMAsPass();
std::unique_ptr<mlir::OperationPass<DeviceOp>>
createAIEObjectFifoLowerCoresPass();
std::unique_ptr<mlir::OperationPass<DeviceOp>>
createAIEObjectFifoErasePoolsPass();
std::unique_ptr<mlir::OperationPass<mlir::ModuleOp>>
createAIEAutoPacketizeControlIngressPass();

/// One candidate of a shim column's control-trunk choice (see the pass's
/// `candidate-ranks` option): the trunk channel K and the circuit leg
/// packetized onto it ("" when the column picks no leg).
struct AutoPacketizeCandidate {
  int channel;
  std::string leg;
};
/// The ordered candidates per shim column; entry 0 is the pass's own choice.
using AutoPacketizeCandidateTable =
    llvm::MapVector<int, llvm::SmallVector<AutoPacketizeCandidate>>;

/// The auto-packetize pass with the candidate of each column chosen by
/// `ranks` (column -> rank into its candidate list; absent = 0, the pass's own
/// choice), the two D2/D3 probes, and, when `table` is non-null, the candidate
/// table of the module written to it. Byte-identical to the plain pass when
/// `ranks` is empty.
std::unique_ptr<mlir::OperationPass<mlir::ModuleOp>>
createAIEAutoPacketizeControlIngressPass(const llvm::DenseMap<int, int> &ranks,
                                         bool probeMostFanout,
                                         bool probeNoRelay,
                                         AutoPacketizeCandidateTable *table);
std::unique_ptr<mlir::OperationPass<DeviceOp>> createAIELowerCascadeFlowsPass();
std::unique_ptr<mlir::OperationPass<DeviceOp>>
createAIEAssignBufferDescriptorIDsPass();
std::unique_ptr<mlir::OperationPass<DeviceOp>>
createAIEObjectFifoLivenessPass();
std::unique_ptr<mlir::OperationPass<mlir::ModuleOp>>
createAIEGenerateColumnControlOverlayPass();
std::unique_ptr<mlir::OperationPass<mlir::ModuleOp>>
createAIEGenerateColumnControlOverlayPass(
    const AIEGenerateColumnControlOverlayOptions &options);
std::unique_ptr<mlir::OperationPass<DeviceOp>> createAIEAssignTileCtrlIDsPass();
std::unique_ptr<mlir::OperationPass<mlir::ModuleOp>>
createAIEPinControlOverlayPass();
std::unique_ptr<mlir::OperationPass<mlir::ModuleOp>>
createAIEPinControlOverlayPass(ControlOverlayPinMode pinMode);
std::unique_ptr<mlir::OperationPass<DeviceOp>> createAIETraceToConfigPass();
std::unique_ptr<mlir::OperationPass<DeviceOp>>
createAIETraceRegPackWritesPass();
std::unique_ptr<mlir::OperationPass<DeviceOp>> createAIEInsertTraceFlowsPass();

/// Generate the code for registering passes.
#define GEN_PASS_REGISTRATION
#include "aie/Dialect/AIE/Transforms/AIEPasses.h.inc"

/// Register `aie-objectFifo-stateful-transform` as a pipeline over the passes
/// that lower `aie.objectfifo`.
void registerAIEObjectFifoPipeline();

/// \brief Routes flows in a device by lowering them to stream-switch
/// configurations.
///
/// Overall flow:
/// 1. Rewrite all flows in the device into switchboxes + shim-mux.
/// 2. Run multiple passes of the rewrite pattern, rewriting stream-switch
///    configurations to routes.
/// 3. Rewrite flows to stream-switches using 'weights' from the analysis pass.
/// 4. Check that a region is legal.
/// 5. Rewrite stream-switches (within a bounding box) back to flows.
struct AIEPathfinderPass
    : impl::AIERoutePathfinderFlowsBase<AIEPathfinderPass> {

  AIEPathfinderPass() = default;

  void runOnOperation() override;
  mlir::LogicalResult runOnFlow(DeviceOp d, DynamicTileAnalysis &analyzer);
  mlir::LogicalResult runOnPacketFlow(DeviceOp d, mlir::OpBuilder &builder,
                                      DynamicTileAnalysis &analyzer);

  typedef std::pair<TileID, Port> PhysPort;

  bool findPathToDest(const SwitchSettings &settings, TileID currTile,
                      WireBundle currDestBundle, int currDestChannel,
                      TileID finalTile, WireBundle finalDestBundle,
                      int finalDestChannel);
};

} // namespace xilinx::AIE

#endif // AIE_PASSES_H
