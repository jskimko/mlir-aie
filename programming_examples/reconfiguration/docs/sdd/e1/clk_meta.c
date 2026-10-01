// Copyright (C) 2026 Advanced Micro Devices, Inc.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
// Prints the NPU's clock operating point as the amdxdna driver reports it
// (DRM_IOCTL_AMDXDNA_GET_INFO, DRM_AMDXDNA_QUERY_CLOCK_METADATA): one line,
// "<name> <MHz> <name> <MHz>" for the MP-NPU clock and the H clock, as of the
// query (an idle device reports its idle operating point). A read-only query;
// the model handoff logs it before and after every campaign. Build against the
// driver's uapi header (xrt-amdxdna ships it; it includes <libdrm/drm.h>):
//   mkdir -p inc/drm && cp
//   /usr/src/xrt-amdxdna-*/include/uapi/drm/amdxdna_accel.h inc/drm/ cc -O2
//   -Iinc -I/usr/include/drm clk_meta.c -o clk_meta && ./clk_meta [dev]
#include <drm/amdxdna_accel.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

int main(int argc, char **argv) {
  const char *dev = argc > 1 ? argv[1] : "/dev/accel/accel0";
  int fd = open(dev, O_RDWR);
  if (fd < 0) {
    perror(dev);
    return 1;
  }
  struct amdxdna_drm_query_clock_metadata m;
  memset(&m, 0, sizeof(m));
  struct amdxdna_drm_get_info info = {
      .param = DRM_AMDXDNA_QUERY_CLOCK_METADATA,
      .buffer_size = sizeof(m),
      .buffer = (uint64_t)(uintptr_t)&m,
  };
  if (ioctl(fd, DRM_IOCTL_AMDXDNA_GET_INFO, &info) != 0) {
    perror("DRM_IOCTL_AMDXDNA_GET_INFO(QUERY_CLOCK_METADATA)");
    close(fd);
    return 1;
  }
  close(fd);
  printf("%.16s %u %.16s %u\n", (const char *)m.mp_npu_clock.name,
         m.mp_npu_clock.freq_mhz, (const char *)m.h_clock.name,
         m.h_clock.freq_mhz);
  return 0;
}
