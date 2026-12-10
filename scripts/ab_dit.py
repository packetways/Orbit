"""Paired DiT timing: how much faster is one denoising step with each config, measured so that GPU drift cancels out.

usage: python scripts/ab_dit.py configs/baseline.yaml configs/int8.yaml configs/fp8.yaml ... [--rounds 6] [--nfe 4]

Why: separate evaluate.py runs of the very same DiT differed by up to 17% per step on this PC (the GPU sits at its
180 W power limit, so its clock follows temperature and other programs), more than the 5-20% that precision and
quantization change. Here every config's denoiser is loaded into one process and they take turns: each round times
every config for --nfe DiT evaluations, in a rotated order, and the speed-up is the median over rounds of
(reference time / config time) from the same round. The first config is the reference.

Only the DiT is loaded (idol_compress/ditbench.py). Its compute does not depend on the image, so random conditioning
gives the real step time, valid before DINOv3 access too. What is compared: compress methods and runtime.optimize.
Steps and samplers change how many evaluations run, not their cost; evaluate.py measures those.
Writes results/csv/ab_dit.csv (one row per config and round) and prints the summary."""
import argparse
import csv
import os
import statistics
import time

import torch

import idol_compress  # noqa: F401  (cache paths before torch compiles)
from idol_compress import load_config
from idol_compress.ditbench import load_dit, make_inputs, seconds_per_nfe
from idol_compress.env import REPO_ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('configs', nargs='+', help='first = reference')
    parser.add_argument('--rounds', type=int, default=6)
    parser.add_argument('--nfe', type=int, default=4, help='DiT evaluations per config per round')
    parser.add_argument('--csv', default=os.path.join(REPO_ROOT, 'results', 'csv', 'ab_dit.csv'))
    args = parser.parse_args()
    device = torch.device('cuda')
    configs = [load_config(path) for path in args.configs]
    if len({c.weights for c in configs}) > 1:
        raise SystemExit('all configs must use the same weights')

    variants = []
    for config in configs:
        t = time.perf_counter()
        pipe, applied = load_dit(config, device)
        variants.append((config, pipe))
        print(f'{config.name:16s} loaded {time.perf_counter() - t:5.1f}s  optimize={config.runtime.optimize}  '
              f'{"; ".join(applied) or "original"}')
    inputs = make_inputs(variants[0][1].denoiser, device)
    cfg = configs[0].generation.cfg_strength

    print('\nwarm-up (compiles each config once) ...')
    for config, pipe in variants:
        t = time.perf_counter()
        seconds_per_nfe(pipe, inputs, 2, cfg)
        print(f'  {config.name:16s} {time.perf_counter() - t:6.1f}s')

    times = {config.name: [] for config, _ in variants}
    for r in range(args.rounds):
        order = variants[r % len(variants):] + variants[:r % len(variants)]
        for config, pipe in order:
            times[config.name].append(seconds_per_nfe(pipe, inputs, args.nfe, cfg))
        print(f'round {r + 1}/{args.rounds}: ' + '  '.join(f'{name} {v[-1]:.3f}' for name, v in times.items()))

    ref = configs[0].name
    print(f'\n{"config":16s} {"s/NFE median":>12s} {"min..max":>13s}  {"speed-up vs " + ref:>22s} (paired, min..max)')
    rows = []
    for config, _ in variants:
        v = times[config.name]
        ratios = [a / b for a, b in zip(times[ref], v)]
        print(f'{config.name:16s} {statistics.median(v):12.3f} {min(v):6.3f}..{max(v):.3f}  '
              f'{statistics.median(ratios):22.3f} ({min(ratios):.3f}..{max(ratios):.3f})')
        for r, (seconds, ratio) in enumerate(zip(v, ratios)):
            rows.append({'config': config.name, 'round': r, 'seconds_per_nfe': round(seconds, 5),
                         'speedup_vs_ref': round(ratio, 4), 'reference': ref, 'nfe': args.nfe,
                         'compress': '; '.join(', '.join(f'{k}={v}' for k, v in s.items()) for s in config.compress),
                         'optimize': config.runtime.optimize})
    os.makedirs(os.path.dirname(args.csv), exist_ok=True)
    with open(args.csv, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f'\n-> {args.csv}')


if __name__ == '__main__':
    main()
