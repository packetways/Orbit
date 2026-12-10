"""Image metrics between renders. Images are float tensors [N, H, W, 3] in [0, 1]; masks are bool [N, H, W].

  psnr   pixel error in dB (higher is better). Averaged per view. Rewards blur: read it together with LPIPS.
  lpips  learned perceptual distance (lower is better), AlexNet variant
  clip   cosine similarity of CLIP ViT-L/14 image embeddings (higher is better): "is it the same thing?"
  iou    silhouette overlap of the alpha masks (higher is better)"""
import math

import torch
import torch.nn.functional as F

CLIP_MEAN = (0.48145466, 0.4578275, 0.40821073)
CLIP_STD = (0.26862954, 0.26130258, 0.27577711)


def psnr(a: torch.Tensor, b: torch.Tensor) -> float:
    mse = ((a.float() - b.float()) ** 2).flatten(1).mean(1).clamp_min(1e-10)
    return (10 * torch.log10(1.0 / mse)).mean().item()


def iou(a: torch.Tensor, b: torch.Tensor) -> float:
    inter = (a & b).flatten(1).sum(1).float()
    union = (a | b).flatten(1).sum(1).float()
    scores = torch.where(union > 0, inter / union.clamp_min(1), torch.ones_like(union))
    return scores.mean().item()


class Metrics:
    """Loads LPIPS and CLIP once; call .lpips / .clip_embed on batches of views."""

    def __init__(self, lpips_net: str = 'alex', clip_model: str = 'openai/clip-vit-large-patch14', device='cuda'):
        import lpips
        from transformers import CLIPModel

        self.device = torch.device(device)
        self._lpips = lpips.LPIPS(net=lpips_net, verbose=False).eval().to(self.device)
        self._clip = CLIPModel.from_pretrained(clip_model, dtype=torch.float16).eval().to(self.device)
        self._clip_size = self._clip.config.vision_config.image_size

    @torch.no_grad()
    def lpips(self, a: torch.Tensor, b: torch.Tensor) -> float:
        to_input = lambda x: x.permute(0, 3, 1, 2).float().to(self.device) * 2 - 1
        return self._lpips(to_input(a), to_input(b)).mean().item()

    @torch.no_grad()
    def clip_embed(self, images: torch.Tensor) -> torch.Tensor:
        """[N, H, W, 3] square images -> unit embeddings [N, D]."""
        x = images.permute(0, 3, 1, 2).float().to(self.device)
        x = F.interpolate(x, size=(self._clip_size, self._clip_size), mode='bicubic', antialias=True,
                          align_corners=False).clamp(0, 1)
        mean = torch.tensor(CLIP_MEAN, device=self.device).view(1, 3, 1, 1)
        std = torch.tensor(CLIP_STD, device=self.device).view(1, 3, 1, 1)
        features = self._clip.get_image_features(pixel_values=((x - mean) / std).half())
        if not torch.is_tensor(features):  # newer transformers may return a model output
            features = features.pooler_output
        return F.normalize(features.float(), dim=-1)

    def clip(self, a: torch.Tensor, b: torch.Tensor) -> float:
        """Mean cosine similarity of matching pairs (a[i], b[i]); b may be a single image for all of a."""
        ea, eb = self.clip_embed(a), self.clip_embed(b)
        return (ea * eb).sum(-1).mean().item()


def finite_or_nan(x: float) -> float:
    return x if math.isfinite(x) else float('nan')
