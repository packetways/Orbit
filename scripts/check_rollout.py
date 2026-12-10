"""After training: does the student stay on the teacher's path when it runs on its own? (exposure-bias check)

usage:
  python scripts/check_rollout.py --student .cache/distill/runs/k10/student.safetensors --trajectories <file> ...
      [--euler 10,5]

val.csv measures the student "teacher-forced": every one of its K steps starts from the teacher's exact state x_a.
When it generates, each step starts from its own previous result instead, so errors can pile up (exposure bias).
For each trajectory (the teacher's image tokens and starting noise) this prints
  teacher-forced  the student's mean one-step loss over its K steps, the number in val.csv (and the same for the
                  training-free guided Euler with K steps, val.csv's euler_guided row)
  rollout         the student run for all K steps from the noise on its own, against the teacher's state after each
                  step: relative L2 error of the 3D latent ||x - x_teacher|| / ||x_teacher||, and the L2 distance of
                  the 5-number camera token; the same for the training-free guided Euler with each --euler step count
                  (the steps10 / steps5 rows of results/csv/summary.csv).
If the student beats Euler teacher-forced but loses to it in the rollout, its own early steps push it off the path.

--sdk also runs both K-step rollouts the way evaluate.py generates: the SDK's sample_flow on a DiT in the SDK's
dtypes (block linears fp16) with the student's weights loaded in place, cfg_strength 0 for the student. Its end
state should match the training-forward rollout's; if it does not, generation differs from what was trained."""
import argparse
import os

import torch
from tensordict import TensorDict

import idol_compress  # noqa: F401
from idol_compress.distill import student as S
from idol_compress.distill.trajectory import Trajectory
from idol.models import layers


def rel(a, b) -> float:
    return ((a - b).norm() / b.norm()).item()


@torch.no_grad()
def rollout(model, traj, states, cond, k: int, cfg_strength: float) -> list:
    """K Euler steps from the teacher's noise; cfg_strength > 0: guided (the training-free baseline), 0: the student.
    -> [(latent relative error, camera distance) after each step, against the teacher's state there]"""
    x = TensorDict({'latent': states['latent'][:1], 'camera': states['camera'][:1]}, batch_size=1)
    out = []
    for j in range(k):
        a, b = S.interval(traj.steps, k, j)
        t = torch.tensor([1000 * float(traj.times[a])], device=states['latent'].device, dtype=torch.float32)
        v = S.guided(model, x, t, cond, cfg_strength) if cfg_strength > 0 else S.forward(model, x, t, cond, False)
        x = x - v.float() * float(traj.times[a] - traj.times[b])
        out.append((rel(x['latent'], states['latent'][b:b + 1]),
                    (x['camera'] - states['camera'][b:b + 1]).norm().item()))
    return out


@torch.no_grad()
def forced(model, traj, k: int, cfg_strength: float, device) -> tuple:
    """val.csv's number: mean loss over the K steps, each started from the teacher's state."""
    lat = cam = 0.0
    for j in range(k):
        x, t, target, cond = S.batch(traj, [S.interval(traj.steps, k, j)], device)
        pred = S.guided(model, x, t, cond, cfg_strength) if cfg_strength > 0 else S.forward(model, x, t, cond, False)
        a, c = S.loss_terms(pred, target)
        lat, cam = lat + a.item(), cam + c.item()
    return lat / k, cam / k


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--student', required=True)
    parser.add_argument('--trajectories', nargs='+', required=True)
    parser.add_argument('--euler', default='10,5', help='step counts of the training-free guided Euler to compare')
    parser.add_argument('--sdk', action='store_true', help='also roll out with the SDK sampler, as evaluate.py does')
    args = parser.parse_args()
    device = torch.device('cuda')
    torch.backends.cuda.matmul.allow_tf32 = True
    torch.backends.cudnn.allow_tf32 = True
    layers.ATTN_BACKEND = 'sdpa_cudnn'  # as IdolPipeline samples (no torch.compile here: a few forwards only)

    state, meta = S.read_student(args.student)
    k = meta['student_steps']
    eulers = [int(s) for s in args.euler.split(',')]
    trajs = [Trajectory(p) for p in args.trajectories]
    w = trajs[0].meta['cfg_strength']
    print(f'student: {args.student} ({k} steps, {meta["iterations"]} iterations); guidance {w}')

    model, _ = S.load_denoiser()
    model = S.for_training(model).requires_grad_(False).to(device)
    loaded = []
    for traj in trajs:
        states, cond = traj.load(list(range(traj.steps + 1)), device)
        loaded.append((states, cond))
    results = {os.path.basename(t.path): {} for t in trajs}
    for traj, (states, cond) in zip(trajs, loaded):  # original weights: the training-free baselines
        r = results[os.path.basename(traj.path)]
        r['euler_forced'] = forced(model, traj, k, w, device)
        for e in eulers:
            r[f'euler{e}'] = rollout(model, traj, states, cond, e, w)
        print(f'  baselines done: {traj.meta["image"]}', flush=True)
    model.load_state_dict(state, strict=True)  # the student
    for traj, (states, cond) in zip(trajs, loaded):
        r = results[os.path.basename(traj.path)]
        r['student_forced'] = forced(model, traj, k, 0.0, device)
        r['student'] = rollout(model, traj, states, cond, k, 0.0)
        print(f'  student done: {traj.meta["image"]}', flush=True)
    if args.sdk:
        from idol.sampler import sample_flow
        del model
        torch.cuda.empty_cache()
        sdk, _ = S.load_denoiser()
        sdk = sdk.eval().requires_grad_(False).to(device)
        for weights in ('original', 'student'):
            if weights == 'student':
                sdk.load_state_dict(state, strict=True)  # what compress method `distilled` does
            for traj, (states, cond) in zip(trajs, loaded):
                noise = TensorDict({'latent': states['latent'][:1], 'camera': states['camera'][:1]}, batch_size=1,
                                   device=device)  # sample_flow puts its timesteps on sample.device
                with torch.no_grad():
                    end = sample_flow(sdk, noise, cond, cond.apply(torch.zeros_like), steps=k,
                                      rescale_t=traj.meta['rescale_t'], cfg_strength=w if weights == 'original' else 0.0,
                                      verbose=False, batch_cfg=True)
                last = traj.steps
                results[os.path.basename(traj.path)][f'sdk_{weights}'] = (
                    rel(end['latent'].float(), states['latent'][last:last + 1]),
                    (end['camera'].float() - states['camera'][last:last + 1]).norm().item())
            print(f'  SDK rollouts done: {weights}', flush=True)

    print(f'\nteacher-forced loss, latent / camera (val.csv)      rollout end: latent rel. error / camera distance')
    head = f'{"trajectory":34} {"Euler " + str(k):>17} {"student":>17}   ' + ' '.join(
        f'{"Euler " + str(e):>15}' for e in eulers) + f' {"student " + str(k):>15}'
    print(head)
    sums = {}
    for name, r in results.items():
        cells = [r['euler_forced'], r['student_forced']] + [r[f'euler{e}'][-1] for e in eulers] + [r['student'][-1]]
        for i, c in enumerate(cells):
            sums.setdefault(i, []).append(c)
        print(f'{name[:34]:34} ' + ' '.join(f'{c[0]:8.4f}/{c[1]:7.4f}' if i < 2 else f'{c[0]:7.4f}/{c[1]:7.4f}'
                                            for i, c in enumerate(cells)))
    mean = [tuple(sum(v[j] for v in vals) / len(vals) for j in range(2)) for vals in sums.values()]
    print(f'{"mean":34} ' + ' '.join(f'{c[0]:8.4f}/{c[1]:7.4f}' if i < 2 else f'{c[0]:7.4f}/{c[1]:7.4f}'
                                     for i, c in enumerate(mean)))

    if args.sdk:
        print(f'\nend state, latent rel. error / camera distance: training forward vs the SDK sampler (as evaluate.py)')
        print(f'{"trajectory":34} {"Euler " + str(k):>15} {"SDK Euler " + str(k):>15} {"student":>15} '
              f'{"SDK student":>15}')
        cols = [f'euler{k}', 'sdk_original', 'student', 'sdk_student']
        for name, r in results.items():
            cells = [r[c][-1] if isinstance(r[c], list) else r[c] for c in cols]
            print(f'{name[:34]:34} ' + ' '.join(f'{c[0]:7.4f}/{c[1]:7.4f}' for c in cells))

    print(f'\nrollout, latent relative error after each step (student {k} steps vs guided Euler {k} steps)')
    for name, r in results.items():
        if f'euler{k}' not in r:
            continue
        print(f'  {name[:30]:30} student ' + ' '.join(f'{e[0]:.3f}' for e in r['student']))
        print(f'  {"":30} Euler   ' + ' '.join(f'{e[0]:.3f}' for e in r[f'euler{k}']))
        print(f'  {"":30} camera student ' + ' '.join(f'{e[1]:.2f}' for e in r['student']) +
              ' | Euler ' + ' '.join(f'{e[1]:.2f}' for e in r[f'euler{k}']))


if __name__ == '__main__':
    main()
