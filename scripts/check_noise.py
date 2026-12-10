"""Check that teacher trajectories start from different noises.

usage:
  python scripts/check_noise.py [folders or files ...]      (default: .cache/distill/trajectories)

The teacher's random stream restarts at the seed before the image encoders and the noise, so trajectories made with
one seed for every image all start from the same noise, and a student trained on them learns that one noise only
(2026-12-09: all 1,053 trajectories of the first run). This groups the files by their starting noise (state 0, bit
for bit) and fails (exit code 1) when any noise is shared by more than one file. make_trajectories.py runs the same
check while it makes trajectories; run this one on a finished folder before training (it reads 0.5 MB per file).
"""
import argparse
import os
import sys

import idol_compress  # noqa: F401
from idol_compress.distill import trajectory
from idol_compress.env import CACHE_DIR


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('paths', nargs='*', default=[os.path.join(CACHE_DIR, 'distill', 'trajectories')])
    parser.add_argument('--show', type=int, default=3, help='file names to print per shared noise')
    args = parser.parse_args()

    files = []
    for path in args.paths:
        if os.path.isdir(path):
            files += sorted(os.path.join(path, n) for n in os.listdir(path) if n.endswith('.safetensors'))
        else:
            files.append(path)
    if not files:
        sys.exit(f'no trajectory files in {args.paths}')

    groups = trajectory.start_noises(files)
    shared = sorted((g for g in groups.values() if len(g) > 1), key=len, reverse=True)
    print(f'{len(files)} trajectories, {len(groups)} different starting noises')
    for g in shared:
        names = ', '.join(os.path.basename(p) for p in g[:args.show])
        print(f'  {len(g)} files share one noise: {names}{", ..." if len(g) > args.show else ""}')
    if shared:
        print(f'FAIL: {sum(map(len, shared))} files start from a noise another file has')
        sys.exit(1)
    print('OK: every trajectory starts from its own noise')


if __name__ == '__main__':
    main()
