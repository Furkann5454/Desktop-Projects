#!/usr/bin/env bash
# Installs MonitorOSD on Ubuntu. In the MonitorOSD folder:  bash install.sh
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Files edited on Windows may have CRLF line endings; bash cannot read those ("pipefail: invalid option").
grep -rlI $'\r' "$DIR" --include='*.sh' --include='*.py' --include='*.pyw' --include='*.json' 2>/dev/null \
    | while read -r f; do sed -i 's/\r$//' "$f"; done
exec bash "$DIR/linux/install.sh" "$@"
