// ticker: keep one CPU's predicted idle short (menu governor -> POLL/C1) with
// ~25 us sleeps and 1 ns timer slack.
#include <sys/prctl.h>
#include <time.h>
int main(void) {
  prctl(PR_SET_TIMERSLACK, 1UL, 0, 0, 0);
  struct timespec ts = {0, 25000};
  for (;;)
    clock_nanosleep(CLOCK_MONOTONIC, 0, &ts, 0);
}
