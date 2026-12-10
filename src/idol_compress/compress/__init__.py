"""Training-free compression, applied to a loaded IdolPipeline in place (dtype casts, layer swaps). The SDK source is
never edited; each method changes the model objects it built.

A run config lists methods in order:

  compress:
    - method: precision        # number format of the transformer blocks, cuBLAS fp16 accumulation (precision.py)
      dit: bf16
    - method: quantize         # 8-bit linear layers in the DiT blocks (quantize.py)
      format: int8

(1-5) `distilled` loads a step-distilled student's DiT weights (distilled.py); it goes first in the list.

Methods that only matter while the DiT samples (a global torch flag) register a context manager in
pipe.compress_sampling_contexts; StagedRunner enters them around the denoise stage only."""
from contextlib import ExitStack, contextmanager

from . import distilled, precision, quantize

METHODS = {
    'precision': precision.apply,
    'quantize': quantize.apply,
    'distilled': distilled.apply,
}


def apply(pipe, specs: list) -> list:
    """-> one line per applied method describing what changed"""
    pipe.compress_sampling_contexts = []
    applied = []
    for spec in specs:
        spec = dict(spec)
        method = spec.pop('method', None)
        if method not in METHODS:
            raise ValueError(f'compress: unknown method {method!r}; expected one of {sorted(METHODS)}')
        applied.append(f'{method}: {METHODS[method](pipe, **spec)}')
    return applied


@contextmanager
def sampling_contexts(pipe):
    with ExitStack() as stack:
        for factory in getattr(pipe, 'compress_sampling_contexts', []):
            stack.enter_context(factory())
        yield
