#!/bin/sh
set -e
umask 022
BASE=/mnt/us/kindleboard
APP=/var/local/mesquite/kindleboard
exec >> "$BASE/ui-update.log" 2>&1
trap 'code=$?; echo "UI_UPDATE_EXIT=$code"; sync' EXIT
date
test "$(id -u)" = 0
test -d "$APP"
cd "$BASE"
md5sum -c checksums.md5
# Stop the previous instance so Mesquite reloads the new permissions.
lipc-set-prop com.lab126.appmgrd stop app://local.kindboard.dashboard || true
BACKUP="$BASE/ui-backup-before-statusbar"
if [ ! -d "$BACKUP" ]; then
 mkdir "$BACKUP"
 cp "$APP/config.xml" "$APP/index.html" "$APP/offline.html" "$BACKUP/"
fi
for name in config.xml index.html offline.html statusbar.js awake.js; do
 cp "$BASE/$name" "$APP/$name.new"
 chmod 644 "$APP/$name.new"
 mv "$APP/$name.new" "$APP/$name"
done
rm "$BASE/ui-update.pending"
echo STATUSBAR_UI_INSTALLED
sync
