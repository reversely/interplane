"""Native physical features (method W): intensity plus local mean/std at 50, 100, 250, 500 nm."""
import numpy as np
from scipy import ndimage as ndi

RADII_NM = (50, 100, 250, 500)
DIM = 1 + 2 * len(RADII_NM)


def features(image: np.ndarray, pitch_nm: float) -> np.ndarray:
    """Return H x W x 9 float32 features; window widths are set in nanometres, not pixels."""
    x = image.astype(np.float32) / 255.0
    columns = [x]
    for radius in RADII_NM:
        width = 2 * round(radius / pitch_nm) + 1
        mean = ndi.uniform_filter(x, width, mode='reflect')
        std = np.sqrt(np.maximum(ndi.uniform_filter(x * x, width, mode='reflect') - mean**2, 0))
        columns.extend((mean, std))
    return np.stack(columns, axis=-1)
