"""Dormant, Stage-2-only engineering resource profile.

These values do not grant physical fitting or genuine token authority.  D1/D2/D3
limits remain in trial_authority and cgroup_executor's legacy branch.
"""

STAGE2_STEP_ID = "VIXANA_V6_STAGE2_NATIVE_SCIENTIFIC_QUALIFICATION1"
STAGE2_WORKER_MEMORY_BYTES = 768 * 1024 * 1024
STAGE2_AGGREGATE_MEMORY_BYTES = 1024 * 1024 * 1024
STAGE2_FOLD_DEADLINE_SECONDS = 60.0
STAGE2_TOTAL_DEADLINE_SECONDS = 210.0
STAGE2_TASKS_MAX = 16
STAGE2_THREAD_LIMIT = 1
STAGE2_CPU_QUOTA = "100%"
STAGE2_SWAP_MAX_BYTES = 0
# Prospective first-fold stop thresholds reserve 20% below the hard limits.
# Dormant proposal only: Science and owner must accept these exact values
# before any physical activation. A failed fold spends its issue slot.
STAGE2_FIRST_FOLD_WORKER_STOP_BYTES = STAGE2_WORKER_MEMORY_BYTES * 4 // 5
STAGE2_FIRST_FOLD_AGGREGATE_STOP_BYTES = STAGE2_AGGREGATE_MEMORY_BYTES * 4 // 5
STAGE2_FIRST_FOLD_WALL_STOP_SECONDS = STAGE2_FOLD_DEADLINE_SECONDS * 4 / 5
