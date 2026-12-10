"""Comparison grids: one labelled row per (image, run), cells = input image, input-view render, orbit views."""
import numpy as np
import torch
from PIL import Image, ImageDraw

LABEL_WIDTH = 170


def to_uint8(image) -> np.ndarray:
    if torch.is_tensor(image):
        image = image.detach().float().cpu().numpy()
    image = np.asarray(image)
    return image if image.dtype == np.uint8 else (np.clip(image, 0, 1) * 255).round().astype(np.uint8)


def make_grid(rows: list, header: list, cell: int = 192) -> Image.Image:
    """rows: [(label, [image, ...])], header: column titles. Images are HxWx3 (uint8 or float in [0, 1])."""
    columns = max(len(images) for _, images in rows)
    grid = Image.new('RGB', (LABEL_WIDTH + columns * cell, 24 + len(rows) * cell), (24, 24, 24))
    draw = ImageDraw.Draw(grid)
    for c, title in enumerate(header):
        draw.text((LABEL_WIDTH + c * cell + 6, 6), title, fill=(220, 220, 220))
    for r, (label, images) in enumerate(rows):
        y = 24 + r * cell
        for line, text in enumerate(label.split('\n')):
            draw.text((6, y + 8 + 14 * line), text, fill=(230, 230, 230))
        for c, image in enumerate(images):
            tile = Image.fromarray(to_uint8(image)).resize((cell, cell), Image.LANCZOS)
            grid.paste(tile, (LABEL_WIDTH + c * cell, y))
        draw.line([(0, y), (grid.width, y)], fill=(60, 60, 60))
    return grid
