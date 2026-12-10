"""Turn Meta's DINOv3 ViT-H+/16 download (.pth) into the folder Idol loads, and check that nothing changed.

usage:
  python scripts/convert_dinov3.py path\\to\\dinov3_vith16plus_pretrain_lvd1689m-7c1da9a5.pth
  python scripts/convert_dinov3.py --selftest      (no download needed: Meta's model with random weights)

Why: our Hugging Face request for facebook/dinov3-vith16plus-pretrain-lvd1689m was rejected, and Meta's own form
gives the same weights in the layout of Meta's code. idol_compress/dinov3_meta.py renames them to the transformers
layout; the folder (default .cache/dinov3-vith16plus) is what configs/baseline.yaml points encoders.dinov3 at.

The check runs Meta's own model (its code from github.com/facebookresearch/dinov3, cloned to .cache/src/dinov3)
and the converted folder, loaded the way the SDK loads it (AutoModel.from_pretrained), on the same image in fp32,
and compares every output token. --selftest does the same with random weights (all of them perturbed, so every
parameter matters) on a non-square image (catches a swapped height/width in the position encoding)."""
import argparse
import os
import sys
import time

import torch
from idol_compress import dinov3_meta
from idol_compress.env import CACHE_DIR, REPO_ROOT

DEFAULT_OUT = os.path.join(CACHE_DIR, 'dinov3-vith16plus')
DEFAULT_REPO = os.path.join(CACHE_DIR, 'src', 'dinov3')
IMAGE = os.path.join(REPO_ROOT, 'third_party', 'idol-sdk', 'demo', 'examples', 'nb-armchair.webp')
# fp32 on both sides; the two implementations order a few sums differently, so tiny differences remain
TOLERANCE = 1e-3


def normalised(image: torch.Tensor) -> torch.Tensor:
    """[B, 3, H, W] in [0, 1] -> ImageNet-normalised, as idol/conditioning.py does before DINOv3."""
    mean = torch.tensor((0.485, 0.456, 0.406)).view(1, 3, 1, 1)
    std = torch.tensor((0.229, 0.224, 0.225)).view(1, 3, 1, 1)
    return (image - mean) / std


def demo_image(size: int = 1024) -> torch.Tensor:
    """The SDK's example image at Idol's input size (RGB on white; Idol's own preprocessing is not needed to
    compare two encoders)."""
    import numpy as np
    from PIL import Image

    image = Image.open(IMAGE).convert('RGBA')
    canvas = Image.new('RGBA', image.size, (255, 255, 255, 255))
    canvas.alpha_composite(image)
    rgb = canvas.convert('RGB').resize((size, size), Image.BICUBIC)
    return torch.from_numpy(np.asarray(rgb).copy()).permute(2, 0, 1)[None].float() / 255


def report(stats: dict) -> bool:
    ok = stats['max_abs'] <= TOLERANCE
    print(f'  tokens {stats["shape"]}  max |diff| {stats["max_abs"]:.2e}  mean |diff| {stats["mean_abs"]:.2e}  '
          f'(token RMS {stats["ref_rms"]:.2f}, tolerance {TOLERANCE:.0e})  -> {"same" if ok else "DIFFERENT"}')
    return ok


def selftest(repo: str, device: str) -> bool:
    torch.manual_seed(0)
    t = time.perf_counter()
    meta = dinov3_meta.meta_model(repo)
    with torch.no_grad():  # Meta's init leaves layer scales at 1e-5 (blocks nearly skipped): perturb everything
        for name, p in meta.named_parameters():
            if name.endswith('.gamma'):
                p.uniform_(0.5, 1.5)
            else:
                p.add_(torch.randn_like(p) * 0.02)
    hf = dinov3_meta.build_model(meta.state_dict())
    print(f'random Meta model and its conversion built in {time.perf_counter() - t:.0f}s')
    image = normalised(torch.rand(2, 3, 256, 384, generator=torch.Generator().manual_seed(1)))
    return report(dinov3_meta.compare(meta.to(device), hf.to(device), image.to(device)))


def check(pth: str, out: str, repo: str, device: str) -> bool:
    from transformers import AutoModel

    weights = dinov3_meta.load_meta(pth)
    image = normalised(demo_image()).to(device)
    hf = AutoModel.from_pretrained(out, dtype=torch.float32).eval().to(device)
    print('checking: Meta model with the downloaded weights vs the converted folder (fp32, example image, '
          'both with fp32 RoPE periods)')
    meta = dinov3_meta.meta_model(repo, weights).to(device)
    ok = report(dinov3_meta.compare(meta, hf, image))
    # for the record: Meta's model as loaded from the file keeps its bf16-rounded periods; the Hub model (what Idol
    # was trained with, and this folder) does not. Not an error of the conversion.
    meta.load_state_dict({'rope_embed.periods': weights['rope_embed.periods']}, strict=False)
    stats = dinov3_meta.compare(meta, hf, image)
    print(f'  for reference, Meta model with the file\'s bf16 periods: max |diff| {stats["max_abs"]:.2e}, '
          f'mean |diff| {stats["mean_abs"]:.2e} (the Hub model has the same gap)')
    return ok


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('pth', nargs='?', help=f'Meta download, normally {dinov3_meta.PTH_NAME}')
    parser.add_argument('--out', default=DEFAULT_OUT, help='folder to write (default .cache/dinov3-vith16plus)')
    parser.add_argument('--dinov3_repo', default=DEFAULT_REPO, help='facebookresearch/dinov3 checkout, for checks')
    parser.add_argument('--no_check', action='store_true', help='skip the comparison with Meta\'s model')
    parser.add_argument('--selftest', action='store_true', help='random weights, no download needed')
    args = parser.parse_args()
    device = 'cuda' if torch.cuda.is_available() else 'cpu'
    if not args.selftest and not args.pth:
        parser.error('give the .pth from Meta, or --selftest')
    if (args.selftest or not args.no_check) and not os.path.isdir(os.path.join(args.dinov3_repo, 'dinov3')):
        sys.exit(f'Meta code not found at {args.dinov3_repo}: '
                 f'git clone https://github.com/facebookresearch/dinov3 {args.dinov3_repo}  (or --no_check)')
    if args.selftest:
        sys.exit(0 if selftest(args.dinov3_repo, device) else 1)

    t = time.perf_counter()
    record = dinov3_meta.convert(args.pth, args.out)
    print(f'wrote {args.out} in {time.perf_counter() - t:.0f}s: {record["parameters"] / 1e6:.1f}M parameters, '
          f'sha256 {record["sha256"][:16]}...')
    if not args.no_check and not check(args.pth, args.out, args.dinov3_repo, device):
        sys.exit('the converted model does not match Meta\'s: do not use it')
    if os.path.normpath(os.path.abspath(args.out)) == os.path.normpath(DEFAULT_OUT):
        print('\nready: configs/baseline.yaml loads DINOv3 from .cache/dinov3-vith16plus')
    else:
        print(f'\nready: point encoders.dinov3 of your config at {os.path.abspath(args.out)}')


if __name__ == '__main__':
    main()
