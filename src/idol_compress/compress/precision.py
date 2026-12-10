"""Number format of the transformer blocks.

What the original already does (idol-sdk): the Linear layers inside every transformer block are stored and run in
fp16 (DiT: 24 joint + 2 + 2 refiner blocks; both decoders), while embeddings, norms, the RePo position layers and
the output layers stay fp32 (TF32 matmuls while sampling). Attention runs in fp16 on cuDNN. So "FP32 -> FP16" is
already done; the options here measure what it bought and what is left:

  dit / decoders: fp32 | fp16 | bf16   cast the block Linear layers and the blocks' working dtype.
                  fp32 = the cost of no half precision (attention then falls back from cuDNN to the
                  memory-efficient kernel, which supports fp32). bf16 = same speed as fp16 on tensor cores, wider
                  range (no overflow) but 3 fewer mantissa bits.
  fp16_accumulate: true                 let cuBLAS accumulate fp16 matmuls in fp16 instead of fp32 (GeForce cards
                  run fp16-accumulate at twice the rate: 1.7x on the DiT's linear layers here, see
                  scripts/bench_kernels.py). Linear layers only; attention is unchanged. Less accurate sums."""
from contextlib import contextmanager

import torch
import torch.nn as nn

from idol.models.layers import ModulatedTransformerCrossOnlyBlock, TransformerCrossBlock, UnifiedTransformerBlock

DTYPES = {'fp32': torch.float32, 'fp16': torch.float16, 'bf16': torch.bfloat16}
BLOCKS = (UnifiedTransformerBlock, TransformerCrossBlock, ModulatedTransformerCrossOnlyBlock)


def cast_blocks(model: nn.Module, dtype: torch.dtype) -> int:
    """Cast the Linear layers inside the transformer blocks (what the SDK made fp16) and the model's working dtype
    (model.dtype, used by its forward). -> number of parameters cast"""
    count = 0
    for block in model.modules():
        if isinstance(block, BLOCKS):
            for layer in block.modules():
                if isinstance(layer, nn.Linear):
                    for parameter in layer.parameters():
                        parameter.data = parameter.data.to(dtype)
                        count += parameter.numel()
    model.dtype = dtype
    return count


@contextmanager
def fp16_accumulation():
    flag = torch.backends.cuda.matmul.allow_fp16_accumulation
    torch.backends.cuda.matmul.allow_fp16_accumulation = True
    try:
        yield
    finally:
        torch.backends.cuda.matmul.allow_fp16_accumulation = flag


def apply(pipe, dit: str = None, decoders: str = None, fp16_accumulate: bool = False) -> str:
    done = []
    for name, value in (('dit', dit), ('decoders', decoders)):
        if value is not None and value not in DTYPES:
            raise ValueError(f'precision.{name}: {value!r}, expected one of {sorted(DTYPES)}')
    if dit:
        cast_blocks(pipe.denoiser, DTYPES[dit])
        if dit == 'fp32':
            pipe.cudnn_attention = False  # cuDNN attention has no fp32 kernel: use PyTorch's default choice
        done.append(f'DiT blocks {dit}')
    if decoders:
        cast_blocks(pipe.decoder, DTYPES[decoders])
        cast_blocks(pipe.decoder_gs, DTYPES[decoders])
        done.append(f'decoder blocks {decoders}')
    if fp16_accumulate:
        if (dit or 'fp16') != 'fp16':
            raise ValueError('precision.fp16_accumulate needs fp16 DiT blocks')
        pipe.compress_sampling_contexts.append(fp16_accumulation)
        done.append('fp16 accumulation in DiT matmuls')
    return ', '.join(done) or 'nothing'
