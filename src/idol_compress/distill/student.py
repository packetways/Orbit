# forward() restates LatentSeqMMFlowModel.forward of idol-sdk (idol/models/dit.py, Speridlabs, Apache-2.0), changed so that
# blocks can be recomputed in the backward pass. That file is adapted from diffusers' transformer_wan.py:
# Copyright 2025 The Wan Team and The HuggingFace Team. All rights reserved. Licensed under the Apache License, Version 2.0.
"""The student: a copy of Idol's DiT trained to take K steps, one forward each, where the teacher takes 50 steps with
two forwards each (classifier-free guidance). Nothing in the model changes; only its weights are fine-tuned.

Training target. The teacher's path x_0 (noise) ... x_50 (result) lives on the 50-step time grid. K must divide 50,
so the student's grid (the SDK's grid for K steps, same rescale_t) is every n = 50 / K-th teacher time. The student's
step j goes from teacher state a = j n to b = (j + 1) n with one Euler step, so its velocity must equal the teacher's
average velocity over that interval:

    v_student(x_a, t_a, image) = (x_a - x_b) / (t_a - t_b)

The guidance is in the target (the teacher's states are guided), so the student runs without it: one forward per step.

Precision. The weights are kept in fp32 (Adam needs it). The transformer blocks, which the SDK runs in fp16, run under
fp16 autocast; every other layer runs in fp32 with TF32 matmuls, as when the SDK samples. At the start the training
forward therefore computes what the teacher computes. torch.amp.GradScaler keeps fp16 gradients from underflowing.

Memory. Each block's activations are recomputed in the backward pass instead of being kept (gradient checkpointing):
without it, 28 blocks over 12,294 tokens would keep about 20 GB."""
import functools
import json
import os

import torch
import torch.nn.functional as F
from safetensors.torch import load_file, save_file
from tensordict import TensorDict
from torch.utils.checkpoint import checkpoint

from idol.models import LatentSeqMMFlowModel
from idol.models.layers import RePo3DRotaryEmbedding

STUDENT_FORMAT = 'idol-compress student v1'


def weights_dir(weights: str = 'speridlabs/idol') -> str:
    if os.path.isdir(weights):
        return weights
    from huggingface_hub import snapshot_download
    return snapshot_download(weights, allow_patterns=['config.json', 'denoiser.safetensors'])


def load_denoiser(weights: str = 'speridlabs/idol') -> tuple:
    """-> (the DiT with the original weights on the CPU, {parameter name: dtype as the SDK keeps it})"""
    folder = weights_dir(weights)
    with open(os.path.join(folder, 'config.json')) as f:
        config = json.load(f)
    model = LatentSeqMMFlowModel(**config['denoiser']['args'])  # converts the block linears to fp16, as the SDK does
    model.load_state_dict(load_file(os.path.join(folder, 'denoiser.safetensors')), strict=True)
    return model, {name: tensor.dtype for name, tensor in model.state_dict().items()}


def for_training(model: LatentSeqMMFlowModel) -> LatentSeqMMFlowModel:
    """fp32 master weights; RePo layers in the real-valued form the SDK uses when it samples (optimize=True).
    model.dtype stays fp16: the forward still casts block inputs to fp16, as at inference."""
    model.float().train().requires_grad_(True)
    for module in model.modules():
        if isinstance(module, RePo3DRotaryEmbedding):
            module.real_valued = True
    return model


def speed_up(model: LatentSeqMMFlowModel):
    """What the SDK does for sampling, kept for training: torch.compile of the block and RePo forwards
    (idol.pipeline.compile_for_sampling) and cuDNN attention, whose backward is also the fastest here. One training
    step on the RTX 5060 Ti: 5.7 s eager -> 3.9 s with cuDNN attention -> 2.8 s with both (same losses).
    The first steps include compilation (1-2 minutes)."""
    from idol.models import layers
    from idol.pipeline import compile_for_sampling

    if torch.cuda.get_device_capability()[0] >= 8:  # cuDNN attention needs sm80+, as in IdolPipeline
        layers.ATTN_BACKEND = 'sdpa_cudnn'
    # one compiled graph per sequence length (8,192 / 4,101 / 12,294 tokens) x batch (1, 2 with guidance) x
    # grad mode: more than dynamo's default 8, after which it silently runs eager (2.8 -> 3.8 s per step)
    torch._dynamo.config.recompile_limit = max(torch._dynamo.config.recompile_limit, 64)
    compile_for_sampling(model)
    return model


def _block(repo, block, h, mod):
    rope = repo(h)  # fp32, as at inference (the SDK leaves the RePo layers in fp32)
    with torch.autocast('cuda', dtype=torch.float16):
        return block(h, mod=mod, rotary_emb=rope)


def forward(model: LatentSeqMMFlowModel, x: TensorDict, t: torch.Tensor, cond: TensorDict,
            recompute: bool = True) -> TensorDict:
    """LatentSeqMMFlowModel.forward (idol-sdk 52e558a, idol/models/dit.py) written out so that each RePo layer and
    its block are recomputed together in the backward pass. Same operations in the same order; check_forward()
    compares the two."""
    run = (lambda fn, *args: checkpoint(fn, *args, use_reentrant=False)) if recompute else (lambda fn, *args: fn(*args))
    z, cam = x['latent'], x['camera']
    h_x = model.input_layer(z).type(model.dtype)
    h_cond = model.cond_embedder(cond['feature1']) + model.cond_embedder2(cond['feature2'])
    h_cond = h_cond.type(model.dtype)

    t_emb = model.t_embedder(t)
    t_mod = model.adaLN_modulation(t_emb).type(model.dtype)

    h_x = h_x + model.pos_embedder(model.pos_pe).type(model.dtype)
    for repo, block in zip(model.noise_repo_layers, model.noise_refiner):
        h_x = run(functools.partial(_block, repo, block), h_x, t_mod)
    for repo, block in zip(model.context_repo_layers, model.context_refiner):
        h_cond = run(functools.partial(_block, repo, block), h_cond, None)
    h_cam = model.cam_refiner(cam).type(model.dtype)

    h = torch.cat([h_x, h_cond, h_cam], dim=1)
    for repo, block in zip(model.repo_layers, model.blocks):
        h = run(functools.partial(_block, repo, block), h, t_mod)

    h_x = h[:, :z.shape[1]].type(z.dtype)
    h_x = F.layer_norm(h_x, h_x.shape[-1:])
    h_cam = h[:, -cam.shape[1]:].type(cam.dtype)
    h_cam = F.layer_norm(h_cam, h_cam.shape[-1:])
    shift, scale = (model.shift_table + t_emb.unsqueeze(1)).chunk(2, dim=1)
    h_x = h_x * (1 + scale) + shift
    h_cam = h_cam * (1 + scale) + shift

    out = TensorDict({'latent': model.out_layer(h_x)}, batch_size=x.batch_size)
    out['camera'] = model.cam_out_layer(h_cam)
    return out


def guided(model, x, t, cond, cfg_strength: float, recompute: bool = False) -> TensorDict:
    """The teacher's guided velocity, (1 + w) v(cond) - w v(zeros), with the training forward."""
    both = forward(model, torch.cat([x, x]), torch.cat([t, t]), torch.cat([cond, cond.apply(torch.zeros_like)]),
                   recompute=recompute)
    n = x.shape[0]
    return (1 + cfg_strength) * both[:n] - cfg_strength * both[n:]


def interval(teacher_steps: int, student_steps: int, j: int) -> tuple:
    """Teacher grid indices (a, b) of the student's step j."""
    if teacher_steps % student_steps:
        raise ValueError(f'student steps {student_steps} must divide the teacher\'s {teacher_steps} '
                         f'(the student\'s time grid is then part of the teacher\'s)')
    n = teacher_steps // student_steps
    return j * n, (j + 1) * n


def batch(trajectory, intervals: list, device) -> tuple:
    """-> (inputs x_a, timesteps 1000 t_a, targets (x_a - x_b) / (t_a - t_b), cond) for the given (a, b) pairs of one
    trajectory, all fp32 on the device."""
    points = sorted({i for pair in intervals for i in pair})
    states, cond = trajectory.load(points, device)
    row = {p: k for k, p in enumerate(points)}
    a = [row[p] for p, _ in intervals]
    b = [row[q] for _, q in intervals]
    times = trajectory.times
    dt = torch.tensor([float(times[p] - times[q]) for p, q in intervals], device=device)
    x = TensorDict({'latent': states['latent'][a], 'camera': states['camera'][a]}, batch_size=len(intervals))
    target = TensorDict({key: (states[key][a] - states[key][b]) / dt.view(-1, 1, 1) for key in ('latent', 'camera')},
                        batch_size=len(intervals))
    t = torch.tensor([1000 * float(times[p]) for p, _ in intervals], device=device, dtype=torch.float32)
    return x, t, target, cond.expand(len(intervals)).contiguous() if len(intervals) > 1 else cond


def loss_terms(pred: TensorDict, target: TensorDict) -> tuple:
    """Mean squared error of the latent velocity and of the camera velocity, separately (the camera token is 5
    numbers against 131,072, so it gets its own weight)."""
    return (F.mse_loss(pred['latent'].float(), target['latent']),
            F.mse_loss(pred['camera'].float(), target['camera']))


def save_student(model, dtypes: dict, path: str, meta: dict):
    """Weights in the dtypes the SDK keeps (block linears fp16, the rest fp32), so compress method `distilled` can
    load them into IdolPipeline's DiT with load_state_dict(strict=True)."""
    state = {name: tensor.detach().to(dtypes[name]).cpu().contiguous() for name, tensor in model.state_dict().items()}
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + '.part'
    save_file(state, tmp, metadata={'meta': json.dumps({'format': STUDENT_FORMAT, **meta})})
    os.replace(tmp, path)


def read_student(path: str) -> tuple:
    from safetensors import safe_open
    with safe_open(path, framework='pt') as f:
        meta = json.loads(f.metadata()['meta'])
    if meta.get('format') != STUDENT_FORMAT:
        raise ValueError(f'{path}: not a student weights file ({meta.get("format")!r})')
    return load_file(path), meta
