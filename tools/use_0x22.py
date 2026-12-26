# SPDX-License-Identifier: Apache-2.0
"""Put the earlier 0x22 chip back where its checks expect it, in a separate copy.

    python tools/use_0x22.py --out build/0x22

The copy is a clone of the last commit; uncommitted work is not in it. The change is
committed in the copy only.
CI uses --in-place in its throw-away checkout.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'reference/0x22'
# Files that only the current chip has
ADDED = ('src/channel.v', 'src/reset.v', 'src/frame_unit.v', 'src/signoff.sdc', 'librelane_plugin_two_channel')


def base_files():
    return sorted(p.relative_to(BASE).as_posix() for p in BASE.rglob('*')
                  if p.is_file() and p != BASE / 'README.md')


def check_base(root=ROOT):
    """The kept files must still be the locked production inputs."""
    locked = json.loads((root / 'tools/production-profile.json').read_text())['files_sha256']
    for name, digest in locked.items():
        kept = root / 'reference/0x22' / name
        path = kept if kept.is_file() else root / name     # SRAM flow files are shared by both chips
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise SystemExit('0x22 input differs from its lock: ' + name)


def tracked(root, name):
    return bool(subprocess.check_output(['git', '-C', str(root), 'ls-files', '--', name]))


def place(root):
    check_base(root)
    for name in base_files():
        shutil.copyfile(BASE / name, root / name)
    for name in ADDED:
        if (root / name).is_dir(): shutil.rmtree(root / name)
        else: (root / name).unlink(missing_ok=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument('--out', type=Path, help='new folder for the copy')
    g.add_argument('--in-place', action='store_true', help='CI only')
    a = p.parse_args()
    if a.in_place:
        if os.getenv('GITHUB_ACTIONS') != 'true':
            raise SystemExit('--in-place replaces the chip in src/ and is for CI only; use --out')
        root = ROOT
    else:
        root = a.out.resolve()
        if root.exists():
            raise SystemExit(f'{root} already exists')
        subprocess.run(['git', 'clone', '--quiet', '--no-hardlinks', str(ROOT), str(root)], check=True)
    place(root)
    # Several checks require a clean tree, so the change is committed, in the copy only.
    git = ['git', '-C', str(root), '-c', 'user.name=use_0x22', '-c', 'user.email=use_0x22@localhost', '-c', 'commit.gpgsign=false']
    subprocess.run([*git, 'add', '--', *base_files(), *(n for n in ADDED if tracked(root, n))], check=True)
    # With its parent's date, the same source always gives the same commit id. The checks record that id.
    parent, when = subprocess.check_output(['git', '-C', str(root), 'log', '-1', '--format=%H %cI'], text=True).split()
    subprocess.run([*git, 'commit', '--quiet', '--message', 'Put the 0x22 chip back for its checks\n\nMade from ' + parent],
                   check=True, env=os.environ | {'GIT_AUTHOR_DATE': when, 'GIT_COMMITTER_DATE': when})
    print('0x22 chip in place:', root)


if __name__ == '__main__':
    main()
