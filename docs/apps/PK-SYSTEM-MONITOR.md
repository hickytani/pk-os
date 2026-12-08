# PK System Monitor

PK System Monitor samples Linux procfs and sysfs directly. The Overview shows
CPU utilization (the first sample is labeled as measuring), memory and swap,
uptime, load averages and root filesystem usage. Processes lists PID, name,
user, state, sampled CPU, resident memory and command; it supports sorting,
filtering and a process detail view. The list refreshes every two seconds.

The process action requests graceful SIGTERM after explicit confirmation. It
only signals same-user processes, rejects PID 1 and protects core session
processes. No forced-kill escalation is implemented. Filesystem usage comes
from mounted filesystem capacity; network receive/transmit rates are sampled
from `/proc/net/dev`. Hardware lists detected CPU and DRM device identifiers.
GPU utilization is not fabricated: it is reported unavailable because this
image has no GPU usage telemetry interface.

Measurements are guest values, not host metrics. A short sampling interval can
make per-process CPU values noisy; process memory is resident pages from
procfs.
