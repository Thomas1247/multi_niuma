"""Build deterministic, department-only knowledge release archives."""

import argparse
import hashlib
import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = ROOT / 'skills' / 'shared-state-collaboration'
DEPARTMENTS = ('coordination', 'planning', 'hr', 'archive', 'verification',
               'engineering', 'research', 'writing')
EXCLUDED_DIRECTORIES = {'.git', '__pycache__', '.pytest_cache', '.mypy_cache',
                        '.ruff_cache', '.venv', 'venv', 'node_modules', 'dist'}
EXCLUDED_SUFFIXES = ('.pyc', '.pyo', '.db', '.db-wal', '.db-shm', '.sqlite',
                     '.sqlite-wal', '.sqlite-shm', '.sqlite3', '.sqlite3-wal',
                     '.sqlite3-shm')


def _excluded(relative):
    if any(part in EXCLUDED_DIRECTORIES for part in relative.parts):
        return True
    name = relative.name.lower()
    return (name == '.env' or name.startswith('.env.')
            or name.endswith(EXCLUDED_SUFFIXES))


def _department_payload(department, version=None):
    department_root = SKILL_ROOT / 'departments' / department
    releases = department_root / 'releases'
    if not department_root.is_dir() or department_root.is_symlink():
        raise ValueError(f'Department source directory is missing or unsafe: {department}')
    if not releases.is_dir() or releases.is_symlink():
        raise ValueError(f'Department release directory is missing: {department}')
    versions = sorted(path.name for path in releases.iterdir()
                      if path.is_dir() and not path.is_symlink())
    if version is None:
        if len(versions) != 1:
            raise ValueError(f'{department} must have exactly one release or pass --version')
        version = versions[0]
    if version not in versions or not re.fullmatch(r'(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)', version):
        raise ValueError(f'Unknown or invalid {department} package version: {version}')
    release = releases / version
    required = ('errata.json', f'releases/{version}/package.json',
                f'releases/{version}/workflow.md', f'releases/{version}/cases.md',
                f'releases/{version}/knowledge/core.json',
                f'releases/{version}/knowledge/index.json')
    for name in required:
        if not (department_root / name).is_file():
            raise ValueError(f'Required department package file is missing: {department}/{name}')
    try:
        manifest = json.loads((release / 'package.json').read_text(encoding='utf-8'))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f'Cannot read department package manifest: {department}: {error}') from error
    if (not isinstance(manifest, dict) or manifest.get('schema_version') != 1
            or manifest.get('department') != department or manifest.get('package_version') != version):
        raise ValueError(f'Department package identity does not match its directory: {department}@{version}')
    contents = {}
    for path in sorted(department_root.rglob('*')):
        relative = path.relative_to(department_root)
        if _excluded(relative):
            continue
        if path.is_symlink():
            raise ValueError(f'Department package files must not contain symbolic links: {department}/{relative}')
        in_department_addon = (
            relative.parts == ('errata.json',)
            or (len(relative.parts) >= 3 and relative.parts[:2] == ('releases', version)
                and relative.parts[2] not in {'package.json', 'knowledge'}))
        if path.is_file() and in_department_addon:
            contents[(Path('departments') / department / relative).as_posix()] = path.read_bytes()
    return version, contents


def _write_entry(archive, name, content):
    entry = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    entry.create_system = 3
    entry.external_attr = 0o100644 << 16
    entry.compress_type = zipfile.ZIP_DEFLATED
    archive.writestr(entry, content)


def _archive_bytes(department, version, contents):
    prefix = f'niuma-department-{department}-{version}/'
    manifest = ''.join(f'{hashlib.sha256(content).hexdigest()}  {name}\n'
                       for name, content in sorted(contents.items()))
    from io import BytesIO
    output = BytesIO()
    with zipfile.ZipFile(output, 'w') as archive:
        for name, content in sorted(contents.items()):
            _write_entry(archive, prefix + name, content)
        _write_entry(archive, prefix + 'MANIFEST.sha256', manifest.encode('utf-8'))
    return output.getvalue()


def package(output_dir, department=None, version=None):
    output_dir = output_dir.expanduser().resolve()
    if output_dir.exists():
        raise ValueError(f'Output directory already exists; no files were overwritten: {output_dir}')
    if SKILL_ROOT.resolve() == output_dir or SKILL_ROOT.resolve() in output_dir.parents:
        raise ValueError('Output directory must be outside the installed Skill source directory.')
    selected = (department,) if department else DEPARTMENTS
    builds = []
    for name in selected:
        package_version, contents = _department_payload(name, version)
        archive_name = f'niuma-department-{name}-{package_version}.zip'
        archive_bytes = _archive_bytes(name, package_version, contents)
        digest = hashlib.sha256(archive_bytes).hexdigest()
        sidecar = f'{digest}  {archive_name}\n'.encode('utf-8')
        builds.append((archive_name, archive_bytes, sidecar, len(contents)))
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.department-packs-', dir=output_dir.parent) as temporary:
        staging = Path(temporary) / 'payload'
        staging.mkdir()
        for name, archive_bytes, sidecar, _ in builds:
            (staging / name).write_bytes(archive_bytes)
            (staging / f'{name}.sha256').write_bytes(sidecar)
        staging.replace(output_dir)
    return sum(count for _, _, _, count in builds), len(builds)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--department', choices=DEPARTMENTS,
                        help='Build one department archive; omit to build all eight.')
    parser.add_argument('--version', help='Select a package version when a department has multiple releases.')
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'dist' / 'department-packs',
                        help='New output directory; existing directories are never overwritten.')
    arguments = parser.parse_args()
    try:
        files, packages = package(arguments.output_dir, arguments.department, arguments.version)
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        print(f'Knowledge packaging failed: {error}', file=sys.stderr)
        return 1
    print(f'Packaged {packages} department archive(s), {files} files, with SHA-256 sidecars.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
