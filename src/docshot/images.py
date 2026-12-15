"""Image helpers: tiling tall screenshots and encoding them for the API."""

from __future__ import annotations

import base64
from pathlib import Path

from PIL import Image


def split_tall_image(path: Path, max_height: int, min_last_tile: int = 200) -> list[Path]:
    """Split a tall screenshot into tiles no taller than `max_height`.

    Returns the original path when no split is needed. A short leftover strip
    at the bottom is merged into the previous tile rather than becoming its
    own near-empty image.
    """
    with Image.open(path) as img:
        width, height = img.size
        if height <= max_height:
            return [path]

        cuts = list(range(0, height, max_height))
        if len(cuts) > 1 and height - cuts[-1] < min_last_tile:
            cuts.pop()

        tiles: list[Path] = []
        for i, top in enumerate(cuts):
            bottom = cuts[i + 1] if i + 1 < len(cuts) else height
            tile_path = path.with_name(f"{path.stem}-part{i + 1}{path.suffix}")
            img.crop((0, top, width, bottom)).save(tile_path)
            tiles.append(tile_path)

    path.unlink()
    return tiles


def image_block(path: Path) -> dict:
    """An Anthropic Messages API image content block for a PNG file."""
    data = base64.standard_b64encode(path.read_bytes()).decode("ascii")
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/png", "data": data},
    }
