#!/bin/bash
T=/home/kimko/aie2p-gmk/ctrl-pkt-reconf-bcast-0/tmp
R=$T/e1/c4; D=$T/e1/c4_do
( AIECC_EXTRA_FLAGS="" bash $T/x8_build.sh $R expand c4_expand
  AIECC_EXTRA_FLAGS="" bash $T/x8_build.sh $R write32 c4_write32
  AIECC_EXTRA_FLAGS="--ctrlpkt-merge-enable" bash $T/x8_build.sh $R ctrlpkt_parallel c4_ctrlpkt_parallel
  AIECC_EXTRA_FLAGS="" bash $T/x8_build.sh $R inband3332 c4_inband3332
  AIECC_EXTRA_FLAGS="--ctrlpkt-merge-enable" bash $T/x8_build.sh $R ctrlpkt_parallel_column c4_ctrlpkt_parallel_column ) &
( AIECC_EXTRA_FLAGS="--data-only-entries" bash $T/x8_build.sh $D write32 c4do_write32
  AIECC_EXTRA_FLAGS="--ctrlpkt-merge-enable --data-only-entries" bash $T/x8_build.sh $D ctrlpkt_parallel c4do_ctrlpkt_parallel
  AIECC_EXTRA_FLAGS="--ctrlpkt-merge-enable --data-only-entries" bash $T/x8_build.sh $D ctrlpkt_parallel_column c4do_ctrlpkt_parallel_column ) &
wait
echo ALLDONE3
