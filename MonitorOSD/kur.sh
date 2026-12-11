#!/usr/bin/env bash
# MonitorOSD'yi Ubuntu'ya kurar. Zip'i açtığın klasörde:  bash kur.sh
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Windows'ta düzenlenen dosyalar CRLF satır sonuyla gelebilir; bash bunu okuyamaz ("pipefail: invalid option").
grep -rlI $'\r' "$DIR" --include='*.sh' --include='*.py' --include='*.pyw' --include='*.json' 2>/dev/null \
    | while read -r f; do sed -i 's/\r$//' "$f"; done
exec bash "$DIR/linux/install.sh" "$@"
