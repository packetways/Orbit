"""8-bit linear layers in the DiT's transformer blocks (qkv, attention output, MLP up/down: 99% of the DiT's weights).

  format: int8 | fp8          int8: integers with a scale; fp8: e4m3 floats (8 bits, more range, less precision)
  activations: dynamic | none
      dynamic  "W8A8": each call also quantizes the layer input (one scale per token, computed on the fly) and
               runs the matmul on 8-bit tensor cores. On this GPU int8 is 3.0x and fp8 2.0x the fp16 matmul
               (scripts/bench_kernels.py), but only the linear layers get faster: attention (the larger share of
               the DiT's time) stays fp16.
      none     "weight-only": weights are stored in 8 bits and expanded to fp16 just before each matmul. Halves
               the DiT's weight memory; the matmul itself is unchanged, so no speed-up (slightly slower).

Weights use one scale per output channel (symmetric, absmax): w ~ q * s. No calibration data and no training.
The 8-bit matmul is a Triton kernel with the scaling fused in (kernels.py); the activation quantization is plain
PyTorch, which the SDK's torch.compile fuses with the preceding norm. Works on Windows (triton-windows)."""
import torch
import torch.nn as nn
import torch.nn.functional as F

from idol.models.layers import UnifiedTransformerBlock

from .kernels import check_shapes, mm8

FORMATS = {'int8': (torch.int8, 127.0), 'fp8': (torch.float8_e4m3fn, 448.0)}


def _quantize(x: torch.Tensor, fmt: str, dim: int = -1):
    """Symmetric absmax quantization along `dim` -> (values in the 8-bit format, fp32 scales with dim kept)."""
    dtype, top = FORMATS[fmt]
    scale = x.float().abs().amax(dim, keepdim=True).clamp_min(1e-12) / top
    q = x.float() / scale
    q = q.round().clamp(-top, top) if fmt == 'int8' else q.clamp(-top, top)
    return q.to(dtype), scale


class QuantLinear(nn.Module):
    def __init__(self, linear: nn.Linear, fmt: str, activations: str):
        super().__init__()
        self.fmt, self.activations = fmt, activations
        self.in_features, self.out_features = linear.in_features, linear.out_features
        self.out_dtype = linear.weight.dtype
        if activations == 'dynamic':
            check_shapes(self.in_features)
        q, scale = _quantize(linear.weight.detach(), fmt)                 # [out, in], [out, 1]
        self.register_buffer('weight_q', q.contiguous())
        self.register_buffer('weight_scale', scale.view(-1).contiguous())  # [out]
        self.register_buffer('bias', None if linear.bias is None else linear.bias.detach().clone())

    def extra_repr(self) -> str:
        return f'{self.in_features}, {self.out_features}, format={self.fmt}, activations={self.activations}'

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        shape = x.shape
        x2 = x.reshape(-1, shape[-1])
        if self.activations == 'none':  # expand the weights to the input's format, then an ordinary matmul
            w = self.weight_q.to(x.dtype) * self.weight_scale[:, None].to(x.dtype)
            out = F.linear(x2, w, None if self.bias is None else self.bias.to(x.dtype))
        else:
            xq, x_scale = _quantize(x2, self.fmt)                             # per token: [M, in], [M, 1]
            out = mm8(xq, self.weight_q, x_scale.view(-1), self.weight_scale, self.bias, self.out_dtype)
        return out.reshape(*shape[:-1], self.out_features)


def apply(pipe, format: str = 'int8', activations: str = 'dynamic') -> str:
    if format not in FORMATS:
        raise ValueError(f'quantize.format: {format!r}, expected one of {sorted(FORMATS)}')
    if activations not in ('dynamic', 'none'):
        raise ValueError(f"quantize.activations: {activations!r}, expected 'dynamic' or 'none'")
    swapped = 0
    for block in pipe.denoiser.modules():
        if not isinstance(block, UnifiedTransformerBlock):
            continue
        for parent in list(block.modules()):
            for name, child in list(parent.named_children()):
                if isinstance(child, nn.Linear):
                    setattr(parent, name, QuantLinear(child, format, activations))
                    swapped += 1
    torch.cuda.empty_cache()
    kind = 'W8A8 (8-bit matmul)' if activations == 'dynamic' else 'weight-only'
    return f'{swapped} DiT linear layers -> {format} {kind}'
