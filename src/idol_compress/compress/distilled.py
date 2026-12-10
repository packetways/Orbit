"""Load a distilled student's DiT weights (scripts/distill.py) in place of the original's.

  compress:
    - method: distilled
      checkpoint: .cache/distill/runs/k10/student.safetensors   # relative paths are from the repo root

The student was trained for a fixed number of steps with the guidance baked in, so the config must also set
generation.steps to that number and generation.cfg_strength to 0 (one forward per step). Put this method first:
methods that swap layers (quantize) must see the student's weights."""
import os

from ..distill.student import read_student
from ..env import REPO_ROOT


def apply(pipe, checkpoint: str) -> str:
    path = os.path.normpath(checkpoint if os.path.isabs(checkpoint) else os.path.join(REPO_ROOT, checkpoint))
    if not os.path.isfile(path):
        raise FileNotFoundError(f'compress distilled: {path} not found (README.md says how to download it; '
                                'scripts/distill.py writes it)')
    state, meta = read_student(path)
    try:
        pipe.denoiser.load_state_dict(state, strict=True)  # in place: the compiled forward keeps working
    except RuntimeError as error:
        raise ValueError('compress distilled: the DiT no longer has its original layers; list `distilled` before '
                         f'methods that swap layers (quantize). ({str(error).splitlines()[0]})') from error
    pipe.distilled = meta
    return (f'DiT weights from {os.path.relpath(path, REPO_ROOT)} (student for {meta["student_steps"]} steps, '
            f'guidance {meta["cfg_strength"]} baked in, {meta["iterations"]} iterations): '
            f'set generation.steps: {meta["student_steps"]} and generation.cfg_strength: 0')
