#!/usr/bin/env python3
"""Builds the two patch downloads of a release from two checkouts of this repo.

The repo keeps two branches:
  main      the Legacy patches, each with a stream/ folder
  enhanced  the same patches for FiveM for GTAV Enhanced, each with a stream_enhanced/ folder
            holding the files converted with Alchemist, and manifests that declare gta5enhanced

  tstudio_maps_patches_legacy.zip    from main: every patch with stream/
  tstudio_maps_patches_enhanced.zip  from enhanced: every patch with stream_enhanced/

Both hold one top folder, [tstudio_maps_patches], that goes into resources/ as it is. Root
files (README, .github, .gitignore) stay out.

The enhanced branch is compared with main, and every gap is a warning, never a failure, so a
Legacy fix can always ship:
  - a patch on main that is missing on enhanced is not in the Enhanced download;
  - a stream file on main without its counterpart in stream_enhanced/ is missing on Enhanced;
  - a stream/ folder on enhanced (it arrives when main is merged in) holds Legacy files and
    never reaches the Enhanced download; convert it into stream_enhanced/;
  - a file in stream_enhanced/ that is byte for byte main's Legacy file was never converted
    (Alchemist changes every type but .ymf) and is left out too, since a Legacy model can
    crash the game on Enhanced;
  - any other file that differs (lua, xml; not fxmanifest.lua, which differs on purpose) means
    enhanced has not caught up with main.
The run fails only when enhanced holds no stream_enhanced/ file at all.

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


def inside(path, folder):
    return folder in path.split('/')


def resources(files):
    return {os.path.dirname(f) for f in files if os.path.basename(f) == 'fxmanifest.lua'}


def streamed(files, folder):
    """{resource: {bare file name}} of one stream folder; FiveM streams by bare name."""
    seen = {}
    for f in files:
        parts = f.split('/')
        if folder in parts:
            owner = '/'.join(parts[:parts.index(folder)])
            seen.setdefault(owner, set()).add(parts[-1].lower())
    return seen


def as_legacy(path):
    return path.replace('/stream_enhanced/', '/stream/', 1)


def head(root):
    return subprocess.run(['git', '-C', root, 'rev-parse', '--short', 'HEAD'],
                          capture_output=True, check=True, text=True).stdout.strip()


main, enh = tracked(main_dir), tracked(enh_dir)
main_res, enh_res = resources(main), resources(enh)
main_stream, enh_converted = streamed(main, 'stream'), streamed(enh, 'stream_enhanced')
enh_files = [f for f in enh if inside(f, 'stream_enhanced')]
not_converted = sorted(f for f in enh_files if main.get(as_legacy(f)) == enh[f]
                       and not f.lower().endswith(SAME_ON_BOTH))
legacy_on_enh = sorted({'/'.join(f.split('/')[:f.split('/').index('stream')])
                        for f in enh if inside(f, 'stream')})
print(f'main {head(main_dir)}: {len(main_res)} patches | enhanced {head(enh_dir)}: '
      f'{len(enh_res)} patches, {len(enh_files)} files in stream_enhanced')

if not enh_files:
    print('::error::The enhanced checkout has no stream_enhanced file at all, so the Enhanced '
          'download would hold no map files.')
    sys.exit(1)

for r in sorted(main_res - enh_res):
    warn(f'{r} is not on the enhanced branch yet: not in the Enhanced download.')
for r in sorted(main_res & enh_res):
    missing = sorted(main_stream.get(r, set()) - enh_converted.get(r, set()))
    if missing:
        warn(f'{r}: {len(missing)} stream file(s) without an Enhanced version: '
             f'{", ".join(missing[:10])}')
if legacy_on_enh:
    warn(f'{len(legacy_on_enh)} patch(es) on enhanced still have a Legacy stream folder, left out '
         f'of the Enhanced download; convert it into stream_enhanced: {", ".join(legacy_on_enh[:10])}')
if not_converted:
    warn(f'{len(not_converted)} file(s) in stream_enhanced are still the Legacy version, left out '
         f'of the Enhanced download until converted: {", ".join(not_converted[:10])}')
behind = sorted(f for f, blob in main.items()
                if not inside(f, 'stream') and os.path.basename(f) != 'fxmanifest.lua'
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
build(LEGACY, main_dir, main, lambda f: inside(f, 'stream_enhanced'))
build(ENHANCED, enh_dir, enh, lambda f: f in skip_enh or inside(f, 'stream'))

summary = os.environ.get('GITHUB_STEP_SUMMARY')
if summary:
    with open(summary, 'a', encoding='utf-8') as s:
        s.write(f'### Downloads\n\nLegacy from main `{head(main_dir)}`, Enhanced from enhanced '
                f'`{head(enh_dir)}`.\n\n')
        s.write(''.join(f'- ⚠️ {w}\n' for w in warnings) or '- No gaps between main and enhanced.\n')
