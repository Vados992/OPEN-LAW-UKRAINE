#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
[ "$(id -u)" = 0 ] || { echo "Run using sudo on a dedicated Linux host."; exit 1; }
/usr/bin/python3 -c 'import sys; assert sys.version_info >= (3,10)'
for name in /opt/olu3 /etc/systemd/system/olu3.service /etc/systemd/system/olu3.timer; do
    if [ -e "$name" ]; then echo "Already exists: $name. Check before updating."; exit 1; fi
done
install -d -m 755 /opt/olu3
install -m 644 runner.py sources.py view.py modules.py /opt/olu3/
install -D -m 644 fixtures/reference.json /opt/olu3/fixtures/reference.json
install -m 644 ops/olu3.service ops/olu3.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now olu3.timer
systemctl start olu3.service
systemctl list-timers olu3.timer
