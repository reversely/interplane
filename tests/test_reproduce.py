"""Saved heads reproduce their recorded per-field Dice on the source files (skipped without local data)."""
import pytest

from interplane import benchmark, encoder, paths, sources


def _ready():
    try:
        for f in sources.marked():
            image, _, _ = sources.tem_field(f)
            encoder.tokens(image, 'middle')
        return True
    except (OSError, ValueError, KeyError):
        return False


@pytest.mark.skipif(not (paths.DATA.exists() and paths.TOKENS.exists()) or not _ready(),
                    reason='needs .nomad inputs and encoded tokens (python -m interplane fetch; encode)')
@pytest.mark.parametrize('model', ['linear', 'joint'])
def test_saved_heads_reproduce(model):
    table = benchmark.reproduce(model, log=lambda *_: None)
    assert table['max_abs_difference'] < 1e-4
    assert abs(table['five_region']['dice'] - table['five_region']['reference_dice']) < 1e-5
