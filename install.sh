#!/bin/bash
# Install or update nfc-moode. Safe to run again.
set -euo pipefail

APP_DIR=/opt/nfc-moode
CONFIG=/etc/nfc-moode/config.toml
UNIT=/etc/systemd/system/nfc-moode.service
MODPROBE=/etc/modprobe.d/nfc-moode.conf
LEGACY_SCRIPT=/home/pi/nfc_moode.py
SOURCE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

if [[ $EUID -ne 0 ]]; then
	echo "Run this script as root: sudo ./install.sh" >&2
	exit 1
fi

echo "== System packages"
apt-get update
apt-get install -y pcscd libccid python3-venv python3-setuptools python3-pyscard python3-requests

echo "== Kernel modules"
install -D -m 0644 "$SOURCE/packaging/modprobe.conf" "$MODPROBE"
for module in pn533_usb pn533; do
	if grep -q "^$module " /proc/modules; then
		modprobe -r "$module" || echo "Could not unload $module: reboot to finish"
	fi
done

echo "== Application"
# Build in a copy: the source folder keeps no file owned by root
BUILD=$(mktemp -d)
trap 'rm -rf "$BUILD"' EXIT
cp -r "$SOURCE/pyproject.toml" "$SOURCE/README.md" "$SOURCE/LICENSE" "$SOURCE/src" "$BUILD/"
if systemctl is-active --quiet nfc-moode.service; then
	systemctl stop nfc-moode.service
fi
/usr/bin/python3 -m venv --clear --system-site-packages "$APP_DIR"
"$APP_DIR/bin/pip" install --quiet --no-index --no-build-isolation "$BUILD"
ln -sfn "$APP_DIR/bin/nfc-moode" /usr/local/bin/nfc-moode

echo "== Configuration"
if [[ -e $CONFIG ]]; then
	echo "$CONFIG kept"
else
	install -D -m 0644 "$SOURCE/packaging/config.toml" "$CONFIG"
fi

echo "== Service"
if [[ -e $LEGACY_SCRIPT ]]; then
	mv --backup=numbered "$LEGACY_SCRIPT" "$LEGACY_SCRIPT.old"
	echo "Original script kept as $LEGACY_SCRIPT.old"
fi
install -m 0644 "$SOURCE/packaging/nfc-moode.service" "$UNIT"
systemctl daemon-reload
systemctl enable --now pcscd.socket
# A pcscd started before the modules were unloaded does not see the reader
systemctl try-restart pcscd.service
systemctl enable nfc-moode.service
systemctl restart nfc-moode.service

echo "== Check"
sleep 2
nfc-moode doctor || echo "Fix the problems above, then run: sudo nfc-moode doctor"
