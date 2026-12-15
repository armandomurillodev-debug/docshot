from PIL import Image

from docshot.images import image_block, split_tall_image


def _png(path, height, width=100):
    Image.new("RGB", (width, height), "white").save(path)
    return path


def test_short_image_is_left_alone(tmp_path):
    path = _png(tmp_path / "a.png", 500)
    assert split_tall_image(path, 1600) == [path]
    assert path.exists()


def test_tall_image_is_tiled(tmp_path):
    path = _png(tmp_path / "a.png", 3500)
    tiles = split_tall_image(path, 1600)
    heights = [Image.open(t).height for t in tiles]
    assert heights == [1600, 1600, 300]
    assert not path.exists()


def test_small_leftover_merges_into_last_tile(tmp_path):
    path = _png(tmp_path / "a.png", 3250)
    heights = [Image.open(t).height for t in split_tall_image(path, 1600)]
    assert heights == [1600, 1650]


def test_image_block_shape(tmp_path):
    block = image_block(_png(tmp_path / "a.png", 10))
    assert block["type"] == "image"
    assert block["source"]["media_type"] == "image/png"
    assert block["source"]["data"]
