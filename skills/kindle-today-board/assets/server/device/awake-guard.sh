#!/bin/sh
PATH=/usr/sbin:/usr/bin:/sbin:/bin:$PATH
export PATH
trap '' HUP
BASE=${KINDLE_BOARD_DIR:-/mnt/us/kindleboard}
LOCK=${KINDLE_BOARD_LOCK:-/tmp/kindleboard-awake.lock}
# A previous guard may still be releasing its lock during a relaunch.
lock_wait=0
while ! mkdir "$LOCK" 2>/dev/null; do
 if [ -f "$LOCK/pid" ]; then
  old=$(cat "$LOCK/pid")
  case "$old" in ''|*[!0-9]*) old='';; esac
  if [ -n "$old" ] && ! kill -0 "$old" 2>/dev/null; then
   rm -f "$LOCK/pid"
   rmdir "$LOCK" 2>/dev/null || exit 1
   continue
  fi
 fi
 lock_wait=$((lock_wait + 1))
 if [ "$lock_wait" -ge 10 ]; then exit 0; fi
 sleep 1
done
echo $$ > "$LOCK/pid"
exec >> "$BASE/awake-native.log" 2>&1
changed=0
previous=''
cleanup() {
 if [ "$changed" = 1 ]; then
  current=$(lipc-get-prop com.lab126.powerd preventScreenSaver)
  if [ "$current" = 1 ]; then
   lipc-set-prop -i com.lab126.powerd preventScreenSaver "$previous"
  fi
  echo "RESTORED=$(lipc-get-prop com.lab126.powerd preventScreenSaver) EXPECTED=$previous"
 fi
 rm -f "$LOCK/pid"
 rmdir "$LOCK" 2>/dev/null
 sync
}
trap cleanup EXIT
trap 'exit 0' TERM INT
echo NATIVE_GUARD_BEGIN
date
previous=$(lipc-get-prop com.lab126.powerd preventScreenSaver) || exit 1
case "$previous" in 0|1) ;; *) echo INVALID_INITIAL_STATE; exit 1;; esac
echo "PREVIOUS=$previous"
started=0
attempts=0
errors=0
ticks=0
launcher_ticks=0
while :; do
 app=$(lipc-get-prop com.lab126.appmgrd activeApp)
 result=$?
 if [ "$result" -ne 0 ] || [ -z "$app" ]; then
  errors=$((errors + 1))
  if [ "$errors" -ge 3 ]; then echo APP_QUERY_FAILED; exit 1; fi
 else
  errors=0
  if [ "$app" = local.kindboard.dashboard ]; then
   if [ "$launcher_ticks" -gt 0 ]; then echo DASHBOARD_RESUMED; date; fi
   launcher_ticks=0
   started=1
   current=$(lipc-get-prop com.lab126.powerd preventScreenSaver) || exit 1
   if [ "$current" != 1 ]; then
    changed=1
    lipc-set-prop -i com.lab126.powerd preventScreenSaver 1 || exit 1
    current=$(lipc-get-prop com.lab126.powerd preventScreenSaver) || exit 1
    echo "WRITE_READBACK=$current"
    if [ "$current" != 1 ]; then echo ENABLE_FAILED; exit 1; fi
   fi
   if [ "$ticks" = 0 ]; then
    echo "AWAKE_CONFIRMED app=$app value=$current"
    date
    sync
   fi
   ticks=$(((ticks + 1) % 12))
  elif [ "$started" = 1 ] && [ "$app" = tech.hackerdude.shell_integration.launcher ]; then
   launcher_ticks=$((launcher_ticks + 1))
   if [ "$launcher_ticks" = 1 ]; then echo LAUNCHER_TRANSITION; date; fi
   if [ "$launcher_ticks" -ge 6 ]; then echo LAUNCHER_TIMEOUT; exit 0; fi
  elif [ "$started" = 1 ]; then
   echo "LEFT_DASHBOARD app=$app"
   date
   exit 0
  else
   attempts=$((attempts + 1))
   if [ "$attempts" -ge 6 ]; then echo APP_START_TIMEOUT; exit 1; fi
  fi
 fi
 sleep 5
done
