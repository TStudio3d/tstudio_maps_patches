#!/usr/bin/env python3
"""Builds the two patch downloads of a release from two checkouts of this repo.

The repo keeps two branches:
  main      the Legacy patches, with stream/
  enhanced  the same patches for FiveM for GTAV Enhanced, with stream_enhanced/ (converted
            with Alchemist) and manifests that declare gta5enhanced. It may also carry stream/
            from merging main; that folder never reaches the Enhanced download.

  tstudio_maps_patches_legacy.zip    from main: every patch with stream/
  tstudio_maps_patches_enhanced.zip  from enhanced: every patch with stream_enhanced/

Both hold one top folder, [tstudio_maps_patches], that goes into resources/ as it is, and only
the stream folder of their game version, so a customer never deletes a folder by hand. Root
files (README, .github, .gitignore) stay out.

The enhanced branch is compared with main and every gap is a warning, never a failure, so a
Legacy fix can always ship:
  - a patch on main that is missing on enhanced, or has no stream_enhanced/ there, is not in
    the Enhanced download;
  - a stream file on main without its counterpart in stream_enhanced/ is missing on Enhanced;
  - a file that differs between the branches (stream/, lua, xml; not fxmanifest.lua, which
    differs on purpose) means enhanced has not caught up with main.
The run fails only when the enhanced checkout has no stream_enhanced/ folder at all.

Usage: build-downloads.py <main checkout> <enhanced checkout> <output dir>
"""
import os
import subprocess
import sys
import zipfile

TOP = '[tstudio_maps_patches]'
LEGACY = 'tstudio_maps_patches_legacy.zip'
ENHANCED = 'tstudio_maps_patches_enhanced.zip'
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


def resources(files):
    return {os.path.dirname(f) for f in files if os.path.basename(f) == 'fxmanifest.lua'}


def streamed(files, folder):
    """{resource: {bare file name}} for one stream folder; FiveM streams by bare name."""
    seen = {}
    for f in files:
        parts = f.split('/')
        if folder in parts:
            owner = '/'.join(parts[:parts.index(folder)])
            seen.setdefault(owner, set()).add(parts[-1].lower())
    return seen


def head(root):
    return subprocess.run(['git', '-C', root, 'rev-parse', '--short', 'HEAD'],
                          capture_output=True, check=True, text=True).stdout.strip()


main, enh = tracked(main_dir), tracked(enh_dir)
main_res, enh_res = resources(main), resources(enh)
main_stream = streamed(main, 'stream')
enh_converted = streamed(enh, 'stream_enhanced')
print(f'main {head(main_dir)}: {len(main_res)} patches | enhanced {head(enh_dir)}: '
      f'{len(enh_res)} patches, {len(enh_converted)} with stream_enhanced')

if not enh_converted:
    print('::error::The enhanced checkout has no stream_enhanced folder at all, so the Enhanced '
          'download would hold no map files.')
    sys.exit(1)

for r in sorted(main_res - enh_res):
    warn(f'{r} is not on the enhanced branch yet: not in the Enhanced download.')
enh_stream = streamed(enh, 'stream')
left_out = sorted(r for r in enh_res if r in enh_stream and r not in enh_converted)
for r in left_out:
    warn(f'{r} has no stream_enhanced folder on enhanced: not in the Enhanced download.')
for r in sorted(main_res & set(enh_converted)):
    missing = sorted(main_stream.get(r, set()) - enh_converted[r])
    if missing:
        warn(f'{r}: {len(missing)} stream file(s) without an Enhanced version: '
             f'{", ".join(missing[:10])}')
behind = sorted(f for f, blob in main.items()
                if os.path.basename(f) != 'fxmanifest.lua' and f in enh and enh[f] != blob)
if behind:
    warn(f'{len(behind)} file(s) differ between main and enhanced, so enhanced has not caught up '
         f'with main (merge main into enhanced and convert what changed): {", ".join(behind[:10])}')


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


def not_for_enhanced(f):
    return 'stream' in f.split('/') or any(f.startswith(r + '/') for r in left_out)


build(LEGACY, main_dir, main, lambda f: 'stream_enhanced' in f.split('/'))
build(ENHANCED, enh_dir, enh, not_for_enhanced)

summary = os.environ.get('GITHUB_STEP_SUMMARY')
if summary:
    with open(summary, 'a', encoding='utf-8') as s:
        s.write(f'### Downloads\n\nLegacy from main `{head(main_dir)}`, Enhanced from enhanced '
                f'`{head(enh_dir)}`.\n\n')
        s.write(''.join(f'- ⚠️ {w}\n' for w in warnings) or '- No gaps between main and enhanced.\n')
