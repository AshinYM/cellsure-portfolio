#!/usr/bin/env python3
"""OpenAPI components.schemas -> src/api/schema.ts. 실행: python3 design-fe/scripts/gen_api_types.py (PyYAML 필요)"""
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / 'docs/개발문서/05_API/cellsure-openapi.yaml'
OUT = ROOT / 'design-fe/src/api/schema.ts'
PRIMITIVES = {'string': 'string', 'integer': 'number', 'number': 'number', 'boolean': 'boolean', 'null': 'null', 'object': 'Record<string, unknown>'}


def ts(schema):
    if '$ref' in schema:
        return schema['$ref'].rsplit('/', 1)[-1]
    if 'enum' in schema:
        return ' | '.join(repr(v).replace("'", '"') if isinstance(v, str) else 'null' if v is None else str(v).lower() for v in schema['enum'])
    for key in ('oneOf', 'anyOf'):
        if key in schema:
            return ' | '.join(ts(s) for s in schema[key])
    kind = schema.get('type')
    if isinstance(kind, list):
        return ' | '.join(ts({**schema, 'type': k}) for k in kind)
    if kind == 'array':
        return f"Array<{ts(schema.get('items', {}))}>"
    if kind == 'object' and 'properties' in schema:
        required = schema.get('required', [])
        fields = [f"{name}{'' if name in required else '?'}: {ts(sub)}" for name, sub in schema['properties'].items()]
        return '{ ' + '; '.join(fields) + ' }'
    if schema.get('format') == 'binary':
        return 'Blob'
    return PRIMITIVES.get(kind, 'unknown')


def main():
    schemas = yaml.safe_load(SPEC.read_text(encoding='utf-8'))['components']['schemas']
    lines = ['// 생성 파일. 직접 고치지 않는다. 원본: docs/개발문서/05_API/cellsure-openapi.yaml', '// 다시 만들기: python3 design-fe/scripts/gen_api_types.py', '']
    for name, schema in schemas.items():
        if name.isupper():  # 오류 코드 예시 스키마는 ErrorEnvelope로 충분하다
            continue
        lines.append(f'export type {name} = {ts(schema)}')
    OUT.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f'{OUT.relative_to(ROOT)}: {len(lines) - 3} types')


if __name__ == '__main__':
    main()
