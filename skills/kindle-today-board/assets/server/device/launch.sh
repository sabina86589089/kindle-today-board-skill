#!/bin/sh
# 今日看板：直接启动网页应用，不经过书籍链接。
exec >> /mnt/us/kindleboard/launch.log 2>&1
date
id
if [ -f /mnt/us/kindleboard/ui-update.pending ]; then
 sh /mnt/us/kindleboard/update-ui.sh || exit 1
fi
lipc-set-prop com.lab126.appmgrd start app://local.kindboard.dashboard
result=$?
echo "LAUNCH_REQUEST_EXIT=$result"
if [ "$result" = 0 ]; then
 sh /mnt/us/kindleboard/awake-guard.sh </dev/null >/dev/null 2>&1 &
fi
exit "$result"
