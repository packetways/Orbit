"""Teacher trajectories: the original sampler run once per (training image, seed), with every intermediate state kept.

A trajectory file (safetensors, about 38 MB) holds
  latent   [51, 8192, 16] fp32   the 3D latent at every point of the 50-step time grid (index 0 = noise, 50 = result)
  camera   [51, 1, 5]     fp32   the camera token along the same path
  times    [51]           fp64   the time grid (t = 1 -> 0, rescale_t applied)
  feature1 [4101, 1280]   fp16   DINOv3 image tokens (the teacher used them in fp32; fp16 keeps 3 significant digits)
  feature2 [4101, 128]    fp16   FLUX.2 VAE image tokens
and metadata (image, seed, steps, cfg_strength, rescale_t, ...).

The loop is exactly idol.sampler.sample_flow with batched guidance (what IdolPipeline(optimize=True) runs), so
the last state is the original's result bit for bit; states are fp32 so that the average velocity over any
interval, (x_a - x_b) / (t_a - t_b), is exact. The velocity of a single teacher step is the same formula with b = a + 1.

The random stream restarts at the seed before the image encoders, and the encoders draw the same amount of random
numbers for every image, so the same seed gives every image the same starting noise. A student trained on such
trajectories sees one noise only (2026-12-09: all 1,053 trajectories of the first run were seed 0). Hence a seed of
its own for every image (image_seed) and the starting-noise fingerprint (start_noise_key) to check it.
"""
import hashlib
import json
import os
import time

import numpy as np
import torch
from safetensors import safe_open
from safetensors.torch import save_file
from tensordict import TensorDict

from ..samplers import time_grid

FORMAT = 'idol-compress trajectory v1'


@torch.no_grad()
def record(pipe, image: str, seed: int, steps: int = 50, cfg_strength: float = 3.0, rescale_t: float = 3.0,
           mode: str = 'synthetic', crop_margin=None) -> tuple:
    """-> (tensors, metadata) of one teacher run; the same random stream as IdolPipeline.__call__ (seed set before
    the image encoders, whose FLUX.2 VAE samples its latent, then the noise)."""
    start = time.perf_counter()
    prepared = pipe.preprocess(image, mode=mode, crop_margin=crop_margin)
    pixels = torch.from_numpy(np.array(prepared)).permute(2, 0, 1).float().div(255.0)[None].to(pipe.device)
    torch.manual_seed(seed)
    cond = pipe.image_encoder(pixels)
    sample = TensorDict({
        'latent': torch.randn(1, pipe.denoiser.q_token_length, pipe.denoiser.in_channels, device=pipe.device),
        'camera': torch.randn(1, 1, pipe.denoiser.cam_channels, device=pipe.device),
    }, batch_size=1, device=pipe.device)
    neg_cond = cond.apply(torch.zeros_like)
    both_cond = torch.cat([cond, neg_cond])
    grid = time_grid(steps, rescale_t)
    states = [sample]
    with pipe._sampling_settings():  # cuDNN attention + TF32, as the SDK samples
        for i in range(steps):
            t, t_prev = grid[i], grid[i + 1]
            timestep = torch.tensor([1000 * t] * 2, device=pipe.device, dtype=torch.float32)
            both = pipe.denoiser(torch.cat([sample, sample]), timestep, both_cond)
            v = (1 + cfg_strength) * both[:1] - cfg_strength * both[1:]
            sample = sample - v * (t - t_prev)
            states.append(sample)
    tensors = {
        'latent': torch.cat([s['latent'] for s in states]).float().cpu().contiguous(),
        'camera': torch.cat([s['camera'] for s in states]).float().cpu().contiguous(),
        'times': torch.from_numpy(np.ascontiguousarray(grid, dtype=np.float64)),
        'feature1': cond['feature1'][0].half().cpu().contiguous(),
        'feature2': cond['feature2'][0].half().cpu().contiguous(),
    }
    meta = {'format': FORMAT, 'image': os.path.basename(image), 'seed': seed, 'steps': steps,
            'cfg_strength': cfg_strength, 'rescale_t': rescale_t, 'mode': mode,
            'crop_margin': crop_margin, 'seconds': round(time.perf_counter() - start, 2)}
    return tensors, meta


def save(path: str, tensors: dict, meta: dict):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + '.part'  # a run stopped half-way leaves no file that looks complete
    save_file(tensors, tmp, metadata={'meta': json.dumps(meta)})
    os.replace(tmp, path)


def file_name(image: str, seed: int) -> str:
    return f'{os.path.splitext(os.path.basename(image))[0]}_s{seed}.safetensors'


def image_seed(image: str, index: int = 0) -> int:
    """The seed of trajectory number `index` of an image: different for every image name, the same on every PC and
    run (so a stopped run finds its files again), and a valid evaluate.py seed (< 2**31) to reproduce the teacher."""
    name = os.path.splitext(os.path.basename(image))[0]
    digest = hashlib.sha256(f'{name}/{index}'.encode('utf-8')).digest()
    return int.from_bytes(digest[:4], 'little') & 0x7FFFFFFF


def start_noise_key(latent0: torch.Tensor, camera0: torch.Tensor) -> str:
    """Fingerprint of a starting noise (state 0, fp32 on the CPU): equal keys = bit-identical noise."""
    h = hashlib.sha256(latent0.contiguous().numpy().tobytes())
    h.update(camera0.contiguous().numpy().tobytes())
    return h.hexdigest()[:16]


def read_start_noise_key(path: str) -> str:
    with safe_open(path, framework='pt') as f:
        return start_noise_key(f.get_slice('latent')[0:1], f.get_slice('camera')[0:1])


def start_noises(paths: list) -> dict:
    """-> {start-noise key: [paths]}; a key with more than one path is a noise those trajectories share."""
    groups = {}
    for path in paths:
        groups.setdefault(read_start_noise_key(path), []).append(path)
    return groups


class Trajectory:
    """Reads only what a training step needs from a trajectory file (two states and the image tokens)."""

    def __init__(self, path: str):
        self.path = path
        with safe_open(path, framework='pt') as f:
            self.meta = json.loads(f.metadata()['meta'])
            self.times = f.get_tensor('times')
        if self.meta.get('format') != FORMAT:
            raise ValueError(f'{path}: not a trajectory file ({self.meta.get("format")!r})')
        self.steps = self.meta['steps']

    def load(self, indices, device) -> tuple:
        """-> ({'latent': [n, 8192, 16], 'camera': [n, 1, 5]} at the given grid indices, cond TensorDict [1]) in fp32."""
        with safe_open(self.path, framework='pt') as f:
            latent, camera = f.get_slice('latent'), f.get_slice('camera')
            states = {'latent': torch.cat([latent[i:i + 1] for i in indices]).to(device),
                      'camera': torch.cat([camera[i:i + 1] for i in indices]).to(device)}
            cond = TensorDict({'feature1': f.get_tensor('feature1')[None].to(device).float(),
                               'feature2': f.get_tensor('feature2')[None].to(device).float()}, batch_size=1)
        return states, cond
