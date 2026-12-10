"""Throughput of the DiT's two kinds of heavy work on this GPU, per number format: which precision can make it faster?

usage: python scripts/bench_kernels.py [--csv results/csv/kernels.csv]

The DiT runs 12,294 tokens (8192 latent + 4101 image + 1 camera) x 2 (classifier-free guidance as one batch) through
28 transformer blocks. Per block:
  linear layers  qkv 1024->3072, out 1024->1024, MLP 1024->4096->1024   (M = 24,588 rows)
  attention      16 heads x 64 channels over 12,294 tokens             (batch 2)
Each variant is timed with CUDA events after warm-up; TFLOPS = useful multiply-adds x 2 / time."""
import argparse
import csv
import os

import torch
import torch.nn.functional as F
from torch.nn.attention import SDPBackend, sdpa_kernel

import idol_compress  # noqa: F401
from idol_compress.compress.kernels import mm8
from idol_compress.env import REPO_ROOT

TOKENS, BATCH, WIDTH, HEADS, HEAD_DIM = 12294, 2, 1024, 16, 64
M = TOKENS * BATCH
LINEARS = {'qkv': (WIDTH, 3 * WIDTH), 'out': (WIDTH, WIDTH), 'mlp_up': (WIDTH, 4 * WIDTH), 'mlp_down': (4 * WIDTH, WIDTH)}


def timeit(fn, warmup=5, iters=20) -> float:
    for _ in range(warmup):
        fn()
    torch.cuda.synchronize()
    start, end = torch.cuda.Event(enable_timing=True), torch.cuda.Event(enable_timing=True)
    start.record()
    for _ in range(iters):
        fn()
    end.record()
    torch.cuda.synchronize()
    return start.elapsed_time(end) / iters / 1000


def linear_variants(k: int, n: int) -> dict:
    """Each returns a zero-argument function computing x[M, k] @ w[k, n] in one number format."""
    x32, w32 = torch.randn(M, k, device='cuda'), torch.randn(k, n, device='cuda') / k ** 0.5
    x16, w16 = x32.half(), w32.half()
    xb, wb = x32.bfloat16(), w32.bfloat16()
    x8 = (x32 * 20).round().clamp(-127, 127).to(torch.int8)
    w8 = (w32 * 400).round().clamp(-127, 127).to(torch.int8).t().contiguous().t()  # column-major for _int_mm
    xf8 = x32.to(torch.float8_e4m3fn)
    wf8 = w32.to(torch.float8_e4m3fn).t().contiguous().t()                           # column-major for _scaled_mm
    one = torch.ones((), device='cuda')
    row_scale, col_scale = torch.rand(M, device='cuda') / 400, torch.rand(n, device='cuda') / 400
    variants = {
        'fp32 (TF32)': lambda: x32 @ w32,
        'fp16 (fp32 accumulate)': lambda: x16 @ w16,
        'bf16 (fp32 accumulate)': lambda: xb @ wb,
        # torch's own 8-bit matmuls: raw int32 result / one scale for the whole tensor (not usable as they are)
        'int8 torch._int_mm': lambda: torch._int_mm(x8, w8),
        'fp8 torch._scaled_mm': lambda: torch._scaled_mm(xf8, wf8, scale_a=one, scale_b=one, out_dtype=torch.bfloat16),
        # what compress/quantize.py runs: per-token x per-channel scales and the fp16 output fused in (kernels.py)
        'int8 W8A8 (ours, mm8)': lambda: mm8(x8, w8.t(), row_scale, col_scale, None, torch.float16),
        'fp8 W8A8 (ours, mm8)': lambda: mm8(xf8, wf8.t(), row_scale, col_scale, None, torch.float16),
    }

    def fp16_acc():
        torch.backends.cuda.matmul.allow_fp16_accumulation = True
        try:
            return x16 @ w16
        finally:
            torch.backends.cuda.matmul.allow_fp16_accumulation = False
    variants['fp16 (fp16 accumulate)'] = fp16_acc
    return variants


def attention_variants() -> dict:
    q32 = torch.randn(BATCH, HEADS, TOKENS, HEAD_DIM, device='cuda')
    out = {}
    for dtype, name in ((torch.float16, 'fp16'), (torch.bfloat16, 'bf16')):
        q, k, v = (q32.to(dtype) for _ in range(3))
        for backend, label in ((SDPBackend.CUDNN_ATTENTION, 'cuDNN'), (SDPBackend.EFFICIENT_ATTENTION, 'mem-efficient')):
            def run(q=q, k=k, v=v, backend=backend):
                with sdpa_kernel(backend):
                    return F.scaled_dot_product_attention(q, k, v)
            out[f'{name} {label}'] = run
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--csv', default=os.path.join(REPO_ROOT, 'results', 'csv', 'kernels.csv'))
    args = parser.parse_args()
    torch.backends.cuda.matmul.allow_tf32 = True
    rows = []
    print(f'{torch.cuda.get_device_name()}  torch {torch.__version__}\n')

    print(f'linear layers, M = {M} rows (one DiT block, both CFG branches)')
    totals = {}
    for layer, (k, n) in LINEARS.items():
        for variant, fn in linear_variants(k, n).items():
            try:
                seconds = timeit(fn)
            except RuntimeError as e:
                print(f'  {layer:9s} {variant:28s} unsupported: {str(e).splitlines()[0][:80]}')
                continue
            tflops = 2 * M * k * n / seconds / 1e12
            totals[variant] = totals.get(variant, 0.0) + seconds
            rows.append({'kind': 'linear', 'shape': f'{layer} {M}x{k}x{n}', 'variant': variant,
                         'ms': round(seconds * 1e3, 3), 'tflops': round(tflops, 1)})
            print(f'  {layer:9s} {variant:28s} {seconds * 1e3:7.2f} ms  {tflops:6.1f} TFLOPS')
    print('\n  per block (4 linear layers):')
    base = totals.get('fp16 (fp32 accumulate)')
    for variant, seconds in totals.items():
        print(f'    {variant:28s} {seconds * 1e3:7.2f} ms  x{base / seconds:.2f} vs original fp16')

    print(f'\nattention, {BATCH} x {HEADS} heads x {TOKENS} tokens x {HEAD_DIM}')
    flops = 4 * BATCH * HEADS * TOKENS ** 2 * HEAD_DIM
    for variant, fn in attention_variants().items():
        try:
            seconds = timeit(fn, warmup=3, iters=10)
        except RuntimeError as e:
            print(f'  {variant:28s} unsupported: {str(e).splitlines()[0][:80]}')
            continue
        rows.append({'kind': 'attention', 'shape': f'{BATCH}x{HEADS}x{TOKENS}x{HEAD_DIM}', 'variant': variant,
                     'ms': round(seconds * 1e3, 3), 'tflops': round(flops / seconds / 1e12, 1)})
        print(f'  {variant:28s} {seconds * 1e3:7.2f} ms  {flops / seconds / 1e12:6.1f} TFLOPS')

    os.makedirs(os.path.dirname(args.csv), exist_ok=True)
    with open(args.csv, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=['kind', 'shape', 'variant', 'ms', 'tflops'])
        writer.writeheader()
        writer.writerows(rows)
    print(f'\n-> {args.csv}')


if __name__ == '__main__':
    main()
