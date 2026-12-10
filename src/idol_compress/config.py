"""YAML run configs. A config may `extends:` another (path relative to itself); its keys are deep-merged over the
parent's, so each variant file holds only what differs from the baseline. Unknown keys are errors, so a typo
cannot silently fall back to a default."""
import os
from dataclasses import asdict, dataclass, field, fields
from typing import Any, Optional

import yaml


@dataclass
class EncoderConfig:
    dinov3: str = 'facebook/dinov3-vith16plus-pretrain-lvd1689m'
    flux2_vae: str = 'black-forest-labs/FLUX.2-klein-4B'
    dinov3_dtype: str = 'bf16'


@dataclass
class RuntimeConfig:
    device: str = 'cuda'
    optimize: bool = True


@dataclass
class GenerationConfig:
    mode: str = 'synthetic'
    crop_margin: Optional[float] = None
    seed: int = 42
    sampler: str = 'euler'  # euler (the SDK's own loop) | heun | ab2, see samplers.py
    steps: int = 50
    cfg_strength: float = 3.0
    rescale_t: float = 3.0
    num_gaussians: int = 262144


@dataclass
class RunConfig:
    name: str
    weights: str = 'speridlabs/idol'
    encoders: EncoderConfig = field(default_factory=EncoderConfig)
    runtime: RuntimeConfig = field(default_factory=RuntimeConfig)
    generation: GenerationConfig = field(default_factory=GenerationConfig)
    compress: list = field(default_factory=list)
    source: str = ''  # the YAML file this was loaded from

    def to_dict(self) -> dict:
        return asdict(self)


def _merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for key, value in override.items():
        out[key] = _merge(out[key], value) if isinstance(value, dict) and isinstance(out.get(key), dict) else value
    return out


def _read(path: str, seen=()) -> dict:
    path = os.path.abspath(path)
    if path in seen:
        raise ValueError(f'config extends itself: {" -> ".join(seen + (path,))}')
    with open(path, encoding='utf-8') as f:
        data = yaml.safe_load(f) or {}
    parent = data.pop('extends', None)
    if parent is None:
        return data
    return _merge(_read(os.path.join(os.path.dirname(path), parent), seen + (path,)), data)


def _build(cls, data: dict, where: str):
    known = {f.name: f for f in fields(cls)}
    unknown = set(data) - set(known)
    if unknown:
        raise ValueError(f'{where}: unknown key(s) {sorted(unknown)}; expected {sorted(known)}')
    kwargs: dict[str, Any] = {}
    for name, value in data.items():
        sub = {'encoders': EncoderConfig, 'runtime': RuntimeConfig, 'generation': GenerationConfig}.get(name)
        kwargs[name] = _build(sub, value or {}, f'{where}.{name}') if cls is RunConfig and sub else value
    return cls(**kwargs)


def load_config(path: str) -> RunConfig:
    data = _read(path)
    if 'name' not in data:
        raise ValueError(f'{path}: a config needs a name')
    config = _build(RunConfig, data, os.path.basename(path))
    path = os.path.abspath(path)
    same_drive = os.path.splitdrive(path)[0].lower() == os.path.splitdrive(os.getcwd())[0].lower()
    config.source = os.path.relpath(path) if same_drive else path  # Windows has no relative path between drives
    return config
