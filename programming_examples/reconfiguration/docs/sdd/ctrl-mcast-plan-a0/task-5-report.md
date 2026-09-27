# Task 5 report: floor entry (`--data-only-entries`), as amended by Ruling 10

Status: DONE (offline). Commit `63a9a624c` `aiecc: --data-only-entries -- a data-path-only clone of each reconfiguring entry (floor instrument)`.
No device runs were made. `fl_col8` is built and ready for the controller.

## Design as built (Ruling 10)

- **Pass.** `aiex-split-data-entries` (`AIESplitDataEntries`, `lib/Dialect/AIEX/Transforms/AIESplitDataEntries.cpp`), a ModuleOp pass.
  - It acts only on the device marked `aiex.entry_device`.
  - It looks at each runtime sequence that holds an `npu.load_pdi` or an `aiex.control_packet`, over the top-level ops of its entry block.
  - The preamble is the run of leading `load_pdi` ops. `cfg` is the maximal control-packet run after the preamble. `clr` is the maximal trailing control-packet run. `data` is everything between them.
  - The sequence is split only when `cfg`, `data` and `clr` are all non-empty and `data` holds no control_packet or load_pdi at any depth (walk). Otherwise `s.emitWarning()` gives: `aiex-split-data-entries: runtime sequence '<n>' is not cfg -> data -> clr (<reason>); not split`.
  - Each sibling is a full clone with the ops outside its range erased in reverse order. Signature and attributes are kept, and the siblings are placed at the end of the device.
  - The original is kept. No sibling carries the load_pdi, so aie-apply-reconfig-method ignores them and `init` is still built from `sequence`.
- **Option.** `--data-only-entries` (`tools/aiecc/CommandLineOptions.h`, `inline cl::opt<bool>` in the file's style, default false). Helper: `getSplitDataEntriesPipeline` (`IRTransforms.h`).
- **aiecc edge.** `npu_data_entries.mlir` = `npuExpanded.map(...)`, placed after expand-load-pdi + legalize + sort + dedup and self-clear, and before `ctrlpkt_to_dma.mlir`. Both consumers of the expanded module read it:
  - DMA lowering (the ctrlpkt branch and the default branch);
  - `ctrlpkt_expanded_seq_{0}.mlir`, i.e. the per-sequence ctrlpkt payloads, so the DMA offsets of `_cfg`/`_clr` and their payloads come from the same module.
  - With the option unset, `npuDataEntries` is `npuExpanded` (aiecc.cpp ~1421-1431).
- **Host.** `harness.h` has `Config::data_entry` / `--data-entry N` (default 0), next to `samples_path`. In `17/test.cpp` with `--data-entry 1`:
  - `k_cfg` resolves `main:sequence_data`.
  - `main:sequence_cfg` and `main:sequence_clr` are looked up after the timed init setup, so init time is unchanged.
  - Every pass, warmup included, dispatches `_cfg` untimed, times `_data` (stream "run"), then dispatches `_clr` untimed. Each untimed one goes through `b.require(completed, "... did not complete")`.
  - The oracle then runs exactly as on the full path. `--data-entry 0` leaves the host path unchanged.
- **Makefile (Ruling 4).**
  - `DATA ?= 0`: `DATA=1` adds `--data-only-entries` to `aiecc_flags`, which is in `elf_flags` and so in the per-ELF flags stamp. The fl_col8 stamp reads `--no-progress --ctrlpkt-multicast=column --data-only-entries --get-full-elf --reconfig-method=ctrlpkt`.
  - `DATA_ENTRY ?= $(DATA)`, run only: adds ` --data-entry N` to `run_args` only when non-zero.
- **Tools.**
  - `sbx_model.PARTS = ("_cfg","_data","_clr")` and `is_part()`; `entries()` drops parts.
  - `deliver.entry_problems` drops parts from the runtime-sequence set. Without that, fl_col8 would report ENTRY-MISMATCH, because `_cfg`/`_clr` carry payloads.
  - Test: `test_data_entries_are_not_delivery_entries` plants `_cfg`/`_data`/`_clr` copies of the first entry's payload into a `Planted` copy of `fixture("span")` and asserts `entries()` is unchanged.

## Verified facts (file:line)

- `kEntryDeviceAttr` is `xilinx::AIEX::kEntryDeviceAttr = "aiex.entry_device"`, at `include/aie/Dialect/AIEX/IR/AIEXDialect.h:80`. aiecc aliases it at `tools/aiecc/IRTransforms.h:86`. The spelling in IR, from `build_c8_column/.../npu_materialized.mlir:1319`, is `{aiex.entry_device = {reconfig_method = "ctrlpkt"}, has_ctrl_pkt_overlay = true}`.
- The `npu_materialized.mlir` edge is at `aiecc.cpp:1376-1382`. It is not the right seam: self-clear is inserted later, in `npu_expanded.mlir` (aiecc.cpp ~1414).
- **Self-clear sits at the END of each entry**, which is the blocker that caused Ruling 10.
  - `AIEExpandLoadPdi.cpp:216-321` inserts it after the last dma_wait: switch-disable (circuit ports included) plus DMA channel reset.
  - `aiecc.cpp` has `selfClear = ctrlPkt || resetFree`, and it cannot be turned off.
  - In fl_col8 `sequence` is: 1 load_pdi, 3215 control_packet (cfg), 104 data ops, 929 control_packet (clr).
- AIECtrlPacketToDma skips a sequence when it has **no control_packet ops** (`AIECtrlPacketToDma.cpp:197-200`); it never looks at load_pdi. `_data` has none, so it gets no trailing ctrl-pkt argument and no payload.
- The shim-parallel path treats the leading contiguous control-packet run as config + enable phases (`AIECtrlPacketToDma.cpp:385-470`). So `_clr` is delivered as a leading run (config-phase grouping), not as the in-place teardown phase inside `sequence`. The payload bytes and routing ids are the same; only the DMA schedule of the teardown differs.
- aie-apply-reconfig-method selects only load_pdi-carrying entries under ctrlpkt and write32 (`AIEApplyReconfigMethod.cpp:70-81`). Under **loadpdi** it takes every non-empty entry and requires exactly one load_pdi each (`:109-113`). That method has no control packets, so the split pass warns and leaves those entries unsplit; `--data-only-entries` does nothing useful under loadpdi.
- Where the ELF entry list comes from: `makeFullElfConfigJson` (`tools/aiecc/SidecarFiles.h:378-411`) writes one instance per runtime sequence of a kept device that has an insts bin. `ctrl_packet_file`/`patch_info_file` are attached only for a non-empty ctrlpkt bin (filter `fullElfCtrlpktNonEmpty`, aiecc.cpp ~1935). The JSON is joined at aiecc.cpp ~2045 (`ctrl_pkt_overlay_config.json`).
- An empty `full_elf_main_sequence_data.ctrlpkt.bin` (0 bytes) is still written to the .prj, because the map writes it before the filter. `entries()` skips it by name.

## RED / GREEN

- **Lit.** Before the build, all 3 new tests FAILED with `aie-opt: Unknown command line argument '-aiex-split-data-entries'`. After `ninja -C build install` (rc 0), all 3 PASS.
  - `split_data_entries.mlir`: siblings in order; `_cfg` = the two cfg packets and then `}`; `_data` has CHECK-NOT control_packet/load_pdi and configure/start/await/free, then `}`; `_clr` = one packet, then `}`.
  - `split_data_entries_no_marker.mlir`: no siblings.
  - `split_data_entries_interleaved.mlir`: `-verify-diagnostics` with the expected warning, and no siblings.
  - The first GREEN attempt failed on my own `CHECK-NEXT: }` (it matched the `}` of an attribute dict). It was changed to `{{^ *[}]$}}`.
- **Lit suite:** 393 = 382 PASS + 1 XFAIL + 10 UNSUPPORTED. That is baseline 390/379 plus 3 tests (Ruling 10 added the interleaved test, so it is not 392/381).
- **Tools.** RED: `Ran 54 ... FAILED (failures=1)`; entries listed the planted parts. GREEN: `Ran 54 tests ... OK` (baseline 53 + 1).
- clang-format reformatted `AIESplitDataEntries.cpp` (whitespace only). I then rebuilt the toolchain and re-ran lit (393/382), fl_col8 and all four identity builds with the final binary. Every result above is from that final binary.

## Identity (option off)

Each arm was rebuilt into `t5id_<name>` with the same make vars; the `.aiecc_*` stamp and `.genflags` were checked equal to the original first. `artifact_diff.py` result:

| build | make vars | result |
|---|---|---|
| `17/d3_g4_ps1` | COLS=8 CTRL_MCAST=span SPAN_GROUPS=0-3 | identical |
| `17/d_g0_r17_c8_column_ps1` | COLS=8 CTRL_MCAST=column | identical |
| `17/d_w2_ps0` | COLS=8 CTRL_MCAST=span SPAN_GROUPS=0-1/2-3/4-5/6-7 PARALLEL_SHIMS=0 | identical |
| `19/d3_g0_r19_span22_ps1` | NUM=2 COLS=2 CTRL_MCAST=span | identical |

- No diffs to explain. test.exe is not compared: harness.h changed, so every rung's host is rebuilt.
- The `t5id_*` dirs were removed afterwards.
- `make -n ... run` was run for 5 configs with DATA unset (the 3 rung 17 arms above, d3_g4 with SAMPLES, and the default `build`), each against the HEAD Makefile (`make -f` on a temporary copy of `git show HEAD:Makefile`). All were byte-identical.

## fl_col8 offline checks

Built with `make BUILDDIR=fl_col8 COLS=8 CTRL_MCAST=column DATA=1 all` (ELF 23:56:50, after install/bin/aiecc at 23:56:38). No split warning appeared in the build log.

1. **`ctrl_pkt_overlay_config.json`** instances:
   - `init` [TXN]
   - `sequence` [TXN, ctrl_packet_file, patch_info_file]
   - `sequence_cfg` [TXN, ctrl_packet_file, patch_info_file]
   - `sequence_data` [TXN only, **no ctrl_packet_file**]
   - `sequence_clr` [TXN, ctrl_packet_file, patch_info_file]
   - The kernel `main` has 4 arguments.
2. **`sbx_model.entries` = `['sequence']`.**
3. **deliver.py on fl_col8:** `PASS (0 problems)`, with no ENTRY-MISMATCH. The reference `d_g0_r17_c8_column_ps1` also gives PASS.
4. **Partition check** (`/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp/t5b/partition_check.py <prj>`):
   ```
   sequence: 4249 ops (1 leading load_pdi); parts cfg=3215 + data=104 + clr=929 = 4248
   sequence_cfg ++ sequence_data ++ sequence_clr == sequence[1:] op for op
   sequence_cfg op kinds ['aiex.control_packet']; sequence_clr op kinds ['aiex.control_packet']
   npu_data_entries.mlir: sequence_data control_packet=0 load_pdi=0
   ctrlpkt_to_dma.mlir: sequence_data control_packet=0 load_pdi=0
   ctrlpkt_npu_lowered.mlir: sequence_data control_packet=0 load_pdi=0
   npu_lowered.mlir: sequence_data control_packet=0 load_pdi=0
   PASS
   ```
   - The comparison is on full op text including locs, with SSA ids renumbered by first appearance, and it also checks the signatures.
   - Mutation check: deleting one clr control packet from a copy makes the script report `FAIL`.
5. **Dry-run test.exe lines** (`make -n BUILDDIR=fl_col8 COLS=8 CTRL_MCAST=column DATA=1 DATA_ENTRY=<d> run`):
   - DATA_ENTRY=0: `cd fl_col8 && ./test.exe 1 --tag "_ctrlpkt" --cols 8 --warmup 1 --iters 6 --timeout 60000`, with the same padding as today.
   - DATA_ENTRY=1, or DATA_ENTRY left unset: `... --timeout 60000 --data-entry 1`.
   - A real `make ... DATA=1 DATA_ENTRY=0 all` right after the build rebuilt nothing, so both arms share one ELF.
   - `strings test.exe` contains `main:sequence_clr`.

## Files

- New:
  - `lib/Dialect/AIEX/Transforms/AIESplitDataEntries.cpp`
  - `test/dialect/AIEX/split_data_entries{,_no_marker,_interleaved}.mlir`
- Modified:
  - `include/aie/Dialect/AIEX/Transforms/AIEXPasses.{td,h}`
  - `lib/Dialect/AIEX/Transforms/CMakeLists.txt`
  - `tools/aiecc/{CommandLineOptions.h,IRTransforms.h,aiecc.cpp}`
  - `programming_examples/reconfiguration/{17-whole-array-matmul/{Makefile,test.cpp},common/harness.h,19-ctrl-multicast-bench/tools/{sbx_model.py,deliver.py,test_tools.py}}`
- Only these 16 files were staged, by path. No rung 20 or amd-npu files were touched.
- The pre-push hooks (clang-format, clang-tidy, black, REUSE, copyright) were clean before the commit.
- Scratch: `tmp/t5b/` (build logs, `partition_check.py`).

## Self-review / concerns

1. **Commit subject.** It is the brief's exact subject, which says "clone". The code is a three-way partition (Ruling 10), so the subject is now slightly inaccurate. I kept it because the rule requires the exact subject; amend it if you prefer.
2. **`_clr` delivery schedule.** In `sequence` the teardown is an in-place trailing phase. In `_clr` it is a leading run (AIECtrlPacketToDma.cpp:385-470), with the same bytes and routing but its own DMA chain structure. Each `_cfg`/`_clr` dispatch also pays its own dispatch overhead. Neither is timed, but `_data` time plus the untimed parts will not sum to the full-path latency.
3. **Untested on device.** The premise that config state persists across dispatch boundaries between `_cfg` and `_data` is unverified. Cores are enabled at the end of `_cfg` and wait on locks until `_data` runs, and `_clr` then tears down as `sequence` does. Watch the first data-arm pass: a hang means the timeout path, and `_cfg`/`_clr` failures are reported through `b.require`.
4. **Name-based skip.** `sbx_model.is_part`/deliver skip any entry named `*_cfg`/`*_data`/`*_clr`. A design entry that really has such a name would be hidden from the delivery tools.
5. **`--data-only-entries` under loadpdi/write32.** Under loadpdi the entries carry no control packets, so the pass warns "no leading control-packet run" and does not split. Under write32 it would also warn, since the teardown is direct writes, not control packets. The option only works under ctrlpkt.
6. **Leftover data file.** `full_elf_main_sequence_data.ctrlpkt.bin` is a 0-byte file on disk (existing aiecc map-then-filter behaviour); it is not referenced by the JSON.

## Fix round 1

Fix commit: `661657b7f` `aiecc: --data-only-entries partitions each reconfiguring entry into _cfg/_data/_clr; _data takes no register writes`.
It sits on top of the other implementer's commit `3463dbb66`. Nothing was amended or rebased.

1. **Accurate description.** The fix commit's subject describes the partition, which corrects `63a9a624c`'s "clone" wording.
2. **Register writes in `_data`.**
   - `findParts` now also rejects `npu.write32`, `npu.blockwrite` and `npu.maskwrite32`, at any depth, inside the data part. In that case it warns "a control_packet, load_pdi or register write inside the data path" and does not split.
   - The file header and the TableGen description list these ops.
   - `emitPart` has a comment saying it assumes the kept ops take no SSA operand defined by an op of another part.
   - The interleaved test's expected warning text was updated to match.
   - New lit case `test/dialect/AIEX/split_data_entries_write32.mlir`: an `npu.write32` sits between the config packets and the first DMA op, and the test expects no split plus the warning.
   - That case failed against the old binary: it split and gave no warning.
3. **Rebuild.** Before installing, I waited until `pgrep -x aiecc` found nothing. My first poll used `pgrep -f`, which matched its own shell and never ended; I stopped it. `ninja -C build install` returned rc 0 at 00:17:38 to 00:18:11.
   - Lit suite: **394 = 383 PASS** + 1 XFAIL + 10 UNSUPPORTED.
4. **fl_col8 rebuilt** with DATA=1. The ELF is from 00:18:30, after install/bin/aiecc at 00:18:10. No split warning. Everything matches the first round:
   - `partition_check.py`: PASS (cfg=3215 + data=104 + clr=929 = sequence[1:] op for op; `_data` has 0 control packets and 0 load_pdi at every stage);
   - the JSON instances match (sequence_data has only TXN_ctrl_code_file);
   - `entries()` = `['sequence']`;
   - deliver.py gives `PASS (0 problems)`.
5. **Identity.** `17/d3_g4_ps1` was rebuilt into `t5id_d3_g4_ps1` with DATA unset. The stamps are equal and `artifact_diff.py` reports identical. The dir was then removed.

New concern: a design whose runtime sequence has explicit `npu.write32` / `blockwrite` / `maskwrite32` in its data path is now warned about and left unsplit, rather than split. That is by design, but it means such designs get no floor entry.
