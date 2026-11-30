"""Generate invented Attachment 1 workbooks without opening any source workbook."""
from pathlib import Path
from random import Random
from sys import argv
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

MAIN = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
OFFICE = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG = 'http://schemas.openxmlformats.org/package/2006/relationships'
TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.'
STYLES = 57_019
ROWS = 172
PADDING_PART = 'qa/padding.bin'
LIBRARY = (
    '답안지_IFRS15後', 'OpEx_세부_IFRS15後', '매출_세부_IFRS15後',
    '조직코드', '예산코드', 'QA 보조 시트',
)


def column(index):
    name = ''
    while index:
        index, remainder = divmod(index - 1, 26)
        name = chr(ord('A') + remainder) + name
    return name


def sheet(rows):
    def cell(row, col, value):
        ref = f'{column(col)}{row}'
        if isinstance(value, str):
            return f'<c r="{ref}" t="inlineStr"><is><t>{escape(value)}</t></is></c>'
        return f'<c r="{ref}"><v>{value}</v></c>'

    data = ''.join(f'<row r="{row}">' + ''.join(cell(row, col, value) for col, value in sorted(values.items())) + '</row>'
                   for row, values in sorted(rows.items()))
    return f'<worksheet xmlns="{MAIN}"><sheetData>{data}</sheetData></worksheet>'


def auxiliary_sheet():
    rng = Random(148)
    refs = [column(i) for i in range(1, 89)]
    rows = []
    for row in range(1, 2201):
        values = ''.join(f'<c r="{col}{row}"><v>{rng.randrange(100_000, 999_999)}</v></c>' for col in refs)
        rows.append(f'<row r="{row}">{values}</row>')
    return f'<worksheet xmlns="{MAIN}"><sheetData>{"".join(rows)}</sheetData></worksheet>'


def styles(count):
    rng = Random(57_019)
    xf = ''.join('<xf numFmtId="0" fontId="0" fillId="0" borderId="0" applyAlignment="1">'
                 f'<alignment horizontal="left" vertical="bottom" indent="{rng.randrange(16)}" '
                 f'textRotation="{rng.randrange(90)}"/></xf>' for _ in range(count))
    names = ''.join(f'<cellStyle name="QA Generated {i:05d}" xfId="{i}"/>' for i in range(1, count))
    return (f'<styleSheet xmlns="{MAIN}"><fonts count="1"><font><sz val="11"/>'
            '<name val="Arial"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill>'
            '<fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/>'
            f'</borders><cellStyleXfs count="{count}">{xf}</cellStyleXfs>'
            '<cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs>'
            f'<cellStyles count="{count}"><cellStyle name="Normal" xfId="0" builtinId="0"/>{names}</cellStyles></styleSheet>')


def generate(path, row_count, style_count, auxiliary, outside=False):
    answer = {5: {}, 6: {}, 8: {}}
    for month in range(1, 13):
        col = month + 9
        answer[5][col] = '2026년'
        answer[6][col] = '실적' if month == 1 else '추정'
        answer[8][col] = f'{month}월'
    opex = {4: {45: "'26년 실적"}, 5: {45: '연간 추정'}}
    opex[5].update({45 + i: f'{i}월' for i in range(1, 13)})
    if outside:
        opex[6] = {16: 148}
    sales = {3: {8: "'26년 실적"}, 4: {8: '연간 추정'}}
    sales[4].update({8 + i: f'{i}월' for i in range(1, 13)})
    for row in range(5, 5 + row_count):
        sales[row] = {1: 'QA 사업부', 2: f'QA 매출계정 {row:03d}'}
        sales[row].update({8 + i: row * 100 + i for i in range(1, 13)})
    org = {3: {1: 'ORG-C', 2: 'QA 사업부', 3: 'QA-HQ', 4: 'QA 본부', 5: 'QA-TEAM', 6: 'QA 팀'}}
    budget = {3: {1: 'QA-BUDGET', 3: 'QA 예산계정'}}
    sheets = [sheet(answer), sheet(opex), sheet(sales), sheet(org), sheet(budget)]
    if auxiliary:
        sheets.append(auxiliary_sheet())
    sheet_refs = ''.join(f'<sheet name="{name}" sheetId="{i}" r:id="rId{i}"/>'
                         for i, name in enumerate(LIBRARY[:len(sheets)], 1))
    relationships = ''.join(f'<Relationship Id="rId{i}" Type="{OFFICE}/worksheet" Target="worksheets/sheet{i}.xml"/>'
                            for i in range(1, len(sheets) + 1))
    overrides = ''.join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="{TYPE}worksheet+xml"/>'
                        for i in range(1, len(sheets) + 1))
    with ZipFile(path, 'w', compression=ZIP_DEFLATED) as file:
        file.writestr('[Content_Types].xml',
                      '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                      '<Default Extension="xml" ContentType="application/xml"/>'
                      '<Default Extension="bin" ContentType="application/octet-stream"/>'
                      f'<Override PartName="/xl/workbook.xml" ContentType="{TYPE}sheet.main+xml"/>'
                      f'<Override PartName="/xl/styles.xml" ContentType="{TYPE}styles+xml"/>{overrides}</Types>')
        file.writestr('_rels/.rels', f'<Relationships xmlns="{PKG}"><Relationship Id="rId1" '
                      f'Type="{OFFICE}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        file.writestr('xl/workbook.xml', f'<workbook xmlns="{MAIN}" xmlns:r="{OFFICE}"><sheets>{sheet_refs}</sheets></workbook>')
        file.writestr('xl/_rels/workbook.xml.rels', f'<Relationships xmlns="{PKG}">{relationships}'
                      f'<Relationship Id="rIdStyles" Type="{OFFICE}/styles" Target="styles.xml"/></Relationships>')
        file.writestr('xl/styles.xml', styles(style_count))
        for i, doc in enumerate(sheets, 1):
            file.writestr(f'xl/worksheets/sheet{i}.xml', doc)


def append_padding(path, size):
    # A declared, uncompressed ZIP part has fixed header overhead plus its payload.
    overhead = 30 + 46 + 2 * len(PADDING_PART)
    padding = size - path.stat().st_size - overhead
    if padding < 0:
        raise ValueError('workbook is already above the target size')
    with ZipFile(path, 'a') as file:
        file.writestr(PADDING_PART, bytes(padding), compress_type=ZIP_STORED)
    assert path.stat().st_size == size


def main(directory):
    directory.mkdir(parents=True, exist_ok=True)
    generate(directory / 'qa-warmup.xlsx', 1, 1, False, outside=True)
    generate(directory / 'qa-valid.xlsx', ROWS, STYLES, True)
    for name, size in [('qa-near-limit.xlsx', 20 * 2**20 - 4096), ('qa-limit.xlsx', 20 * 2**20)]:
        target = directory / name
        generate(target, ROWS, STYLES, True, outside=True)
        append_padding(target, size)
    for path in sorted(directory.glob('qa-*.xlsx')):
        with ZipFile(path) as archive:
            print(f'{path.name}: {path.stat().st_size:,} bytes, {sum(x.file_size for x in archive.infolist()):,} expanded')


if __name__ == '__main__':
    main(Path(argv[1]))
