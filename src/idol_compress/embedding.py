"""One feature vector per photo, for "similar objects" (지시 10, 3번).

The vector comes from the DINOv3 tokens Idol already computes to generate the 3D object, so generation gets it without
running another network. Idol crops the photo around the object, removes the background, resizes it to 1024 x 1024,
and encodes it with DINOv3 ViT-H+/16; it then layer-normalises the last hidden state (idol-sdk conditioning.py,
ImageEncoder._dinov3_tokens) into feature1 [1, 1 + 4 + 64 * 64, 1280]: the class token, 4 register tokens and one
token per 16 x 16 patch.

The vector is the class token, scaled to length 1: 1280 float32. DINOv3 trains the class token to describe the whole
image. The mean of the patch tokens ('patch_mean', also scaled to length 1) is the other common choice, kept for
comparison (scripts/similar.py --kind).

Two vectors of length 1 are compared by their dot product, the cosine of the angle between them: 1 for the same
direction, around 0 for unrelated ones."""
import base64
import json

import numpy as np
import torch
import torch.nn.functional as F

FORMAT = 'idol-lite embedding v1'
MODEL = 'facebook/dinov3-vith16plus-pretrain-lvd1689m'
KINDS = {
    'cls': 'class token of the layer-normalised last hidden state',
    'patch_mean': 'mean of the patch tokens of the layer-normalised last hidden state',
}
INPUT = 'the image Idol encodes: object cropped, background removed, 1024 x 1024 (<name>_input.png)'
PREFIX_TOKENS = 1 + 4  # class token + register tokens, before the patch tokens


@torch.no_grad()
def from_tokens(feature1: torch.Tensor, kind: str = 'cls', prefix_tokens: int = PREFIX_TOKENS) -> np.ndarray:
    """feature1 [1, tokens, channels] (Idol's cond['feature1']) -> float32 vector of length 1."""
    tokens = feature1[0].float()
    if kind == 'cls':
        vector = tokens[0]
    elif kind == 'patch_mean':
        vector = tokens[prefix_tokens:].mean(dim=0)
    else:
        raise ValueError(f'kind {kind!r}, expected one of {sorted(KINDS)}')
    return F.normalize(vector, dim=0).cpu().numpy().astype(np.float32)


def record(vector: np.ndarray, kind: str = 'cls', mode: str = 'real') -> dict:
    """The content of <name>_embedding.json: the vector as base64 of little-endian float32, with what it is."""
    vector = np.asarray(vector, dtype='<f4')
    return {'format': FORMAT, 'model': MODEL, 'output': KINDS[kind], 'kind': kind, 'input': INPUT, 'mode': mode,
            'dim': int(vector.shape[0]), 'dtype': 'float32', 'byte_order': 'little', 'normalized': True,
            'vector_b64': base64.b64encode(vector.tobytes()).decode('ascii')}


def save(path: str, vector: np.ndarray, kind: str = 'cls', mode: str = 'real') -> None:
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(record(vector, kind, mode), f, indent=1)


def load(path_or_record) -> np.ndarray:
    """<name>_embedding.json (path or its content) -> float32 vector."""
    data = path_or_record
    if not isinstance(data, dict):
        with open(path_or_record, encoding='utf-8') as f:
            data = json.load(f)
    if data.get('format') != FORMAT:
        raise ValueError(f'not an embedding file: format {data.get("format")!r}, expected {FORMAT!r}')
    vector = np.frombuffer(base64.b64decode(data['vector_b64']), dtype='<f4').astype(np.float32)
    if vector.shape[0] != data['dim']:
        raise ValueError(f'vector has {vector.shape[0]} values, the file says {data["dim"]}')
    return vector


def top_k(query: np.ndarray, database: np.ndarray, k: int = 5, exclude: int = None) -> list:
    """Cosine similarity of one vector against rows of length 1 -> [(row, similarity)] best first."""
    scores = database @ (query / np.linalg.norm(query))
    if exclude is not None:
        scores[exclude] = -np.inf
    order = np.argsort(-scores)[:k]
    return [(int(i), float(scores[i])) for i in order]
