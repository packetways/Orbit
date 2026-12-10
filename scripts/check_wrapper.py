"""Check that our staged runner computes exactly what the unmodified IdolPipeline.__call__ computes.

usage: python scripts/check_wrapper.py [--config configs/dev_stub.yaml] [--image third_party/idol-sdk/demo/examples/nb-armchair.webp]

Runs the SDK's own pipeline(...) and StagedRunner on the same image and seed and compares every Gaussian attribute
and the predicted camera. A second StagedRunner run separates wrapper bugs from GPU nondeterminism."""
import argparse
import os

import torch

import idol_compress  # noqa: F401
from idol_compress import load_config
from idol_compress.env import REPO_ROOT
from idol_compress.loading import load_pipeline
from idol_compress.runner import StagedRunner

ATTRS = ('xyz', 'features_dc', 'scaling', 'rotation', 'opacity')


def max_diff(a, b) -> dict:
    diffs = {k: (getattr(a.gaussian, k) - getattr(b.gaussian, k)).abs().max().item() for k in ATTRS}
    diffs['camera'] = max(abs(a.camera[k] - b.camera[k]) for k in a.camera)
    return diffs


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--config', default=os.path.join(REPO_ROOT, 'configs', 'dev_stub.yaml'))
    parser.add_argument('--image', default=os.path.join(REPO_ROOT, 'third_party', 'idol-sdk', 'demo', 'examples',
                                                        'nb-armchair.webp'))
    args = parser.parse_args()

    config = load_config(args.config)
    gen = config.generation
    pipe = load_pipeline(config)
    runner = StagedRunner(pipe)
    runner(args.image, gen)  # warm-up: torch.compile

    ours, report = runner(args.image, gen)
    ours_again, _ = runner(args.image, gen)
    sdk = pipe(args.image, mode=gen.mode, seed=gen.seed, steps=gen.steps, cfg_strength=gen.cfg_strength,
               rescale_t=gen.rescale_t, num_gaussians=gen.num_gaussians, crop_margin=gen.crop_margin)

    vs_sdk, vs_self = max_diff(ours, sdk), max_diff(ours, ours_again)
    print(f'{"attribute":12s} {"runner vs SDK":>14s} {"runner vs runner":>17s}')
    for k in vs_sdk:
        print(f'{k:12s} {vs_sdk[k]:14.3g} {vs_self[k]:17.3g}')
    identical = all(v == 0 for v in vs_sdk.values())
    print('stage seconds:', {k: round(v, 2) for k, v in report.seconds.items()})
    print('RESULT:', 'identical to the SDK' if identical else 'DIFFERENT from the SDK')
    raise SystemExit(0 if identical else 1)


if __name__ == '__main__':
    main()
