"""A stand-in for DINOv3 ViT-H+/16, for plumbing tests before gated access (configs/dev_stub.yaml).

Same output shape as the real encoder (CLS + 4 register tokens + one token per 16x16 patch, 1280 channels), so the
unmodified idol-sdk accepts it as "a model you have already loaded".
  fill="zeros":  all-zero tokens; the object is then conditioned on the FLUX.2 VAE tokens alone
  fill="random": random tokens (fixed seed); the output is meaningless
Either way the encode time is too low and the 3D output is not Idol's. It draws from its own generator, so the
pipeline's random stream (FLUX.2 VAE sampling, the initial noise) is exactly what it is with the real encoder."""
from types import SimpleNamespace

import torch
import torch.nn as nn


class StubDinov3(nn.Module):
    hidden_size = 1280
    patch_size = 16
    extra_tokens = 5  # CLS + 4 registers

    def __init__(self, fill: str = 'zeros', seed: int = 0):
        super().__init__()
        if fill not in ('zeros', 'random'):
            raise ValueError(f'fill must be zeros or random, not {fill!r}')
        self.fill, self.seed = fill, seed
        self.dtype_anchor = nn.Parameter(torch.zeros(()), requires_grad=False)  # ImageEncoder reads the dtype here

    def forward(self, pixel_values: torch.Tensor) -> SimpleNamespace:
        batch, _, height, width = pixel_values.shape
        shape = (batch, (height // self.patch_size) * (width // self.patch_size) + self.extra_tokens,
                 self.hidden_size)
        kwargs = dict(device=pixel_values.device, dtype=self.dtype_anchor.dtype)
        if self.fill == 'zeros':
            return SimpleNamespace(last_hidden_state=torch.zeros(shape, **kwargs))
        generator = torch.Generator(device=pixel_values.device).manual_seed(self.seed)
        return SimpleNamespace(last_hidden_state=torch.randn(shape, generator=generator, **kwargs))
