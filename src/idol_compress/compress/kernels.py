"""8-bit matmul with the dequantization fused in (Triton), for W8A8 linear layers.

out[m, n] = (sum_k a[m, k] * b[n, k]) * a_scale[m] * b_scale[n] + bias[n]

a: activations [M, K] (int8 or fp8 e4m3), one scale per row (token); b: weights [N, K] (same format), one scale per
row (output channel). Accumulates in int32 (int8) or fp32 (fp8) on 8-bit tensor cores and writes fp16/bf16 once.

Why not torch._int_mm: it returns the int32 accumulator, so a [24588, 4096] layer writes and reads 400 MB extra for
the dequantization, which ate most of the 3x tensor-core gain (measured: 1.17x for the whole layer). And
torch._scaled_mm (fp8) has no per-row scaling on this GPU (sm_120) in torch 2.11.

Registered as a torch custom op (torch.library.triton_op) so it works inside the SDK's torch.compile of the blocks."""
from typing import Optional

import torch
import triton
import triton.language as tl
from torch.library import triton_op, wrap_triton

CONFIGS = [
    triton.Config({'BLOCK_M': 128, 'BLOCK_N': 128, 'BLOCK_K': 64, 'GROUP_M': 8}, num_warps=4, num_stages=4),
    triton.Config({'BLOCK_M': 128, 'BLOCK_N': 128, 'BLOCK_K': 128, 'GROUP_M': 8}, num_warps=8, num_stages=3),
    triton.Config({'BLOCK_M': 128, 'BLOCK_N': 256, 'BLOCK_K': 64, 'GROUP_M': 8}, num_warps=8, num_stages=3),
    triton.Config({'BLOCK_M': 256, 'BLOCK_N': 128, 'BLOCK_K': 64, 'GROUP_M': 8}, num_warps=8, num_stages=3),
    triton.Config({'BLOCK_M': 64, 'BLOCK_N': 128, 'BLOCK_K': 128, 'GROUP_M': 8}, num_warps=4, num_stages=4),
]


@triton.autotune(configs=CONFIGS, key=['M', 'N', 'K', 'IS_INT8'])
@triton.jit
def _mm8_kernel(a_ptr, b_ptr, c_ptr, sa_ptr, sb_ptr, bias_ptr, M, N, K,
                stride_am, stride_ak, stride_bn, stride_bk, stride_cm, stride_cn,
                HAS_BIAS: tl.constexpr, IS_INT8: tl.constexpr,
                BLOCK_M: tl.constexpr, BLOCK_N: tl.constexpr, BLOCK_K: tl.constexpr, GROUP_M: tl.constexpr):
    # grouped tile order: neighbouring programs share rows of a / columns of b in L2
    pid = tl.program_id(0)
    num_pid_m = tl.cdiv(M, BLOCK_M)
    num_pid_n = tl.cdiv(N, BLOCK_N)
    num_pid_in_group = GROUP_M * num_pid_n
    first_pid_m = (pid // num_pid_in_group) * GROUP_M
    group_size_m = min(num_pid_m - first_pid_m, GROUP_M)
    pid_m = first_pid_m + ((pid % num_pid_in_group) % group_size_m)
    pid_n = (pid % num_pid_in_group) // group_size_m

    offs_m = pid_m * BLOCK_M + tl.arange(0, BLOCK_M)
    offs_n = pid_n * BLOCK_N + tl.arange(0, BLOCK_N)
    offs_k = tl.arange(0, BLOCK_K)
    a_ptrs = a_ptr + offs_m[:, None] * stride_am + offs_k[None, :] * stride_ak
    b_ptrs = b_ptr + offs_k[:, None] * stride_bk + offs_n[None, :] * stride_bn
    mask_m, mask_n = offs_m[:, None] < M, offs_n[None, :] < N
    if IS_INT8:
        acc = tl.zeros((BLOCK_M, BLOCK_N), dtype=tl.int32)
    else:
        acc = tl.zeros((BLOCK_M, BLOCK_N), dtype=tl.float32)
    for _ in range(0, K, BLOCK_K):  # K is a multiple of BLOCK_K (checked by the caller)
        # rows past M / columns past N load nothing; they only feed outputs that are masked out on store
        a = tl.load(a_ptrs, mask=mask_m)
        b = tl.load(b_ptrs, mask=mask_n)
        if IS_INT8:
            acc += tl.dot(a, b, out_dtype=tl.int32)
        else:
            acc += tl.dot(a, b)
        a_ptrs += BLOCK_K * stride_ak
        b_ptrs += BLOCK_K * stride_bk

    sa = tl.load(sa_ptr + offs_m, mask=offs_m < M, other=0.0)
    sb = tl.load(sb_ptr + offs_n, mask=offs_n < N, other=0.0)
    c = acc.to(tl.float32) * sa[:, None] * sb[None, :]
    if HAS_BIAS:
        c += tl.load(bias_ptr + offs_n, mask=offs_n < N, other=0.0).to(tl.float32)[None, :]
    c_ptrs = c_ptr + offs_m[:, None] * stride_cm + offs_n[None, :] * stride_cn
    tl.store(c_ptrs, c.to(c_ptr.dtype.element_ty), mask=mask_m & mask_n)


@triton_op('idol_compress::mm8', mutates_args={})
def mm8(a: torch.Tensor, b: torch.Tensor, a_scale: torch.Tensor, b_scale: torch.Tensor,
        bias: Optional[torch.Tensor], out_dtype: torch.dtype) -> torch.Tensor:
    """a [M, K], b [N, K] (int8 or float8_e4m3fn), a_scale [M] fp32, b_scale [N] fp32, bias [N] or None."""
    M, K = a.shape
    N = b.shape[0]
    c = torch.empty((M, N), device=a.device, dtype=out_dtype)

    def grid(meta):
        return (triton.cdiv(M, meta['BLOCK_M']) * triton.cdiv(N, meta['BLOCK_N']),)

    wrap_triton(_mm8_kernel)[grid](
        a, b, c, a_scale, b_scale, bias if bias is not None else a_scale, M, N, K,
        a.stride(0), a.stride(1), b.stride(0), b.stride(1), c.stride(0), c.stride(1),
        HAS_BIAS=bias is not None, IS_INT8=a.dtype == torch.int8)
    return c


def check_shapes(K: int):
    if K % 128:
        raise ValueError(f'mm8 needs the input width to be a multiple of 128, got {K}')
