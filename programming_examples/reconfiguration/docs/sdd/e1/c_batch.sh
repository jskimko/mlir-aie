#!/bin/bash
# usage: c_batch.sh pre <tag> | post <tag>. pre: validate + save the kernel-journal cursor. post: validate + the
# kernel lines after the cursor. Exit 1 if validate < 3 or (post) any new amdxdna/TDR/timeout line: stop the batch.
# TMPDIR is set by the workspace env.sh (untracked, in the workspace tmp dir).
source ${TMPDIR:?export TMPDIR=<workspace>/tmp}/env.sh >/dev/null 2>&1
ph=$1 tag=$2
xrt-smi validate > $TMPDIR/${tag}_validate_$ph.log 2>&1; v=$(grep -ac PASSED $TMPDIR/${tag}_validate_$ph.log); echo "validate $ph: $v"
if [ $ph = pre ]; then
  journalctl -k -b --no-pager -n 0 --show-cursor > $TMPDIR/${tag}_kcur.txt 2>&1
  sed -n 's/^-- cursor: //p' $TMPDIR/${tag}_kcur.txt > $TMPDIR/${tag}_kcursor; [ -s $TMPDIR/${tag}_kcursor ] || { echo "no journal cursor"; exit 1; }
  [ "$v" = 3 ] || exit 1; exit 0
fi
journalctl -k -b --no-pager --after-cursor="$(cat $TMPDIR/${tag}_kcursor)" > $TMPDIR/${tag}_kmsg_new.log 2>&1
n=$(grep -aicE 'amdxdna|tdr|timeout|timed out' $TMPDIR/${tag}_kmsg_new.log); echo "new kernel lines: $(grep -vc '^-- ' $TMPDIR/${tag}_kmsg_new.log), driver complaints: $n"
[ "$v" = 3 ] && [ "$n" = 0 ]
