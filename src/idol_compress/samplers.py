"""ODE solvers for Idol's rectified flow: integrate the DiT's velocity from noise (t = 1) to the object (t = 0).

All share the SDK's time grid (rescale_t shifts the grid towards t = 1) and its classifier-free guidance formula, so
they differ only in how each step uses the velocity. NFE = DiT evaluations (x2 batch with guidance).

  euler  the SDK's own loop (idol.sampler.sample_flow), 1 NFE per step. The original uses 50 steps.
  heun   2nd order: Euler predictor, then the average of the start and end velocities, 2 NFE per step, so 5 Heun
         steps cost 10 NFE. Fewer, more accurate steps. (Unlike diffusion samplers, the last step is corrected
         too: the flow's velocity at t = 0 is well defined.)
  ab2    2nd order Adams-Bashforth multistep: extrapolates from this and the previous velocity, 1 NFE per step,
         same cost as Euler (DPM-Solver++(2M) is the same idea in the noise-prediction parameterisation)."""
import numpy as np
import torch

from idol.sampler import sample_flow

SAMPLERS = ('euler', 'heun', 'ab2')


def nfe(sampler: str, steps: int) -> int:
    return 2 * steps if sampler == 'heun' else steps


def time_grid(steps: int, rescale_t: float) -> np.ndarray:
    t = np.linspace(1, 0, steps + 1)
    return rescale_t * t / (1 + (rescale_t - 1) * t)  # as idol.sampler.sample_flow


@torch.no_grad()
def sample(sampler: str, model, noise, cond, neg_cond, steps: int, rescale_t: float, cfg_strength: float,
           batch_cfg: bool):
    if sampler not in SAMPLERS:
        raise ValueError(f'unknown sampler {sampler!r}; expected one of {SAMPLERS}')
    if sampler == 'euler':
        return sample_flow(model, noise, cond=cond, neg_cond=neg_cond, steps=steps, rescale_t=rescale_t,
                           cfg_strength=cfg_strength, verbose=False, batch_cfg=batch_cfg)

    def velocity(x, t):
        """Guided velocity at time t, the SDK's formula: (1 + w) v(cond) - w v(neg_cond)."""
        def v(x_, condition):
            return model(x_, torch.tensor([1000 * t] * x_.shape[0], device=x_.device, dtype=torch.float32), condition)
        if cfg_strength <= 0:
            return v(x, cond)
        if batch_cfg:
            n = x.shape[0]
            both = v(torch.cat([x, x]), torch.cat([cond, neg_cond]))
            return (1 + cfg_strength) * both[:n] - cfg_strength * both[n:]
        return (1 + cfg_strength) * v(x, cond) - cfg_strength * v(x, neg_cond)

    grid = time_grid(steps, rescale_t)
    x, previous = noise, None
    for i in range(steps):
        t, t_next = float(grid[i]), float(grid[i + 1])
        dt = t - t_next
        v = velocity(x, t)
        if sampler == 'heun':
            x = x - (v + velocity(x - v * dt, t_next)) * (0.5 * dt)
        else:  # ab2; variable step size, Euler for the first step
            if previous is None:
                x = x - v * dt
            else:
                v_prev, dt_prev = previous
                r = dt / (2 * dt_prev)
                x = x - (v * (1 + r) - v_prev * r) * dt
            previous = (v, dt)
    return x
