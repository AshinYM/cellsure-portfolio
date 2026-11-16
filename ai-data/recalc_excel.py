#!/usr/bin/env python3
"""
만든 xlsx를 엑셀에서 한 번 열어 재계산하고 저장한다 (규칙 SR-S10, macOS + Microsoft Excel).

    python recalc_excel.py <폴더 또는 xlsx 파일> [...]

openpyxl이 쓴 파일은 수식의 계산 결과가 비어 있어 엑셀에서 한 번 저장해야 완성본이다. 이 도구는
1) AppleScript로 파일마다 열기 → 전체 재계산 → 저장 → 닫기를 하고
2) 엑셀이 '마지막 수정자'에 실명을 넣으므로 docProps/core.xml의 작성자·수정자를 `synthetic`으로 되돌린다(SR-S2, SR-S12).
처음 실행하면 macOS가 자동화 권한을 물을 수 있다. 재계산한 파일은 읽기만 하고 파이썬으로 다시 저장하지 않는다.
"""
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ANON = "synthetic"
TIMEOUT = 180


def _script(path):
    return f'''
tell application "Microsoft Excel"
	set display alerts to false
	open POSIX file "{path}"
	set wb to active workbook
	calculate full
	save wb
	close wb saving no
end tell
return "done"
'''


def recalc(path):
    r = subprocess.run(["osascript", "-e", _script(Path(path).resolve())], capture_output=True, text=True, timeout=TIMEOUT)
    if r.returncode != 0:
        raise RuntimeError(f"엑셀 재계산 실패 {path}: {r.stderr.strip()[:200]}")


def anonymize(path):
    """core.xml의 creator·lastModifiedBy를 되돌린다. 나머지 항목은 그대로 둔다"""
    path = Path(path)
    tmp = path.with_suffix(".tmp")
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "docProps/core.xml":
                text = data.decode("utf-8")
                for tag in ("dc:creator", "cp:lastModifiedBy"):
                    text = re.sub(rf"<{tag}>[^<]*</{tag}>", f"<{tag}>{ANON}</{tag}>", text)
                data = text.encode("utf-8")
            zout.writestr(item, data, compress_type=item.compress_type)
    tmp.replace(path)


def targets(args):
    out = []
    for a in args:
        p = Path(a)
        out += sorted(p.glob("*.xlsx")) if p.is_dir() else [p]
    return [p for p in out if not p.name.startswith("~$")]


def main(args):
    files = targets(args)
    if not files:
        raise SystemExit("대상 xlsx가 없습니다")
    t0 = time.time()
    for n, p in enumerate(files, 1):
        recalc(p)
        anonymize(p)
        print(f"[{n}/{len(files)}] {p.name} ({time.time() - t0:.0f}s)", flush=True)
    print("완료: 엑셀 재계산과 작성자 정리")


if __name__ == "__main__":
    main(sys.argv[1:])
