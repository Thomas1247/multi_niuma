"""Verify and install optional professional department knowledge archives."""

import argparse
import hashlib
import json
import re
import stat
import sys
import zipfile
from io import BytesIO
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parents[1]
DEPARTMENTS = ('coordination', 'planning', 'hr', 'archive', 'verification',
               'engineering', 'research', 'writing')
VERSION_PATTERN = re.compile(r'(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)\Z')
ARCHIVE_PATTERN = re.compile(r'niuma-department-([a-z]+)-((?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*))\Z')


class InstallationError(ValueError):
    """Invalid, incompatible, or unsafe department archive."""


def _sha(content):
    return hashlib.sha256(content).hexdigest()


def _safe_member(name):
    if not isinstance(name, str) or not name or '\\' in name or '\x00' in name:
        raise InstallationError(f'Unsafe archive path: {name!r}')
    parts = name.split('/')
    if any(part in ('', '.', '..') or ':' in part or part.endswith(('.', ' ')) for part in parts):
        raise InstallationError(f'Unsafe archive path: {name!r}')
    return parts


def _sidecar_digest(archive_path, archive_bytes):
    sidecar_path = archive_path.with_suffix(archive_path.suffix + '.sha256')
    try:
        lines = sidecar_path.read_text(encoding='utf-8').splitlines()
    except (OSError, UnicodeError) as error:
        raise InstallationError(f'SHA-256 sidecar is required and must be readable: {error}') from error
    if len(lines) != 1 or '  ' not in lines[0]:
        raise InstallationError('Invalid SHA-256 sidecar format')
    digest, filename = lines[0].split('  ', 1)
    if filename != archive_path.name or not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise InstallationError('SHA-256 sidecar does not identify this archive')
    if _sha(archive_bytes) != digest:
        raise InstallationError('Archive checksum does not match its SHA-256 sidecar')


def _read_archive(archive_path):
    if archive_path.is_symlink() or not archive_path.is_file():
        raise InstallationError('Archive must be a regular local file')
    raw_archive = archive_path.read_bytes()
    _sidecar_digest(archive_path, raw_archive)
    try:
        with zipfile.ZipFile(BytesIO(raw_archive)) as archive:
            if archive.testzip() is not None:
                raise InstallationError('Archive CRC validation failed')
            files = [item for item in archive.infolist() if not item.is_dir()]
            if len(files) != len(archive.infolist()):
                raise InstallationError('Directory entries are not permitted in department archives')
            names = [item.filename for item in files]
            if len({name.casefold() for name in names}) != len(names) or not names:
                raise InstallationError('Archive paths must be non-empty and unique, including case aliases')
            parsed = [_safe_member(name) for name in names]
            prefixes = {parts[0] for parts in parsed}
            if len(prefixes) != 1:
                raise InstallationError('Archive must contain exactly one package root')
            prefix = prefixes.pop()
            match = ARCHIVE_PATTERN.fullmatch(prefix)
            if not match:
                raise InstallationError('Archive root must identify a department and package version')
            department, version = match.groups()
            if department not in DEPARTMENTS or not VERSION_PATTERN.fullmatch(version):
                raise InstallationError('Unknown department or invalid package version')
            if any(len(parts) < 2 or parts[0] != prefix for parts in parsed):
                raise InstallationError('Archive entries must stay under the package root')
            for item in files:
                mode = item.external_attr >> 16
                if stat.S_IFMT(mode) not in (0, stat.S_IFREG):
                    raise InstallationError('Only regular files, never symbolic links, are permitted in department archives')
            relative_names = [name.split('/', 1)[1] for name in names]
            if len(set(relative_names)) != len(relative_names):
                raise InstallationError('Duplicate package-relative paths are not permitted')
            manifest_name = 'MANIFEST.sha256'
            if relative_names.count(manifest_name) != 1:
                raise InstallationError('Archive must contain one MANIFEST.sha256')
            manifest_bytes = archive.read(f'{prefix}/{manifest_name}')
            try:
                manifest_lines = manifest_bytes.decode('utf-8').splitlines()
            except UnicodeError as error:
                raise InstallationError('Package manifest must be UTF-8') from error
            expected = {}
            for line in manifest_lines:
                if '  ' not in line:
                    raise InstallationError('Invalid package manifest line')
                digest, relative = line.split('  ', 1)
                _safe_member(relative)
                if not re.fullmatch(r'[0-9a-f]{64}', digest) or relative in expected:
                    raise InstallationError('Invalid or duplicate package manifest entry')
                expected[relative] = digest
            payload_names = set(relative_names) - {manifest_name}
            if set(expected) != payload_names:
                raise InstallationError('Package manifest does not cover the exact archive contents')
            payload = {}
            for relative, digest in expected.items():
                content = archive.read(f'{prefix}/{relative}')
                if _sha(content) != digest:
                    raise InstallationError(f'Package file hash mismatch: {relative}')
                parts = _safe_member(relative)
                if len(parts) < 3 or parts[:2] != ['departments', department]:
                    raise InstallationError(f'Package contains data outside its department: {relative}')
                is_errata = parts[2:] == ['errata.json']
                is_supplement = (len(parts) >= 5 and parts[2:4] == ['releases', version]
                                 and parts[4].casefold() not in ('package.json', 'knowledge'))
                if not (is_errata or is_supplement):
                    raise InstallationError(f'Archive contains non-specialist core data: {relative}')
                payload[relative] = content
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as error:
        raise InstallationError(f'Invalid ZIP archive: {error}') from error
    return department, version, payload


def _json_bytes(content, relative):
    try:
        return json.loads(content.decode('utf-8'))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise InstallationError(f'Invalid JSON package file {relative}: {error}') from error


def _validate_department_payload(payload, department, version, package):
    root = f'departments/{department}'
    release = f'{root}/releases/{version}'
    required = (f'{root}/errata.json', f'{release}/workflow.md', f'{release}/cases.md')
    missing = [name for name in required if name not in payload]
    if missing:
        raise InstallationError('Department archive is incomplete: ' + ', '.join(missing))
    errata = _json_bytes(payload[f'{root}/errata.json'], f'{root}/errata.json')
    if (not isinstance(errata, dict) or errata.get('package') != department
            or errata.get('version') != version):
        raise InstallationError('Department errata snapshot does not match its package identity')
    if (not isinstance(package, dict) or type(package.get('schema_version')) is not int
            or package['schema_version'] != 1 or package.get('department') != department
            or package.get('package_version') != version):
        raise InstallationError('Installed core catalog does not match the department archive')



def _is_link(metadata):
    return (stat.S_ISLNK(metadata.st_mode)
            or bool(getattr(metadata, 'st_file_attributes', 0)
                    & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0)))


def _checked_path(root, relative):
    parts = _safe_member(relative)
    current = root
    for number, part in enumerate(parts):
        current = current / part
        try:
            metadata = current.lstat()
        except FileNotFoundError:
            continue
        if _is_link(metadata):
            raise InstallationError(f'Target path contains a symbolic link or reparse-point link: {current}')
        if number < len(parts) - 1 and not stat.S_ISDIR(metadata.st_mode):
            raise InstallationError(f'Target parent is not a directory: {current}')
    return current


def _core_manifest(department_root, department, version):
    manifest_path = _checked_path(department_root, f'releases/{version}/package.json')
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise InstallationError('Install the matching core Skill before its department package')
    package = _json_bytes(manifest_path.read_bytes(), manifest_path.as_posix())
    if (not isinstance(package, dict) or type(package.get('schema_version')) is not int
            or package['schema_version'] != 1 or package.get('department') != department
            or package.get('package_version') != version):
        raise InstallationError('Installed core catalog does not match the department archive')
    catalog = package.get('knowledge_catalog')
    if (not isinstance(catalog, dict) or catalog.get('path') != 'knowledge/index.json'
            or not isinstance(catalog.get('sha256'), str)):
        raise InstallationError('Installed core knowledge catalog metadata is invalid')
    index_path = _checked_path(department_root, f"releases/{version}/{catalog['path']}")
    if index_path.is_symlink() or not index_path.is_file() or _sha(index_path.read_bytes()) != catalog['sha256']:
        raise InstallationError('Installed core knowledge catalog hash is invalid')
    return package


def _existing_file_state(department_root, payload):
    missing = []
    for relative, content in payload.items():
        destination = _checked_path(department_root, '/'.join(relative.split('/')[2:]))
        if destination.exists():
            if not destination.is_file() or destination.read_bytes() != content:
                raise InstallationError('A different department package file already exists; no files were overwritten')
        else:
            missing.append((destination, content))
    return missing


def install(archive_path, skill_directory):
    archive_path = archive_path.expanduser()
    if archive_path.is_symlink():
        raise InstallationError('Archive must not be a symbolic link')
    archive_path = archive_path.resolve()
    requested_root = skill_directory.expanduser()
    if _is_link(requested_root.lstat()):
        raise InstallationError('Skill directory must not be a symbolic link or reparse-point link')
    skill_root = requested_root.resolve()
    if not skill_root.is_dir() or (skill_root / 'SKILL.md').is_symlink() or not (skill_root / 'SKILL.md').is_file():
        raise InstallationError('Target must be an installed Skill directory containing a regular SKILL.md')
    department, version, payload = _read_archive(archive_path)
    departments_root = _checked_path(skill_root, 'departments')
    if departments_root.is_symlink() or not departments_root.is_dir():
        raise InstallationError('Target Skill is missing its regular departments core directory')
    department_root = _checked_path(skill_root, f'departments/{department}')
    if department_root.is_symlink() or not department_root.is_dir():
        raise InstallationError('Target Skill is missing this department core catalog')
    package = _core_manifest(department_root, department, version)
    _validate_department_payload(payload, department, version, package)
    missing = _existing_file_state(department_root, payload)
    created = []
    try:
        for destination, content in missing:
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open('xb') as output:
                created.append(destination)
                output.write(content)
    except OSError:
        for destination in reversed(created):
            destination.unlink()
        raise
    return department, version, len(payload), not missing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', required=True, type=Path, help='Local department ZIP with its .sha256 sidecar.')
    parser.add_argument('--skill-directory', type=Path, default=SKILL_ROOT,
                        help='Installed shared-state-collaboration directory.')
    arguments = parser.parse_args()
    try:
        department, version, count, unchanged = install(arguments.archive, arguments.skill_directory)
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        print(f'Department installation failed: {error}', file=sys.stderr)
        return 1
    action = 'Already installed' if unchanged else 'Installed'
    print(f'{action} {department} specialist package {version}: {count} files, SHA-256 verified.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
