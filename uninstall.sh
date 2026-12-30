#!/bin/bash
# Remove nfc-moode. System packages are kept. --purge also removes the configuration.
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
	echo "Run this script as root: sudo ./uninstall.sh" >&2
	exit 1
fi

if [[ -e /etc/systemd/system/nfc-moode.service ]]; then
	systemctl disable --now nfc-moode.service
	rm -f /etc/systemd/system/nfc-moode.service
	systemctl daemon-reload
fi
rm -f /etc/modprobe.d/nfc-moode.conf /usr/local/bin/nfc-moode
rm -rf /opt/nfc-moode

if [[ ${1:-} == --purge ]]; then
	rm -rf /etc/nfc-moode
elif [[ -d /etc/nfc-moode ]]; then
	echo "/etc/nfc-moode kept (use --purge to remove it)"
fi
echo "nfc-moode removed. Packages kept: pcscd libccid python3-venv python3-setuptools" \
	"python3-pyscard python3-requests"
