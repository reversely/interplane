import numpy as np

from interplane import morphology


def _field(gap_px=0, band_px=6, pitch=5.0):
    """Bright field with a dark horizontal band of known width; optional gap in the mask."""
    image = np.full((200, 400), 200.0)
    image[97:97 + band_px, :] = 60.0
    mask = np.zeros(image.shape, bool)
    mask[99:101, 20:380] = True
    if gap_px:
        mask[:, 200:200 + gap_px] = False
    return image, mask, pitch


def test_continuous_band_has_no_interruption_and_correct_thickness():
    image, mask, pitch = _field()
    r = morphology.measure(image, mask, pitch)
    assert r['interruptions']['count'] == 0 and r['continuity'] == 1.0 and r['pieces'] == 1
    assert abs(r['thickness_nm']['median'] - 6 * pitch) <= 2 * pitch


def test_gap_is_one_interruption_of_its_length():
    image, mask, pitch = _field(gap_px=20)
    r = morphology.measure(image, mask, pitch)
    assert r['interruptions']['count'] == 1
    assert abs(r['interruptions']['sites'][0]['length_nm'] - 21 * pitch) <= 2 * pitch
    assert r['continuity'] < 1.0


def test_gap_beyond_max_is_not_an_interruption():
    image, mask, pitch = _field(gap_px=150, pitch=10.0)   # 1500 nm > max_gap_nm 1000
    r = morphology.measure(image, mask, pitch)
    assert r['interruptions']['count'] == 0 and r['pieces'] == 2


def test_flat_image_gives_no_thickness():
    image, mask, pitch = _field()
    image[:] = 128.0
    r = morphology.measure(image, mask, pitch)
    assert r['thickness_nm']['measured'] == 0 and r['thickness_nm']['median'] is None
