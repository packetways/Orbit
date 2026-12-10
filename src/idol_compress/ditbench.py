"""DiT-only timing helpers for scripts/ab_dit.py and scripts/profile_dit.py.

Loads just the denoiser of a run config (no encoders, no decoders), exactly as IdolPipeline builds it, applies the
config's compression, and times guided DiT evaluations on random conditioning. The DiT's compute does not depend on the
image (fixed token counts), so these timings are the real ones, also before DINOv3 access."""
import json
import os
import time
from types import SimpleNamespace

import torch
import torch.nn as nn
from safetensors.torch import load_file
from tensordict import TensorDict

from idol import IdolPipeline
from idol.models import LatentSeqMMFlowModel
from idol.pipeline import compile_for_sampling

from . import compress

# several variants of the same block class are compiled in one process: one graph each, keep them all
torch._dynamo.config.recompile_limit = 64
torch._dynamo.config.accumulated_recompile_limit = 512


def _weight_files(weights: str) -> tuple:
    if os.path.isdir(weights):
        return os.path.join(weights, 'config.json'), os.path.join(weights, 'denoiser.safetensors')
    from huggingface_hub import hf_hub_download
    return hf_hub_download(weights, 'config.json'), hf_hub_download(weights, 'denoiser.safetensors')


def load_dit(config, device: torch.device):
    """-> (pipe-like object with .denoiser and the sampling flags, list of applied compression lines)."""
    config_path, weights_path = _weight_files(config.weights)
    with open(config_path) as f:
        args = json.load(f)['denoiser']['args']
    dit = LatentSeqMMFlowModel(**args)
    dit.load_state_dict(load_file(weights_path), strict=True)
    dit = dit.eval().requires_grad_(False).to(device)
    optimize = config.runtime.optimize
    if optimize:
        compile_for_sampling(dit)
    # stands in for IdolPipeline: the compress methods touch denoiser (+ decoders) and set flags read while sampling
    pipe = SimpleNamespace(denoiser=dit, decoder=nn.Module(), decoder_gs=nn.Module(), optimize=optimize,
                           cudnn_attention=optimize and torch.cuda.get_device_capability(device)[0] >= 8)
    return pipe, compress.apply(pipe, config.compress)


def make_inputs(dit, device, seed: int = 0) -> tuple:
    """Random noise and conditioning of the real shapes -> (noise, cond, neg_cond)."""
    generator = torch.Generator(device=device).manual_seed(seed)

    def randn(*shape):
        return torch.randn(*shape, device=device, generator=generator)
    cond = TensorDict({'feature1': randn(1, 4101, 1280), 'feature2': randn(1, 4101, 128)}, batch_size=1,
                      device=device)
    noise = TensorDict({'latent': randn(1, dit.q_token_length, dit.in_channels),
                        'camera': randn(1, 1, dit.cam_channels)}, batch_size=1, device=device)
    return noise, cond, cond.apply(torch.zeros_like)


def _guided(pipe, x, cond, neg, t: float, cfg: float):
    """One classifier-free-guided evaluation as the SDK does it: one batch of 2 with optimize, two calls without."""
    dit = pipe.denoiser
    tt = torch.full((x.shape[0],), 1000.0 * t, device=x.device)
    if pipe.optimize:
        out = dit(torch.cat([x, x]), torch.cat([tt, tt]), torch.cat([cond, neg]))
        return (1 + cfg) * out[:1] - cfg * out[1:]
    return (1 + cfg) * dit(x, tt, cond) - cfg * dit(x, tt, neg)


def seconds_per_nfe(pipe, inputs: tuple, nfe: int, cfg: float = 3.0) -> float:
    """Wall time of `nfe` guided DiT evaluations (Euler-like updates), per evaluation."""
    noise, cond, neg = inputs
    torch.cuda.synchronize()
    start = time.perf_counter()
    with torch.no_grad(), IdolPipeline._sampling_settings(pipe), compress.sampling_contexts(pipe):
        x = noise
        for i in range(nfe):
            x = x - 0.02 * _guided(pipe, x, cond, neg, 1.0 - i / nfe, cfg)
    torch.cuda.synchronize()
    return (time.perf_counter() - start) / nfe
