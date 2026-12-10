"""Wrappers around the unmodified idol-sdk (third_party/idol-sdk): configs, staged timing, compression."""
from . import env

env.configure()  # before anything imports torch._inductor

from .config import RunConfig, load_config  # noqa: E402
