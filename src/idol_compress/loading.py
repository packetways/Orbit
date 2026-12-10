"""Build an idol-sdk IdolPipeline from a RunConfig, through the SDK's public API only, then apply the config's
compression methods to the loaded models (compress/)."""
import os

from idol import IdolPipeline
from idol.conditioning import DTYPES

from . import compress
from .config import RunConfig
from .env import REPO_ROOT
from .samplers import SAMPLERS
from .stub_encoder import StubDinov3


def dinov3_source(value: str, dtype: str):
    """encoders.dinov3 -> what IdolPipeline takes: a Hub repo id, a local folder (relative paths are from the repo
    root, e.g. .cache/dinov3-vith16plus made by scripts/convert_dinov3.py), or the stub ("stub", "stub:random")."""
    if value.startswith('stub'):
        return StubDinov3(fill=value.partition(':')[2] or 'zeros').to(DTYPES[dtype])
    folder = os.path.normpath(value if os.path.isabs(value) else os.path.join(REPO_ROOT, value))
    if os.path.isdir(folder):
        return folder
    if value.startswith('.') or os.path.isabs(value) or '\\' in value:  # a path (a Hub id is never one of these)
        raise FileNotFoundError(f'encoders.dinov3: folder {folder} not found. Convert Meta\'s download into it first: '
                                f'python scripts/convert_dinov3.py <dinov3_vith16plus_...pth> (docs/setup-windows.md)')
    return value


def load_pipeline(config: RunConfig, log=print) -> IdolPipeline:
    if config.generation.sampler not in SAMPLERS:  # fail before the minute-long load
        raise ValueError(f'generation.sampler: {config.generation.sampler!r}, expected one of {SAMPLERS}')
    enc = config.encoders
    dinov3 = dinov3_source(enc.dinov3, enc.dinov3_dtype)
    pipe = IdolPipeline.from_pretrained(config.weights, device=config.runtime.device,
                                        dinov3_dtype=enc.dinov3_dtype, optimize=config.runtime.optimize,
                                        image_encoders={'dinov3': dinov3, 'flux2_vae': enc.flux2_vae})
    pipe.compress_applied = compress.apply(pipe, config.compress)
    for line in pipe.compress_applied:
        log(f'  compress {line}')
    return pipe
