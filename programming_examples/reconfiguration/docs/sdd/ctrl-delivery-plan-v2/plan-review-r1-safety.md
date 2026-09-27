# V2 plan review r1: adversarial safety

Plan: `programming_examples/reconfiguration/docs/ctrl-delivery-plan-v2.md`. Read against the spec's Revision 5, the
Hardware-safety gate, V2, the vault "Safety facts", and the code.

## Critical

**C1. The gate cannot see the real cross-shim race: carried teardown vs. next-entry config on data state.**
The self-clear teardown writes two things. It disables exclusively-data switch ports, with overlay ports excluded
(`AIEExpandLoadPdi.cpp:287-326`), and it resets non-shim DMA channels (`:328-335`). The register layer covers only
shim Mux/Demux, the DMA ctrl and queue registers, and switch registers (`sync_sat.py:265-275`). Its invariants are only
the overlay's control route and the control-packet hops (`:286-306`, `hops_ok`). The overlap report is host-vs-payload,
report-only (`:638-660`). So a carried teardown write can land after entry N+1's config write to the same data port or
memtile DMA channel, and N+1's data then never flows (output sync hang). That can happen whenever N+1's write comes from
a different shim queue: cross-sourced groups (`srcCol`, `AIECtrlPacketToDma.cpp:134`; `g.srcCol != g.col`), span/xcol
prefixes (`:484`), or the other queues of N+1's config epoch before the ordering sync. No rule sees it. The planned
falsifier (`test_carried_write_under_next_control_packet_red`) plants a write to a control-route master, which the real
teardown never writes, so it passes while real builds are GREEN and unsafe. The xroute and span `_ps1` arms are in the
Task 3 set.
*Fix:* add a rule `CARRIED-WAW` over **every** address (any tile type): a carried write and any N+1 payload write from
a *different* queue, or any host write, to the same (col,row,offset) before the carried push lands is RED. Add a
real-artifact planted falsifier on an xroute or span arm. As an alternative or in addition, the compiler makes a
column's teardown async only if every group in it has `srcCol == col` and no `xcolPrefix`, and the tool checks that
each torn-down tile's next config rides the same queue.

**C2. A teardown "run" is not one push per column; making "every column's chain" async drops load-bearing drains.**
The trailing loop delivers the teardown through `emitPhase` (`AIECtrlPacketToDma.cpp:919`). When the run carries an
xcol prefix, `emitPhase` emits several batches, each one push-all/await-all (`:733-826`). The drains between batches
order prefix before residual, and the packing into arbiter-disjoint batches is the deadlock-avoidance argument
(`:758-771`). A source column can also have chains in both a prefix batch and in `after`, and the T4 probe splits a
column into waves (`emitSplit`). Taken literally, Architecture 1 ("every column's chain ... no dma_await_task") removes
the inter-batch awaits: misordered writes, and possibly an arbiter cycle `wormhole.py` was never asked about. Pinning
"a chain of n BDs takes 16-n..15" per chain also gives two same-column chains the same ids. Today that fails loudly
("already in use"), but the plan budgets R for one chain per column.
*Fix:* only the final `emitOne` of the run may be async, and earlier batches keep their awaits. Or refuse async for a
teardown that carries any `xcolPrefix` or runs under the T4 probe, with a remark. Pin ids per column over the union of
that column's async chains. Add both cases to the Task 2 lit tests.

## Important

**I1. Carrying in the register layer is underspecified in ways that fail GREEN.** `chain()` sees in-flight writes only
through `_in_flight(i, window)`, which uses per-entry event indices (`sync_sat.py:422, 576`). Carried pushes must be
added to every N+1 chain's `ov` explicitly. `land()` compares `touched[k] > s0` (`:548-552`), and the carried push's
`s0` is an index in entry N. It must be treated as -inf, so that every N+1 host write counts as unordered. `late`,
`touched` and `reset_at` reset per entry. Architecture 2 says the push lands "at the carried partner's sync in the
next entry", while the token layer carries it through several entries (Review Focus 3).
*Fix:* state all three. Add tests for a carried value visible at an N+2 packet when N+1 has no push on the queue, and
for a host write in N+1 followed by a later landing that keeps both values.

**I2. `sequence()` re-walks `main:init` at the start of pass 1** (`sync_sat.py:72-76`). The pass-0 tail therefore
meets init's LOAD_PDI and is `PENDING-AT-LOADPDI` on every arm, which contradicts Task 3's expected GREEN. Otherwise
the implementer changes `sequence` silently, and that changes every arm's model. It is also undefined whether a
repeated same-PDI load (the "skip" model, a firmware no-op) triggers the rule.
*Fix:* make the harness's init placement an explicit tool input (rungs 18/20: init once, pass 1 tail =
`DISPATCH-END`). State that `PENDING-AT-LOADPDI` fires under every PDI model.

**I3. `DISPATCH-END` rests on a false premise, and every entry is its own command.** Rungs 18-20 dispatch each entry as
a separate `xrt::run` (`18-reconfig-scaling/test.cpp:255-266`). The teardown's DMA source is a per-run ctrlpkt BO from
XRT's `buffer_cache`. `~run_impl` returns it (`xdna-driver/xrt/.../xrt_kernel.cpp:2428`). The next run of the same
kernel pops it LIFO and **memcpy-refills and re-patches it** (`:1342-1358`; `xrt_module.cpp:2418-2421`) while the
previous teardown may still be reading it. It is freed outright when the pool is full (`:1361-1369`) and at kernel or
context destruction at exit. Context teardown with a live DMA is the path that preceded the 2026-09-22 TDR, and Task 4
Step 1's single-entry first run exercises exactly that path first.
*Fix:* (a) show from `*.patch_info.json` that no ctrldata patch lands in teardown bytes, so the refill is
byte-identical. (b) Add a compiled `fence` sequence (an awaited push on each teardown queue) that the harness
dispatches before exit and before any context destruction, and make `DISPATCH-END` RED unless the runlist ends with the
fence. (c) Make the first device run two entries plus the fence.

**I4. Task-queue depth is neither argued nor checked.** The shim queue depth is 4 (`aie-rt/.../xaie_dma.c:47`), and a
push into a full queue sets the overflow bit (`xaie2pgbl_params.h:10405`) and is lost, so the config never runs. Under
V2 one queue can hold an open token-less data push (llama `op0_RMSNorm`, spec token-layer text), one or two teardown
chains (C2), the next config push, and pushes carried over several entries. The spec's scope table requires a
pre-device argument.
*Fix:* a token-layer `QUEUE-DEPTH` rule (tasks not proven complete per queue > 4 is RED), or a written per-arm count.

**I5. Review Focus 4 promises RED for the Softmax RTP shape, which the tool cannot produce.** Locks and data memory are
outside `_in_domain`, and the overlap report never goes RED. So `test_carried_write_host_mmio_red` can only pass on a
switch or shim register. V2 also removes slack the spec names as protecting that race ("V2 changes entry boundaries").
*Fix:* make a carried-vs-host address overlap RED on any address, since V2 creates it (folds into C1's rule), or narrow
the Review Focus text and record it as a limit.

## Minor

**M1.** R is computed per device. If a runlist interleaves entries of different devices without a LOAD_PDI, B's
ordinary ids can hit A's reserved slots. BD-LIVE catches this only if the runlist models it. Compute R module-wide or
state the limit.

**M2.** N+1's controller-id maskwrite hits the channel ctrl register while the teardown task runs on it
(`AIEDmaToNpu.cpp:169-206`). Argue in writing that it is benign: bits 15:8 only, and the teardown issues no token. The
token correction is otherwise sound: MM2S keeps `issue_token=false` (`:498-502`).

**M3.** Data-entry split arms (`AIESplitDataEntries`, the `_clr` entry) make a whole entry one async push. Include them
explicitly or exclude them.

**M4.** The ordering sync proves read completion, not landing. V2 removes the host round trip that used to cover the
landing assumption. List this among the written assumptions.

**M5.** G1+V2: G1's merged own-column chain queues behind its column's teardown, but a cross-sourced or prefix teardown
still races the merged enables. That is covered only by C1's rule, so add one `v2g1` falsifier.

VERDICT: 2 Critical, 5 Important, 5 Minor
