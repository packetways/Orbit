"""Check that this machine can run the project: GPU, torch.compile, attention kernels, gsplat, Hugging Face access.

usage: python scripts/check_env.py

Run it first on a new PC (the teammate's, a fresh venv). Every line says what was checked and what to do if it
failed; the exit code is 1 when something required is missing."""
import importlib.util
import math
import platform
import sys
import time

import idol_compress  # noqa: F401  (ASCII cache paths for torch.compile)
import torch
import torch.nn.functional as F

results = []


def check(name, required=True):
    def wrap(fn):
        try:
            detail = fn()
            results.append((True, required, name, detail or ''))
        except Exception as e:  # report and keep going
            results.append((False, required, name, f'{type(e).__name__}: {str(e).splitlines()[0][:160]}'))
        return fn
    return wrap


@check('python / torch / CUDA')
def _():
    if not torch.cuda.is_available():
        raise RuntimeError('torch.cuda.is_available() is False: install the cu128 build of torch')
    return f'python {platform.python_version()}, torch {torch.__version__}, CUDA {torch.version.cuda}'


@check('GPU and kernels for it')
def _():
    major, minor = torch.cuda.get_device_capability(0)
    arch = f'sm_{major}{minor}'
    if arch not in torch.cuda.get_arch_list():
        raise RuntimeError(f'{arch} not in this torch build {torch.cuda.get_arch_list()}')
    free, total = torch.cuda.mem_get_info(0)
    return (f'{torch.cuda.get_device_name(0)} ({arch}), {total / 2**30:.1f} GiB, {free / 2**30:.1f} GiB free '
            f'(close other GPU programs before measuring)')


@check('torch.compile (Triton)')
def _():
    f = torch.compile(lambda x: F.gelu(x @ x.T) + 1, dynamic=False)
    x = torch.randn(256, 256, device='cuda')
    t = time.perf_counter()
    err = (f(x) - (F.gelu(x @ x.T) + 1)).abs().max().item()
    return f'compiled in {time.perf_counter() - t:.1f}s, max error {err:.1e}'


@check('attention: cuDNN kernel (used by the DiT)')
def _():
    from torch.nn.attention import SDPBackend, sdpa_kernel
    q = torch.randn(1, 16, 1024, 64, device='cuda', dtype=torch.float16)
    with sdpa_kernel(SDPBackend.CUDNN_ATTENTION):
        F.scaled_dot_product_attention(q, q, q)
    return 'ok'


@check('gsplat rasterizer (evaluation renders)')
def _():
    from gsplat import rasterization
    n = 20000
    generator = torch.Generator(device='cuda').manual_seed(0)
    p = torch.nn.functional.normalize(torch.randn(n, 3, device='cuda', generator=generator), dim=1)
    w2c = torch.eye(4, device='cuda')
    w2c[2, 3] = 2.0  # camera 2 units in front of the sphere, looking down +z
    fx = 256 / math.tan(math.radians(15))
    K = torch.tensor([[fx, 0, 256], [0, fx, 256], [0, 0, 1]], device='cuda')
    _, alpha, _ = rasterization(0.4 * p, torch.tensor([[1.0, 0, 0, 0]], device='cuda').expand(n, 4),
                                torch.full((n, 3), 0.012, device='cuda'), torch.full((n,), 0.9, device='cuda'),
                                (p + 1) / 2, w2c[None], K[None], 512, 512)
    coverage = alpha.mean().item()
    if not 0.3 < coverage < 0.7:  # a 0.4-radius sphere 2 units away with a 30 degree FOV, plus splat blur
        raise RuntimeError(f'test sphere covers {coverage:.2f} of the image, expected about 0.5')
    return f'gsplat ok, test sphere coverage {coverage:.2f}'


@check('flash-attn package (optional, not available on Windows)', required=False)
def _():
    if importlib.util.find_spec('flash_attn') is None:
        raise RuntimeError('not installed; the SDK uses PyTorch SDPA instead (same result)')
    return 'installed'


@check('Hugging Face login')
def _():
    from huggingface_hub import get_token, whoami
    if get_token() is None:
        raise RuntimeError('not logged in: run .venv\\Scripts\\hf.exe auth login')
    return f'logged in as {whoami()["name"]}'


@check('DINOv3 ViT-H+/16 (encoders.dinov3 of configs/baseline.yaml)')
def _():
    import json
    import os

    from idol_compress import load_config
    from idol_compress.env import REPO_ROOT
    from idol_compress.loading import dinov3_source

    value = load_config(os.path.join(REPO_ROOT, 'configs', 'baseline.yaml')).encoders.dinov3
    source = dinov3_source(value, 'bf16')  # raises with the conversion command when the folder is missing
    if not isinstance(source, str):
        raise RuntimeError(f'{value}: a stand-in, not the real encoder')
    if not os.path.isdir(source):  # a Hub repo id: gated, manual approval
        from huggingface_hub import auth_check
        auth_check(source)
        return f'{source}: access granted'
    missing = [f for f in ('config.json', 'model.safetensors') if not os.path.isfile(os.path.join(source, f))]
    if missing:
        raise RuntimeError(f'{value}: missing {missing}; run scripts/convert_dinov3.py again')
    record_path = os.path.join(source, 'conversion.json')
    if not os.path.isfile(record_path):
        return f'{value}: local folder'
    with open(record_path, encoding='utf-8') as f:
        record = json.load(f)
    return f'{value}: converted from {record["source"]} (sha256 {record["sha256"][:12]}...)'


@check('access: speridlabs/idol and FLUX.2-klein-4B (public)')
def _():
    from huggingface_hub import auth_check
    auth_check('speridlabs/idol')
    auth_check('black-forest-labs/FLUX.2-klein-4B')
    return 'ok'


width = max(len(r[2]) for r in results)
for ok, required, name, detail in results:
    mark = 'OK  ' if ok else ('FAIL' if required else 'skip')
    print(f'[{mark}] {name:{width}s}  {detail}')
missing = [r[2] for r in results if not r[0] and r[1]]
print('\nready' if not missing else f'\nmissing: {", ".join(missing)}')
sys.exit(1 if missing else 0)
