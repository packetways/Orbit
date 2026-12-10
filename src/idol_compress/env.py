"""Process-wide settings that must be in place before torch compiles anything.

On Windows with a non-ASCII user name (C:\\Users\\홍길동), torch.compile fails: inductor passes its cache path
(%TEMP%\\torchinductor_<user>) to Triton through an environment variable and Triton's C++ side cannot decode it.
Pointing the caches at <repo>/.cache avoids it (docs/setup-windows.md). Values already set are kept."""
import os

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CACHE_DIR = os.path.join(REPO_ROOT, '.cache')


def configure() -> None:
    for key, sub in (('TORCHINDUCTOR_CACHE_DIR', 'inductor'), ('TRITON_CACHE_DIR', 'triton'), ('TRITON_HOME', '')):
        os.environ.setdefault(key, os.path.join(CACHE_DIR, sub))
