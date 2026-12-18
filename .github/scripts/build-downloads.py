#!/usr/bin/env python3
"""Builds the two patch downloads of a release from two checkouts of this repo.

The repo keeps two branches with the same layout, one stream/ folder per patch:
  main      the Legacy patches
  enhanced  the same patches for FiveM for GTAV Enhanced: stream/ holds the files converted
            with Alchemist, and the manifests declare gta5enhanced

  tstudio_maps_patches_legacy.zip    from main
  tstudio_maps_patches_enhanced.zip  from enhanced

Both hold one top folder, [tstudio_maps_patches], that goes into resources/ as it is. Root
files (README, .github, .gitignore) stay out.

The enhanced branch is compared with main, and every gap is a warning, never a failure, so a
Legacy fix can always ship:
  - a patch on main that is missing on enhanced is not in the Enhanced download;
  - a stream file on main without its counterpart on enhanced is missing on Enhanced;
  - a stream file on enhanced that is byte for byte main's Legacy file was never converted
    (Alchemist changes every type but .ymf). It is left out of the Enhanced download, where a
    Legacy model can crash the game;
  - any other file that differs (lua, xml; not fxmanifest.lua, which differs on purpose) means
    enhanced has not caught up with main.
The run fails only when enhanced holds no converted file at all.

Usage: build-downloads.py <main checkout> <enhanced checkout> <output dir>
"""
import os
import subprocess
import sys
import zipfile

TOP = '[tstudio_maps_patches]'
LEGACY = 'tstudio_maps_patches_legacy.zip'
ENHANCED = 'tstudio_maps_patches_enhanced.zip'
SAME_ON_BOTH = ('.ymf',)  # types Alchemist leaves byte for byte as they are
main_dir, enh_dir, out = sys.argv[1:4]
os.makedirs(out, exist_ok=True)
warnings = []


def warn(text):
    warnings.append(text)
    print(f'::warning::{text}')


def tracked(root):
    """{path: blob id} of the tracked files that belong in a download."""
    raw = subprocess.run(['git', '-C', root, 'ls-files', '-s', '-z'],
                         capture_output=True, check=True).stdout.decode('utf-8')
    files = {}
    for entry in raw.split('\0'):
        if not entry:
            continue
        meta, path = entry.split('\t', 1)
        if '/' in path and not path.startswith('.github/'):
            files[path] = meta.split()[1]
    return files


def in_stream(path):
    return 'stream' in path.split('/')


def resources(files):
    return {os.path.dirname(f) for f in files if os.path.basename(f) == 'fxmanifest.lua'}


def streamed(files):
    """{resource: {bare file name}} of the stream folders; FiveM streams by bare name."""
    seen = {}
    for f in files:
        parts = f.split('/')
        if 'stream' in parts:
            owner = '/'.join(parts[:parts.index('stream')])
            seen.setdefault(owner, set()).add(parts[-1].lower())
    return seen


def head(root):
    return subprocess.run(['git', '-C', root, 'rev-parse', '--short', 'HEAD'],
                          capture_output=True, check=True, text=True).stdout.strip()


main, enh = tracked(main_dir), tracked(enh_dir)
main_res, enh_res = resources(main), resources(enh)
main_stream, enh_stream = streamed(main), streamed(enh)
converted = [f for f, blob in enh.items() if in_stream(f) and main.get(f) != blob]
not_converted = sorted(f for f, blob in enh.items()
                       if in_stream(f) and main.get(f) == blob
                       and not f.lower().endswith(SAME_ON_BOTH))
print(f'main {head(main_dir)}: {len(main_res)} patches | enhanced {head(enh_dir)}: '
      f'{len(enh_res)} patches, {len(converted)} converted stream files')

if not converted:
    print('::error::The enhanced checkout holds no converted stream file, so the Enhanced '
          'download would only repeat the Legacy one.')
    sys.exit(1)

for r in sorted(main_res - enh_res):
    warn(f'{r} is not on the enhanced branch yet: not in the Enhanced download.')
for r in sorted(main_res & enh_res):
    missing = sorted(main_stream.get(r, set()) - enh_stream.get(r, set()))
    if missing:
        warn(f'{r}: {len(missing)} stream file(s) without an Enhanced version: '
             f'{", ".join(missing[:10])}')
if not_converted:
    warn(f'{len(not_converted)} stream file(s) on enhanced are still the Legacy version, left '
         f'out of the Enhanced download until converted: {", ".join(not_converted[:10])}')
behind = sorted(f for f, blob in main.items()
                if not in_stream(f) and os.path.basename(f) != 'fxmanifest.lua'
                and f in enh and enh[f] != blob)
if behind:
    warn(f'{len(behind)} file(s) differ between main and enhanced, so enhanced has not caught up '
         f'with main (merge main into enhanced): {", ".join(behind[:10])}')


def build(name, root, files, skip):
    count = 0
    with zipfile.ZipFile(os.path.join(out, name), 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(files):
            if skip(f):
                continue
            z.write(os.path.join(root, f), f'{TOP}/{f}')
            count += 1
    size = os.path.getsize(os.path.join(out, name)) / 1024 / 1024
    print(f'{name}: {count} files, {size:.1f} MB')


skip_enh = set(not_converted)
build(LEGACY, main_dir, main, lambda f: 'stream_enhanced' in f.split('/'))
build(ENHANCED, enh_dir, enh, lambda f: f in skip_enh or 'stream_enhanced' in f.split('/'))

summary = os.environ.get('GITHUB_STEP_SUMMARY')
if summary:
    with open(summary, 'a', encoding='utf-8') as s:
        s.write(f'### Downloads\n\nLegacy from main `{head(main_dir)}`, Enhanced from enhanced '
                f'`{head(enh_dir)}`.\n\n')
        s.write(''.join(f'- ⚠️ {w}\n' for w in warnings) or '- No gaps between main and enhanced.\n')
