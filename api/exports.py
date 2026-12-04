"""Export helpers that reproduce the Streamlit downloads byte-for-byte in meaning."""
from __future__ import annotations

import numpy as np


def class_codes(masks: dict) -> np.ndarray:
    """Same coding as the Streamlit 'Classes (GeoTIFF)' download in results_view.py:
    0 no data / outside area, 1 stable, 2 decreased, 3 increased, 4 moderate."""
    shape = masks["unchanged"].shape
    code = np.zeros(shape, dtype=np.uint8)
    code[masks["unchanged"]] = 1
    code[masks["decrease"]] = 2
    code[masks["increase"]] = 3
    code[masks["moderate"]] = 4
    return code
