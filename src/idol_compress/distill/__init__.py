"""Step distillation of Idol's DiT (1-5): the original sampler (Euler 50 steps, classifier-free guidance 3.0) is the
teacher; a copy of the DiT, the student, learns to reach the same result in K steps with one forward per step.

  trajectory.py  run the teacher once per training image and keep its whole path (51 states) plus the image tokens
  student.py     the student: the DiT in fp32 master weights, a memory-saving forward for training, the training
                 targets, and the weights file that compress method `distilled` loads for evaluation

Design, data and memory estimates: docs/distillation.md."""
