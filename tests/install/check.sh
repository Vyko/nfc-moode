#!/bin/bash
# Install, update and uninstall in a throwaway Debian container, without systemd or a reader.
set -euo pipefail
if [[ ${CI:-} != true ]]; then
	echo "This changes the system: it only runs in CI" >&2
	exit 1
fi
cd "$(dirname "$0")/../.."

STUBS=$(mktemp -d)
export CALLS=$STUBS/calls.log
for name in systemctl modprobe; do
	# shellcheck disable=SC2016
	printf '#!/bin/sh\necho "%s $*" >> "$CALLS"\n' "$name" > "$STUBS/$name"
	chmod +x "$STUBS/$name"
done
export PATH=$STUBS:$PATH

mkdir -p /home/pi /etc/systemd/system
echo "original script" > /home/pi/nfc_moode.py
echo "original service" > /etc/systemd/system/nfc-moode.service

./install.sh
grep -q "original script" /home/pi/nfc_moode.py.old
[[ ! -e /home/pi/nfc_moode.py ]]
cmp packaging/nfc-moode.service /etc/systemd/system/nfc-moode.service
grep -q "systemctl restart nfc-moode.service" "$CALLS"
nfc-moode --help > /dev/null
# No pcscd runs here: with a working pyscard, the service is what is missing
nfc-moode doctor | tee "$STUBS/doctor.log" || true
grep -q "reader: PC/SC service unavailable" "$STUBS/doctor.log"

echo "# mine" >> /etc/nfc-moode/config.toml
./install.sh
grep -q "# mine" /etc/nfc-moode/config.toml

./uninstall.sh
[[ ! -e /opt/nfc-moode && ! -e /usr/local/bin/nfc-moode ]]
[[ ! -e /etc/modprobe.d/nfc-moode.conf && ! -e /etc/systemd/system/nfc-moode.service ]]
[[ -e /etc/nfc-moode/config.toml ]]
./uninstall.sh --purge
[[ ! -e /etc/nfc-moode ]]
echo "Install, update and uninstall: OK"
