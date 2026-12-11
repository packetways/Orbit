# The parameter name mapping follows transformers' convert_dinov3_vit_to_hf.py:
# Copyright 2025 The HuggingFace Team. All rights reserved. Licensed under the Apache License, Version 2.0.
"""DINOv3 ViT-H+/16 from Meta's own release (.pth), turned into the folder Idol loads.

Idol loads DINOv3 with transformers' AutoModel from the gated Hub repo facebook/dinov3-vith16plus-pretrain-lvd1689m.
Meta's download form gives the same weights as dinov3_vith16plus_pretrain_lvd1689m-7c1da9a5.pth, in the parameter
layout of Meta's own code (github.com/facebookresearch/dinov3). convert() renames them to the transformers layout,
following the converter transformers used to build that Hub repo (transformers/models/dinov3_vit/
convert_dinov3_vit_to_hf.py), and saves a folder (config.json + model.safetensors). IdolPipeline accepts a local
folder in place of a repo id, so the unmodified SDK then loads it exactly as it loads the Hub repo.

What changes between the two layouts (weights are only renamed or split):
  blocks.N.attn.qkv         one [3*1280, 1280] matrix -> q_proj, k_proj, v_proj
  qkv.bias                  Meta uses bias * bias_mask; transformers has no key bias (key_bias=False). The bias that
                            is actually used (bias * mask) is stored, after checking its key third is zero.
                            In the released ViT-H+ file the biases and the masks are all zero.
  blocks.N.mlp.w1, w2, w3   SwiGLU: silu(w1 x) * (w2 x) -> w3   =  gate_proj, up_proj, down_proj
  rope_embed.periods        not stored: transformers computes them in fp32 from rope_theta=100. The released file
                            holds them rounded to bf16 (1.3359 for 100**(1/16) = 1.3335), so Meta's model loaded
                            from the file differs slightly from the Hub model; Idol was trained with the Hub model,
                            and this folder is the Hub model. check_periods() makes sure the file's values are
                            these periods (up to bf16 rounding), i.e. that the RoPE settings agree.
"""
import hashlib
import json
import os
import re

import torch

PTH_NAME = 'dinov3_vith16plus_pretrain_lvd1689m-7c1da9a5.pth'
HUB_REPO = 'facebook/dinov3-vith16plus-pretrain-lvd1689m'
# The converter's get_dinov3_config('vith16plus_lvd1689m'); every other DINOv3ViTConfig field keeps its default
# (rope_theta 100, layerscale, query/value bias on, key bias off, layer_norm_eps 1e-5, pos_embed_rescale 2.0).
CONFIG = dict(patch_size=16, hidden_size=1280, intermediate_size=5120, num_hidden_layers=32, num_attention_heads=20,
              num_register_tokens=4, use_gated_mlp=True, hidden_act='silu')

_RENAMES = [  # Meta name -> transformers name (anchored, first match wins)
    (r'cls_token', 'embeddings.cls_token'),
    (r'mask_token', 'embeddings.mask_token'),
    (r'storage_tokens', 'embeddings.register_tokens'),
    (r'patch_embed\.proj\.(weight|bias)', r'embeddings.patch_embeddings.\1'),
    (r'norm\.(weight|bias)', r'norm.\1'),
    (r'blocks\.(\d+)\.norm([12])\.(weight|bias)', r'model.layer.\1.norm\2.\3'),
    (r'blocks\.(\d+)\.attn\.proj\.(weight|bias)', r'model.layer.\1.attention.o_proj.\2'),
    (r'blocks\.(\d+)\.ls([12])\.gamma', r'model.layer.\1.layer_scale\2.lambda1'),
    (r'blocks\.(\d+)\.mlp\.w1\.(weight|bias)', r'model.layer.\1.mlp.gate_proj.\2'),
    (r'blocks\.(\d+)\.mlp\.w2\.(weight|bias)', r'model.layer.\1.mlp.up_proj.\2'),
    (r'blocks\.(\d+)\.mlp\.w3\.(weight|bias)', r'model.layer.\1.mlp.down_proj.\2'),
]
_DROPPED = re.compile(r'rope_embed\.periods|blocks\.\d+\.attn\.qkv\.bias_mask')


def convert_state_dict(meta: dict) -> dict:
    """Meta's state dict -> transformers' DINOv3ViTModel state dict. Unknown names are errors, not skipped."""
    out, unknown = {}, []
    for name, tensor in meta.items():
        qkv = re.fullmatch(r'blocks\.(\d+)\.attn\.qkv\.(weight|bias)', name)
        if qkv:
            block, kind = qkv.groups()
            prefix = f'model.layer.{block}.attention'
            if kind == 'weight':
                q, k, v = tensor.chunk(3, dim=0)
                out[f'{prefix}.q_proj.weight'], out[f'{prefix}.k_proj.weight'], out[f'{prefix}.v_proj.weight'] = q, k, v
            else:
                mask = meta.get(f'blocks.{block}.attn.qkv.bias_mask')
                used = tensor * mask.to(tensor.dtype) if mask is not None else tensor  # what Meta's forward adds
                q, k, v = used.chunk(3, dim=0)
                if k.abs().max() > 0:
                    raise ValueError(f'blocks.{block}: the key bias in use is not zero; transformers has no key bias')
                out[f'{prefix}.q_proj.bias'], out[f'{prefix}.v_proj.bias'] = q, v
            continue
        if _DROPPED.fullmatch(name):
            continue
        for pattern, replacement in _RENAMES:
            if re.fullmatch(pattern, name):
                out[re.sub(pattern, replacement, name)] = tensor
                break
        else:
            unknown.append(name)
    if unknown:
        raise ValueError(f'parameters this converter does not know: {unknown[:8]}{" ..." if len(unknown) > 8 else ""}')
    out['embeddings.mask_token'] = out['embeddings.mask_token'].reshape(1, 1, -1)  # Meta: [1, 1280]
    return out


def exact_periods() -> torch.Tensor:
    """The RoPE periods of ViT-H+/16 in fp32, as both Meta's code and transformers compute them (base 100,
    head dim 64): 100 ** (2i / 32), i = 0..15."""
    head = CONFIG['hidden_size'] // CONFIG['num_attention_heads']
    return 100.0 ** (2 * torch.arange(head // 4, dtype=torch.float32) / (head // 2))


def check_periods(meta: dict) -> float:
    """Largest relative gap between the file's stored periods and exact_periods(). bf16 keeps 8 significant bits,
    so rounding alone stays under 2**-8; more means the file's RoPE settings differ from this config."""
    stored = meta['rope_embed.periods'].float()
    gap = ((stored - exact_periods()).abs() / exact_periods()).max().item()
    if gap > 2 ** -8:
        raise ValueError(f'rope_embed.periods differ from base-100 periods by {gap:.1e}: not this model\'s RoPE')
    return gap


def build_model(meta_state_dict: dict):
    """A transformers DINOv3ViTModel holding Meta's weights (fp32, CPU); load is strict both ways."""
    from transformers import DINOv3ViTConfig, DINOv3ViTModel

    model = DINOv3ViTModel(DINOv3ViTConfig(**CONFIG))  # on the CPU, so the RoPE frequencies are computed for real
    model.load_state_dict(convert_state_dict(meta_state_dict), strict=True)
    return model.float().eval()


def sha256(path: str, chunk: int = 1 << 24) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def load_meta(pth: str) -> dict:
    state = torch.load(pth, map_location='cpu', mmap=True, weights_only=True)
    return state['model'] if 'model' in state else state  # Meta's files are a bare state dict; tolerate a wrapper


def convert(pth: str, out_dir: str, log=print) -> dict:
    """Meta .pth -> out_dir (config.json, model.safetensors, conversion.json). Returns the provenance record."""
    name = os.path.basename(pth)
    log(f'hashing {name} ...')
    digest = sha256(pth)
    tag = re.search(r'-([0-9a-f]{8,})\.pth$', name)  # Meta's file names end in the hash's first digits
    if tag and not digest.startswith(tag.group(1)):
        raise ValueError(f'{name}: sha256 {digest[:12]}... does not start with {tag.group(1)}; the download is damaged')
    log('converting ...')
    meta = load_meta(pth)
    period_gap = check_periods(meta)
    model = build_model(meta)
    os.makedirs(out_dir, exist_ok=True)
    model.save_pretrained(out_dir, safe_serialization=True)
    record = {'source': name, 'sha256': digest, 'hub_equivalent': HUB_REPO,
              'parameters': sum(p.numel() for p in model.parameters()),
              'rope_periods': f'file holds them rounded (max relative gap {period_gap:.1e}); '
                              'dropped, transformers computes them in fp32 like the Hub model',
              'converter': 'idol_compress/dinov3_meta.py (mapping of transformers convert_dinov3_vit_to_hf.py)'}
    with open(os.path.join(out_dir, 'conversion.json'), 'w', encoding='utf-8') as f:
        json.dump(record, f, indent=2)
    return record


def meta_model(repo_dir: str, weights=None, file_periods: bool = False):
    """Meta's own ViT-H+/16 from its code (repo_dir = a facebookresearch/dinov3 checkout), for comparisons.
    weights: a state dict, or None for Meta's random initialisation. file_periods: keep the RoPE periods loaded
    from the file (bf16-rounded) instead of recomputing them in fp32 as transformers does."""
    import sys

    if repo_dir not in sys.path:
        sys.path.insert(0, repo_dir)
    from dinov3.hub.backbones import dinov3_vith16plus

    model = dinov3_vith16plus(pretrained=False)
    if weights is not None:
        model.load_state_dict(weights, strict=True)
        if not file_periods:
            model.rope_embed._init_weights()  # Meta's own fp32 formula, the values transformers uses
    return model.float().eval()


@torch.no_grad()
def compare(meta, hf, images: torch.Tensor) -> dict:
    """Both models on the same normalised images [B, 3, H, W]: Meta's normed tokens (CLS, 4 registers, patches)
    against transformers' last_hidden_state, which is what Idol reads."""
    ref = meta.forward_features(images)
    ref = torch.cat([ref['x_norm_clstoken'][:, None], ref['x_storage_tokens'], ref['x_norm_patchtokens']], dim=1)
    got = hf(pixel_values=images).last_hidden_state
    diff = (got - ref).abs()
    return {'shape': tuple(got.shape), 'max_abs': diff.max().item(), 'mean_abs': diff.mean().item(),
            'ref_rms': ref.pow(2).mean().sqrt().item()}
