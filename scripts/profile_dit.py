"""Where does one DiT evaluation spend its time? Attention vs linear layers vs the rest, by taking each part out.

usage: python scripts/profile_dit.py [--config configs/baseline.yaml] [--rounds 5] [--nfe 3]

torch.profiler cannot see the GPU on this PC (Windows, RTX 5060 Ti: "CUPTI_ERROR_INVALID_DEVICE"), so the breakdown
is measured by subtraction, on the compiled DiT exactly as it samples:
  full          the config's DiT
  no attention  the joint self-attention returns its values unchanged (no softmax(QK^T) V)
  no linear     every linear layer inside the transformer blocks is replaced by a free reshape of its input
attention ~ full - no attention, linear ~ full - no linear, rest = full - both (norms, modulation, RoPE, residuals,
embeddings, output layers). The three variants take turns in each round so GPU clock drift cancels out (as in
ab_dit.py); the medians of the per-round differences are reported. The removed parts change the numbers flowing
through the model but not the amount of work elsewhere, so the timings stay valid. Only the DiT is loaded
(idol_compress/ditbench.py): valid before DINOv3 access. Writes results/csv/profile_<config>.csv."""
import argparse
import csv
import os
import statistics
import time

import torch
import torch.nn as nn

import idol_compress  # noqa: F401  (cache paths before torch compiles)
from idol.models import layers
from idol.models.layers import UnifiedTransformerBlock
from idol_compress import load_config
from idol_compress.compress.quantize import QuantLinear
from idol_compress.ditbench import load_dit, make_inputs, seconds_per_nfe
from idol_compress.env import REPO_ROOT


def values_only(*args):
    """Stand-in for layers.scaled_dot_product_attention: same output shape [N, L, H, C], no attention."""
    return args[0][:, :, 2] if len(args) == 1 else args[2]


class FreeLinear(nn.Module):
    """Stand-in for a linear layer: output of the right width, no matmul (a view or a cheap repeat)."""
    def __init__(self, in_features: int, out_features: int):
        super().__init__()
        self.in_features, self.out_features = in_features, out_features

    def forward(self, x):
        if self.out_features <= self.in_features:
            return x[..., :self.out_features]
        copies = -(-self.out_features // self.in_features)
        return x.repeat(*([1] * (x.dim() - 1)), copies)[..., :self.out_features]


def block_linears(dit) -> list:
    """(parent, attribute name, layer) of every linear layer inside the transformer blocks."""
    found = []
    for block in dit.modules():
        if isinstance(block, UnifiedTransformerBlock):
            for parent in block.modules():
                for name, child in parent.named_children():
                    if isinstance(child, (nn.Linear, QuantLinear)):
                        found.append((parent, name, child))
    return found


class Variant:
    def __init__(self, name, dit):
        self.name, self.dit = name, dit
        self.linears = block_linears(dit)
        self.attention = layers.scaled_dot_product_attention

    def __enter__(self):
        if self.name == 'no attention':
            layers.scaled_dot_product_attention = values_only
        elif self.name == 'no linear':
            for parent, name, layer in self.linears:
                setattr(parent, name, FreeLinear(layer.in_features, layer.out_features))

    def __exit__(self, *exc):
        layers.scaled_dot_product_attention = self.attention
        for parent, name, layer in self.linears:
            setattr(parent, name, layer)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--config', default=os.path.join(REPO_ROOT, 'configs', 'baseline.yaml'))
    parser.add_argument('--rounds', type=int, default=5)
    parser.add_argument('--nfe', type=int, default=3, help='DiT evaluations per variant per round')
    parser.add_argument('--csv', default=None, help='default: results/csv/profile_<config>.csv')
    args = parser.parse_args()
    device = torch.device('cuda')
    config = load_config(args.config)
    if not config.runtime.optimize:
        raise SystemExit('profile the compiled DiT (runtime.optimize: true)')
    pipe, applied = load_dit(config, device)
    print(f'{config.name}: {"; ".join(applied) or "original"}, {len(block_linears(pipe.denoiser))} block linear layers')
    inputs = make_inputs(pipe.denoiser, device)
    cfg = config.generation.cfg_strength
    variants = [Variant(name, pipe.denoiser) for name in ('full', 'no attention', 'no linear')]

    print('compiling the three variants ...')
    for variant in variants:
        t = time.perf_counter()
        with variant:
            seconds_per_nfe(pipe, inputs, 2, cfg)
        print(f'  {variant.name:13s} {time.perf_counter() - t:6.1f}s')

    times = {v.name: [] for v in variants}
    for r in range(args.rounds):
        for variant in variants[r % 3:] + variants[:r % 3]:
            with variant:
                times[variant.name].append(seconds_per_nfe(pipe, inputs, args.nfe, cfg))
        print(f'round {r + 1}/{args.rounds}: ' + '  '.join(f'{k} {v[-1]:.3f}' for k, v in times.items()))

    full = statistics.median(times['full'])
    attention = statistics.median(a - b for a, b in zip(times['full'], times['no attention']))
    linear = statistics.median(a - b for a, b in zip(times['full'], times['no linear']))
    parts = [('attention', attention), ('linear', linear), ('rest', full - attention - linear)]
    print(f'\n{config.name}: {full:.3f} s per DiT evaluation (batch 2 = both guidance branches)')
    for name, seconds in parts:
        print(f'  {name:10s} {seconds:6.3f} s  {100 * seconds / full:5.1f} %')

    path = args.csv or os.path.join(REPO_ROOT, 'results', 'csv', f'profile_{config.name}.csv')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['config', 'part', 'seconds_per_nfe', 'share', 'rounds', 'nfe_per_round'])
        writer.writerow([config.name, 'total', round(full, 4), 1.0, args.rounds, args.nfe])
        for name, seconds in parts:
            writer.writerow([config.name, name, round(seconds, 4), round(seconds / full, 4), args.rounds, args.nfe])
    print(f'-> {path}')


if __name__ == '__main__':
    main()
