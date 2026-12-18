import numpy as np
import pytest

from interplane import encoder, heads, metrics, native


def test_grids_nest_and_cover():
    shape = (2048, 2048)
    fine, coarse = encoder.origins(shape, 112), encoder.origins(shape, 224)
    assert len(fine) == 19 * 19 and len(coarse) == 10 * 10
    assert [fine[i] for i in encoder.subset(shape)] == coarse


def test_expand_matches_pointwise_interpolation():
    rng = np.random.default_rng(0)
    tile = rng.normal(size=(3, 18, 18)).astype(np.float32)
    h, w = 224, 200
    grid = encoder.expand(tile.transpose(1, 2, 0), h, w)
    ys, xs = np.indices((h, w))
    points = encoder.interpolate_points(tile, ys.ravel(), xs.ravel()).reshape(h, w, 3)
    assert np.allclose(grid, points, atol=1e-5)


def test_calibrate_prefers_exact_best_cutoff():
    truth = np.zeros((4, 4), bool)
    truth[1, :] = True
    score = np.where(truth, 2.0, 0.0).astype(np.float32)
    score[0, 0] = 1.0
    t = metrics.calibrate({'a': score}, {'a': truth}, {'a': 'g'})
    assert t == 2.0
    assert metrics.binary_metrics(score >= t, truth)['dice'] == 1.0


def test_thin_reduces_band_to_line():
    band = np.zeros((20, 40), bool)
    band[8:13, 5:35] = True
    sk = metrics.thin(band)
    assert sk.sum() < band.sum() and sk[8:13].any(axis=0)[8:32].all()


def test_course_weights_preserve_drawn_mass():
    mask = np.zeros((64, 64), bool)
    mask[20:30, 5:60] = True          # thick stretch
    mask[45, 5:60] = True             # thin stretch
    ids = heads.sample_indices(mask, 3)
    w = heads.course_weights(mask, ids)
    pos = mask.ravel()[ids]
    assert np.isclose(w[pos].sum(), pos.sum()) and np.all(w[~pos] == 1)
    rows = np.unravel_index(ids[pos], mask.shape)[0]
    assert w[pos][rows == 45].mean() > w[pos][rows < 30].mean()


def test_difficulty_weights_keep_unit_mean_and_order():
    logits = np.array([0.0, 5.0, -1.0, 2.0, 9.0])
    labels = np.array([False, False, False, True, True])
    w = heads.difficulty_weights(logits, labels)
    assert np.isclose(w[~labels].mean(), 1) and np.all(w[labels] == 1)
    assert w[1] > w[0] > w[2]


def test_centerline_penalty_bounds():
    torch = pytest.importorskip('torch')
    hi = heads.centerline_penalty([torch.full((5,), 20.), torch.full((3,), 20.)])
    lo = heads.centerline_penalty([torch.full((5,), -20.)])
    assert float(hi) < 1e-6 and float(lo) > 1 - 1e-6


def test_tanh_head_rows_match_dense_projection():
    rng = np.random.default_rng(1)
    head = heads.Head('tanh', 'middle', rng.normal(size=heads.DIM), rng.uniform(.5, 2, heads.DIM),
                      rng.normal(size=(heads.DIM, 16)).astype(np.float32) * .05, rng.normal(size=16),
                      rng.normal(size=16), rng.normal(size=1))
    x = rng.normal(size=(7, heads.DIM))
    w = head.first / head.scale[:, None]
    b = head.bias - head.mean @ w
    assert np.allclose(head.rows(x), head._out((x @ w + b).astype(np.float32)), atol=1e-4)


def test_native_feature_windows_are_physical():
    image = (np.arange(64 * 64) % 251).astype(np.uint8).reshape(64, 64)
    f = native.features(image, 15.61)
    assert f.shape == (64, 64, native.DIM) and f.dtype == np.float32


def test_region_mean_skips_undefined_precision():
    from interplane.metrics import binary_metrics, region_mean
    truth = np.zeros((4, 4), bool); truth[1, :] = True
    empty = binary_metrics(np.zeros((4, 4), bool), truth)
    full = binary_metrics(truth.copy(), truth)
    rows = {'a': empty, 'b': full}
    groups = {'a': 'R1', 'b': 'R2'}
    assert empty['precision'] is None and empty['dice'] == 0.0
    assert region_mean(rows, groups, 'dice') == 0.5
    assert region_mean(rows, groups, 'precision') == 1.0
    assert region_mean({'a': empty}, {'a': 'R1'}, 'precision') is None
