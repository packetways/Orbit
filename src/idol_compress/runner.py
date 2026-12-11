"""Staged generation: exactly the computation of IdolPipeline.__call__ (idol-sdk 52e558a), split into stages that
are timed and memory-profiled one by one. The SDK itself is not modified; this module calls its parts in the same
order with the same random stream, and scripts/check_wrapper.py verifies that the output is bit-identical.

Stages
  preprocess  BiRefNet background removal + crop to 1024 x 1024 (+ CPU resizing)
  encode      DINOv3 ViT-H+ and FLUX.2 VAE encoder -> image tokens (once per image)
  denoise     the DiT, `steps` solver steps (Euler in the original), x2 with classifier-free guidance
              -> 3D latent [1, 8192, 16]
  octree      octree decoder: places num_gaussians / 32 anchor points (8 levels)
  gaussians   Gaussian decoder: 32 Gaussians per anchor"""
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Union

import numpy as np
import torch
from PIL import Image
from tensordict import TensorDict

from idol import IdolPipeline
from idol.camera import decode_camera
from idol.models import OctreeProbabilityFixedlenDecoder
from idol.pipeline import IdolOutput
from . import samplers
from .compress import sampling_contexts
from .config import GenerationConfig

STAGES = ('preprocess', 'encode', 'denoise', 'octree', 'gaussians')
GIB = 2 ** 30


@dataclass
class StageReport:
    seconds: dict = field(default_factory=dict)        # stage -> wall-clock seconds (GPU synchronised)
    peak_gib: dict = field(default_factory=dict)       # stage -> peak allocated GiB during that stage
    total_seconds: float = 0.0
    peak_allocated_gib: float = 0.0                    # max over the whole request (tensors)
    peak_reserved_gib: float = 0.0                     # what the caching allocator held (closer to nvidia-smi)

    def row(self) -> dict:
        out = {f'{s}_s': round(self.seconds[s], 4) for s in STAGES}
        out.update({f'{s}_peak_gib': round(self.peak_gib[s], 3) for s in STAGES})
        out.update(total_s=round(self.total_seconds, 4), peak_allocated_gib=round(self.peak_allocated_gib, 3),
                   peak_reserved_gib=round(self.peak_reserved_gib, 3))
        return out


class StagedRunner:
    def __init__(self, pipe: IdolPipeline):
        self.pipe = pipe
        self.cuda = pipe.device.type == 'cuda'

    def _sync(self):
        if self.cuda:
            torch.cuda.synchronize(self.pipe.device)

    @contextmanager
    def _stage(self, name: str, report: StageReport):
        self._sync()
        if self.cuda:
            torch.cuda.reset_peak_memory_stats(self.pipe.device)
        start = time.perf_counter()
        yield
        self._sync()
        report.seconds[name] = time.perf_counter() - start
        if self.cuda:
            report.peak_gib[name] = torch.cuda.max_memory_allocated(self.pipe.device) / GIB
            report.peak_reserved_gib = max(report.peak_reserved_gib,
                                           torch.cuda.max_memory_reserved(self.pipe.device) / GIB)
        else:
            report.peak_gib[name] = 0.0

    @torch.no_grad()
    def __call__(self, image: Union[str, Image.Image], gen: GenerationConfig,
                 on_encoded=None) -> tuple[IdolOutput, StageReport]:
        """on_encoded(cond): called after the encode stage with the image tokens (cond['feature1'] = DINOv3), e.g. to
        keep a feature vector (embedding.py). Its time counts in total_seconds but in no stage; it must not change cond."""
        pipe, report = self.pipe, StageReport()
        self._sync()
        start = time.perf_counter()

        with self._stage('preprocess', report):
            prepared = pipe.preprocess(image, mode=gen.mode, crop_margin=gen.crop_margin)
            pixels = torch.from_numpy(np.array(prepared)).permute(2, 0, 1).float().div(255.0)[None].to(pipe.device)

        with self._stage('encode', report):
            torch.manual_seed(gen.seed)
            cond = pipe.image_encoder(pixels)
        if on_encoded is not None:
            on_encoded(cond)

        with self._stage('denoise', report):
            noise = TensorDict({
                'latent': torch.randn(1, pipe.denoiser.q_token_length, pipe.denoiser.in_channels, device=pipe.device),
                'camera': torch.randn(1, 1, pipe.denoiser.cam_channels, device=pipe.device),
            }, batch_size=1, device=pipe.device)
            # SDK private helper: cuDNN attention + TF32 when optimize=True; then compression flags (fp16 accumulation)
            with pipe._sampling_settings(), sampling_contexts(pipe):
                sample = samplers.sample(gen.sampler, pipe.denoiser, noise, cond=cond,
                                         neg_cond=cond.apply(torch.zeros_like), steps=gen.steps,
                                         rescale_t=gen.rescale_t, cfg_strength=gen.cfg_strength,
                                         batch_cfg=pipe.optimize)

        with self._stage('octree', report):
            per_anchor = pipe.decoder_gs.rep_config['num_gaussians']
            anchors = OctreeProbabilityFixedlenDecoder.sample(
                pipe.decoder, sample['latent'], num_points=max(1, int(gen.num_gaussians) // per_anchor),
                level=pipe.config['max_voxel_level'])

        with self._stage('gaussians', report):
            gaussian = pipe.decoder_gs.to_representation(anchors, pipe.decoder_gs(anchors, sample['latent']))[0]

        report.total_seconds = time.perf_counter() - start
        report.peak_allocated_gib = max(report.peak_gib.values())
        output = IdolOutput(gaussian=gaussian, preprocessed_image=prepared,
                            camera=decode_camera(sample['camera'][0, 0]))
        return output, report
