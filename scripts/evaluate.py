"""Measure one run config on the fixed evaluation set: per-stage time, peak VRAM, and quality against the reference.

usage:
  python scripts/evaluate.py --config configs/baseline.yaml                 # full set (40 images)
  python scripts/evaluate.py --config configs/steps25.yaml --subset quick   # 8 images, for quick sweeps
  python scripts/evaluate.py --config configs/steps25.yaml --skip-generate  # recompute quality from saved .ply

Measure the reference (configs/harness.yaml: reference) first, on the same subset. Close games, browsers with
video and other GPU programs before timing runs: the GPU load before the start is recorded in run_info.csv."""
import argparse
import os
import time

import idol_compress  # noqa: F401  (cache paths before torch)
from idol_compress import harness as H
from idol_compress import load_config
from idol_compress.env import REPO_ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--config', required=True)
    parser.add_argument('--harness', default=os.path.join(REPO_ROOT, 'configs', 'harness.yaml'))
    parser.add_argument('--subset', default='full', help='full | quick (lists in configs/eval_set.yaml)')
    parser.add_argument('--limit', type=int, default=0, help='first N images only (debugging; not recorded as full)')
    parser.add_argument('--skip-generate', action='store_true', help='quality only, from the saved outputs')
    parser.add_argument('--skip-quality', action='store_true')
    args = parser.parse_args()

    config = load_config(args.config)
    harness = H.load_harness(args.harness)
    mode, images = H.load_eval_set(harness, args.subset, args.limit)
    subset = args.subset if not args.limit else f'{args.subset}[:{args.limit}]'
    run_id = time.strftime('%Y%m%d-%H%M%S') + '_' + config.name
    print(f'{run_id}: {len(images)} images ({subset}), reference = {harness["reference"]}')

    rows, info = [], None
    if not args.skip_generate:
        print('phase 1: generate')
        rows, info = H.generate(config, harness, mode, images, run_id)
        info.update(subset=subset, images=len(images))
    if not args.skip_quality:
        print('phase 2: quality')
        quality, grid_rows = H.evaluate_quality(config.name, harness['reference'], harness, images)
        if rows:
            for row in rows:
                if row['repeat'] == 0:
                    row.update(quality.get(row['image'], {}))
        elif (previous := H.latest_run(config.name, subset)) is not None:  # recomputed: update that run
            print(f'updated quality of {H.update_quality(previous, quality)} rows of run {previous}')
        else:  # quality only, never timed
            rows = [{'run_id': run_id, 'config': config.name, 'image': name, 'repeat': 0, **q}
                    for name, q in quality.items()]
            info = {'run_id': run_id, 'config': config.name, 'subset': subset, 'images': len(images),
                    'warning': 'quality only (no timing)', 'config_source': config.source}
        if grid_rows:
            print('grid:', H.save_grid(config.name, harness, grid_rows))

    if rows:
        H.append_csv(os.path.join(H.CSV_DIR, 'runs.csv'), rows)
        H.append_csv(os.path.join(H.CSV_DIR, 'run_info.csv'), [info])
    summary = H.summarize(harness['reference'])
    print(f'\n{"config":18s} {"subset":10s} {"median s":>9s} {"denoise %":>9s} {"peak GiB":>8s} {"speedup":>8s} '
          f'{"LPIPS ref":>9s} {"CLIP ref":>8s} {"CLIP in":>8s}')
    for s in summary:
        fmt = lambda v, f: format(v, f) if v != '' else '-'
        share = s['denoise_share'] * 100 if s['denoise_share'] != '' else ''
        print(f'{s["config"]:18s} {s["subset"]:10s} {fmt(s["total_s_median"], "9.2f")} '
              f'{fmt(share, "9.1f")} {fmt(s["peak_allocated_gib"], "8.2f")} '
              f'{fmt(s["speedup_vs_ref"], "8.2f")} {fmt(s["lpips_ref"], "9.3f")} {fmt(s["clip_ref"], "8.3f")} '
              f'{fmt(s["clip_views_in"], "8.3f")}')


if __name__ == '__main__':
    main()
