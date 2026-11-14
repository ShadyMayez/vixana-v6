#!/bin/bash
# Reviewer items 1 and D3: every 15 s, record cpu.stat usage_usec of every vixana-engine-* unit (engine work) and every
# vixana-cell-* scope (final-evaluation cells), plus system MemAvailable (kB) and pswpout as unit "_system".
# Output: epoch<TAB>unit<TAB>usage_usec  |  epoch<TAB>_system<TAB>memavail_kb,pswpout
B=/sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service
while true; do
  t=$(date +%s)
  {
  for d in $(find $B -maxdepth 3 -type d \( -name 'vixana-engine-*' -o -name 'vixana-cell-*' \) 2>/dev/null); do
    u=$(awk '/^usage_usec/{print $2}' $d/cpu.stat 2>/dev/null); [ -n "$u" ] && printf '%s\t%s\t%s\n' $t "$(basename $d)" $u
  done
  printf '%s\t_system\t%s,%s\n' $t "$(awk '/^MemAvailable/{print $2}' /proc/meminfo)" "$(awk '/^pswpout/{print $2}' /proc/vmstat)"
  } >> /home/shady/vixana-engine-work/activity/cpu_samples.tsv
  sleep 15
done
