#!/bin/sh
set -e
umask 022
BASE=/mnt/us/kindleboard
APP=/var/local/mesquite/kindleboard
exec >> "$BASE/setup.log" 2>&1
trap 'code=$?; echo "SETUP_EXIT=$code"; sync' EXIT
echo BEGIN_SETUP
date
test "$(id -u)" = 0
test -x /usr/bin/mesquite
cd "$BASE"
md5sum -c checksums.md5
# Reload the client even when reinstalling on an existing device.
lipc-set-prop com.lab126.appmgrd stop app://local.kindboard.dashboard || true
mkdir -p "$APP"
if [ ! -f "$BASE/appreg-before-board.sql" ]; then
 sqlite3 /var/local/appreg.db .dump > "$BASE/appreg-before-board.sql"
fi
cp "$BASE/config.xml" "$BASE/index.html" "$BASE/offline.html" "$BASE/statusbar.js" "$BASE/awake.js" "$APP/"
chmod 755 "$APP"
chmod 644 "$APP/"*.html "$APP/config.xml" "$APP/statusbar.js" "$APP/awake.js"
sqlite3 /var/local/appreg.db <<'SQL'
BEGIN IMMEDIATE;
INSERT OR IGNORE INTO interfaces(interface) VALUES('application');
INSERT OR IGNORE INTO handlerIds(handlerId) VALUES('local.kindboard.dashboard');
INSERT OR REPLACE INTO properties(handlerId,name,value) VALUES('local.kindboard.dashboard','lipcId','local.kindboard.dashboard');
INSERT OR REPLACE INTO properties(handlerId,name,value) VALUES('local.kindboard.dashboard','command','/usr/bin/mesquite -l local.kindboard.dashboard -c file:///var/local/mesquite/kindleboard/');
INSERT OR REPLACE INTO properties(handlerId,name,value) VALUES('local.kindboard.dashboard','supportedOrientation','U');
COMMIT;
SQL
sqlite3 /var/local/appreg.db "SELECT name,value FROM properties WHERE handlerId='local.kindboard.dashboard';"
cp "$BASE/launch.sh" /mnt/us/documents/今日看板.sh
chmod 755 /mnt/us/documents/今日看板.sh
# Keep the previous book entrances as recoverable files, outside the library.
mkdir -p "$BASE/old-entrances"
for old in Today-Board.mobi Device-Check.mobi; do
 if [ -f "/mnt/us/documents/$old" ]; then mv "/mnt/us/documents/$old" "$BASE/old-entrances/$old"; fi
done
echo APP_REGISTERED
# The installer is a one-time library entry. Keep only the daily launcher.
rm -f /mnt/us/documents/安装今日看板.sh
sync
