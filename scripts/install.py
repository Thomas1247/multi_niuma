"""Install the bundled skill without replacing an existing installation."""

import argparse
import hashlib
import shutil
import sys
from pathlib import Path


SKILL_NAME = 'shared-state-collaboration'
ROOT = Path(__file__).resolve().parents[1]


def ignored_names(directory, names):
    relative = Path(directory).relative_to(ROOT / 'skills' / SKILL_NAME)
    return [name for name in names
            if name == '__pycache__' or name.endswith(('.pyc', '.pyo'))
            or excluded_skill_data(relative / name)]


def excluded_skill_data(relative):
    parts = relative.parts
    if not parts or parts[0] != 'departments':
        return False
    if len(parts) == 3 and parts[2] == 'errata.json':
        return True
    return (len(parts) >= 5 and parts[2] == 'releases'
            and parts[4] not in ('package.json', 'knowledge'))


def hashes(directory):
    result = {}
    for path in sorted(directory.rglob('*')):
        relative = path.relative_to(directory)
        if ('__pycache__' in relative.parts or path.suffix in ('.pyc', '.pyo')
                or excluded_skill_data(relative)):
            continue
        if path.is_symlink():
            raise ValueError('Skill files must not contain symbolic links.')
        if path.is_file():
            result[relative.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def install(destination):
    source = (ROOT / 'skills' / SKILL_NAME).resolve()
    destination = destination.expanduser().resolve()
    if not (source / 'SKILL.md').is_file():
        raise ValueError('Bundled SKILL.md is missing.')
    if (source == destination or source in destination.parents
            or destination in source.parents):
        raise ValueError('Destination must not overlap the bundled source directory.')
    if destination.exists() and not destination.is_dir():
        raise ValueError('Destination must be a directory.')
    target = destination / SKILL_NAME
    if target.exists() or target.is_symlink():
        raise ValueError('Skill destination already exists; no files were overwritten.')
    expected = hashes(source)
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, target, ignore=ignored_names)
    if hashes(target) != expected:
        raise ValueError('Installed file hashes do not match the bundled source.')
    return len(expected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--destination', required=True, type=Path,
                        help='Parent skill directory; an existing skill is never replaced.')
    arguments = parser.parse_args()
    try:
        count = install(arguments.destination)
    except (OSError, ValueError) as error:
        print(f'Installation failed: {error}', file=sys.stderr)
        return 1
    print(f'Installed {SKILL_NAME}: {count} files, SHA-256 verified.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

