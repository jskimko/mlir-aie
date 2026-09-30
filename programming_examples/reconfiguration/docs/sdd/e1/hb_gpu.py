#!/usr/bin/env python3
# Copyright (C) 2026 Advanced Micro Devices, Inc.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
"""E1 C7a escalation: the GPU streaming co-runner (the SoC's integrated GPU, RADV GFX1151). Back-to-back vkCmdCopyBuffer between two
512 MiB device buffers (ctypes over libvulkan.so.1, no shader, no headers needed; ROCm 5.7 here cannot see this GPU).
usage: hb_gpu.py <duration_s> [logfile] [buf_MiB=512] [copies_per_submit=8]. Every ~2 s appends
  <epoch_s> level=g gpu copy=<MB/s> readwrite=<MB/s>
to logfile (stdout if none). One host thread; run it under taskset (hb_stream.sh levels g and g2 do).
"""

import ctypes as C, sys, time

vk = C.CDLL("libvulkan.so.1")
u32, u64, vp, sz = C.c_uint32, C.c_uint64, C.c_void_p, C.c_size_t


def S(name, fields):
    return type(name, (C.Structure,), {"_fields_": fields})


def chk(r, what):
    if r != 0:
        raise SystemExit(f"{what} failed: {r}")


AppInfo = S(
    "AppInfo",
    [
        ("sType", u32),
        ("pNext", vp),
        ("pAppName", C.c_char_p),
        ("appVer", u32),
        ("pEngName", C.c_char_p),
        ("engVer", u32),
        ("apiVersion", u32),
    ],
)
InstCI = S(
    "InstCI",
    [
        ("sType", u32),
        ("pNext", vp),
        ("flags", u32),
        ("pApp", C.POINTER(AppInfo)),
        ("nLayers", u32),
        ("ppLayers", vp),
        ("nExt", u32),
        ("ppExt", vp),
    ],
)
inst = vp()
app = AppInfo(0, None, b"vkcopy", 1, b"e", 1, (1 << 22) | (1 << 12))
ci = InstCI(1, None, 0, C.pointer(app), 0, None, 0, None)
chk(vk.vkCreateInstance(C.byref(ci), None, C.byref(inst)), "vkCreateInstance")
n = u32(0)
vk.vkEnumeratePhysicalDevices(inst, C.byref(n), None)
devs = (vp * n.value)()
vk.vkEnumeratePhysicalDevices(inst, C.byref(n), devs)


# VkPhysicalDeviceProperties: apiVersion u32, driverVersion u32, vendorID u32, deviceID u32, deviceType u32, name char[256], ...
class Props(C.Structure):
    _fields_ = [
        ("api", u32),
        ("drv", u32),
        ("vendor", u32),
        ("dev", u32),
        ("type", u32),
        ("name", C.c_char * 256),
        ("rest", C.c_char * 1024),
    ]


pd = None
for d in devs:
    p = Props()
    vk.vkGetPhysicalDeviceProperties(d, C.byref(p))
    print(
        "device",
        p.name.decode(),
        "vendor",
        hex(p.vendor),
        "type",
        p.type,
        file=sys.stderr,
    )
    if p.vendor == 0x1002 and pd is None:
        pd = d
if pd is None:
    raise SystemExit("no AMD vulkan device")
QF = S("QF", [("flags", u32), ("count", u32), ("tsb", u32), ("gran", u32 * 3)])
qn = u32(0)
vk.vkGetPhysicalDeviceQueueFamilyProperties(pd, C.byref(qn), None)
qs = (QF * qn.value)()
vk.vkGetPhysicalDeviceQueueFamilyProperties(pd, C.byref(qn), qs)
qfi = next(i for i, q in enumerate(qs) if q.flags & 2)  # compute
pr = C.c_float(1.0)
QCI = S(
    "QCI",
    [
        ("sType", u32),
        ("pNext", vp),
        ("flags", u32),
        ("qfi", u32),
        ("n", u32),
        ("pri", C.POINTER(C.c_float)),
    ],
)
DCI = S(
    "DCI",
    [
        ("sType", u32),
        ("pNext", vp),
        ("flags", u32),
        ("nq", u32),
        ("pq", C.POINTER(QCI)),
        ("nl", u32),
        ("ppl", vp),
        ("ne", u32),
        ("ppe", vp),
        ("pf", vp),
    ],
)
qci = QCI(2, None, 0, qfi, 1, C.pointer(pr))
dci = DCI(3, None, 0, 1, C.pointer(qci), 0, None, 0, None, None)
dev = vp()
chk(vk.vkCreateDevice(pd, C.byref(dci), None, C.byref(dev)), "vkCreateDevice")
q = vp()
vk.vkGetDeviceQueue(dev, qfi, 0, C.byref(q))
MT = S("MT", [("flags", u32), ("heap", u32)])
MH = S("MH", [("size", u64), ("flags", u32)])


class MP(C.Structure):
    _fields_ = [("nt", u32), ("types", MT * 32), ("nh", u32), ("heaps", MH * 16)]


mp = MP()
vk.vkGetPhysicalDeviceMemoryProperties(pd, C.byref(mp))
mib = int(sys.argv[3]) if len(sys.argv) > 3 else 512
SIZE = mib << 20
BCI = S(
    "BCI",
    [
        ("sType", u32),
        ("pNext", vp),
        ("flags", u32),
        ("size", u64),
        ("usage", u32),
        ("sharing", u32),
        ("nqf", u32),
        ("pqf", vp),
    ],
)
MAI = S("MAI", [("sType", u32), ("pNext", vp), ("size", u64), ("typeIndex", u32)])


class MR(C.Structure):
    _fields_ = [("size", u64), ("align", u64), ("bits", u32)]


def mkbuf():
    b = u64()
    bci = BCI(12, None, 0, SIZE, 3, 0, 0, None)  # TRANSFER_SRC|DST
    chk(vk.vkCreateBuffer(dev, C.byref(bci), None, C.byref(b)), "vkCreateBuffer")
    mr = MR()
    vk.vkGetBufferMemoryRequirements(dev, b, C.byref(mr))
    ti = next(
        i for i in range(mp.nt) if (mr.bits >> i) & 1 and mp.types[i].flags & 1
    )  # DEVICE_LOCAL
    mai = MAI(5, None, mr.size, ti)
    m = u64()
    chk(vk.vkAllocateMemory(dev, C.byref(mai), None, C.byref(m)), "vkAllocateMemory")
    chk(vk.vkBindBufferMemory(dev, b, m, 0), "vkBindBufferMemory")
    return b


a, b = mkbuf(), mkbuf()
CPCI = S("CPCI", [("sType", u32), ("pNext", vp), ("flags", u32), ("qfi", u32)])
pool = u64()
chk(
    vk.vkCreateCommandPool(dev, C.byref(CPCI(39, None, 0, qfi)), None, C.byref(pool)),
    "pool",
)
CBAI = S(
    "CBAI", [("sType", u32), ("pNext", vp), ("pool", u64), ("level", u32), ("n", u32)]
)
cb = vp()
chk(
    vk.vkAllocateCommandBuffers(dev, C.byref(CBAI(40, None, pool, 0, 1)), C.byref(cb)),
    "cb",
)
CBBI = S("CBBI", [("sType", u32), ("pNext", vp), ("flags", u32), ("pInh", vp)])
chk(vk.vkBeginCommandBuffer(cb, C.byref(CBBI(42, None, 0, None))), "begin")
K = int(sys.argv[4]) if len(sys.argv) > 4 else 8
Reg = S("Reg", [("src", u64), ("dst", u64), ("size", u64)])
reg = Reg(0, 0, SIZE)
for i in range(K):
    s, d = (a, b) if i % 2 == 0 else (b, a)
    vk.vkCmdCopyBuffer(cb, s, d, 1, C.byref(reg))
    # barrier so copies serialize (transfer write -> transfer read)
MB = S("MB", [("sType", u32), ("pNext", vp), ("src", u32), ("dst", u32)])
chk(vk.vkEndCommandBuffer(cb), "end")
SI = S(
    "SI",
    [
        ("sType", u32),
        ("pNext", vp),
        ("nw", u32),
        ("pw", vp),
        ("pm", vp),
        ("nc", u32),
        ("pc", C.POINTER(vp)),
        ("ns", u32),
        ("ps", vp),
    ],
)
cbp = C.pointer(cb)
si = SI(4, None, 0, None, None, 1, cbp, 0, None)
FCI = S("FCI", [("sType", u32), ("pNext", vp), ("flags", u32)])
fence = u64()
chk(vk.vkCreateFence(dev, C.byref(FCI(8, None, 0)), None, C.byref(fence)), "fence")
dur = float(sys.argv[1])
logf = sys.argv[2] if len(sys.argv) > 2 else None
t0 = tw = time.time()
tot = wtot = 0
subs = 0


def emit(line):
    if logf:
        with open(logf, "a") as f:
            f.write(line + "\n")
    else:
        print(line, flush=True)


while time.time() - t0 < dur:
    chk(vk.vkQueueSubmit(q, 1, C.byref(si), fence), "submit")
    chk(vk.vkWaitForFences(dev, 1, C.byref(fence), 1, u64(2 << 60)), "wait")
    vk.vkResetFences(dev, 1, C.byref(fence))
    tot += K * SIZE
    wtot += K * SIZE
    subs += 1
    now = time.time()
    if now - tw >= 2.0:
        emit(
            f"{int(now)} level=g gpu copy={wtot/(now-tw)/1e6:.1f} readwrite={2*wtot/(now-tw)/1e6:.1f}"
        )
        tw = now
        wtot = 0
dt = time.time() - t0
emit(
    f"{int(time.time())} level=g gpu SUMMARY submits={subs} secs={dt:.2f} copy_median_MBps={tot/dt/1e6:.1f}"
)
