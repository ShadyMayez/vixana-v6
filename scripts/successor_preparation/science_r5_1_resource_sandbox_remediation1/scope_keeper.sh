#!/usr/bin/sh
# Keep this transient scope alive until the supervisor samples memory.events.
# Only the supervisor supplies the fixed probe worker argv; no user command text.
"$@"
status=$?
printf '{"event":"WORKER_EXIT","code":%s}\n' "$status"
IFS= read -r release || exit 125
[ "$release" = RELEASE ] || exit 125
exit "$status"
