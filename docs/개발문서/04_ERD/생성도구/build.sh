#!/bin/zsh
# Rebuild CellSure_ERD_image.{svg,png} from the Mermaid block in ../CellSure_ERD.
# Needs: python3 + Pillow, Pretendard font, Google Chrome (headless screenshot).
set -euo pipefail
cd "$(dirname "$0")"
ERD_DIR=..
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
python3 verify.py "$ERD_DIR/CellSure_ERD" "$TMP/erd.svg" | tee "$TMP/verify.txt"
grep -q '^OK' "$TMP/verify.txt" || { echo 'geometry check failed; image not written' >&2; exit 1; }
read W H < <(python3 -c "import re,sys;m=re.search(r'width=\"(\d+)\" height=\"(\d+)\"',open(sys.argv[1]).read(300));print(m[1],m[2])" "$TMP/erd.svg")
printf '<html><body style="margin:0">%s</body></html>' "$(cat "$TMP/erd.svg")" > "$TMP/erd.html"
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --disable-gpu --hide-scrollbars \
  --user-data-dir="$TMP/prof" --force-device-scale-factor=1 --window-size="$W,$H" \
  --screenshot="$TMP/erd.png" "file://$TMP/erd.html" 2>/dev/null
cp "$TMP/erd.svg" "$ERD_DIR/CellSure_ERD_image.svg"
cp "$TMP/erd.png" "$ERD_DIR/CellSure_ERD_image.png"
echo "written: CellSure_ERD_image.svg, CellSure_ERD_image.png (${W}x${H})"
