"""Shared Hampel despiking and rolling median for tensile curves."""
import numpy as np

def hampel_filter(values, window, sigma=4.0):
    """
    Replace isolated outliers using a rolling-median/MAD Hampel filter.

    End regions that cannot support a centred window are left unchanged. The
    input array is not modified. Returns the filtered values and replacement
    count.
    """
    y = np.asarray(values, dtype=float)
    filtered = y.copy()
    n = len(y)
    w = max(int(window), 5)
    if w % 2 == 0:
        w += 1
    if n < w:
        return filtered, 0

    half = w // 2
    replacements = 0
    for i in range(half, n - half):
        local = y[i - half:i + half + 1]
        local = local[np.isfinite(local)]
        if len(local) < 5 or not np.isfinite(y[i]):
            continue

        median = float(np.median(local))
        mad = float(np.median(np.abs(local - median)))
        robust_sigma = 1.4826 * mad
        if robust_sigma <= 0:
            continue

        if abs(y[i] - median) > float(sigma) * robust_sigma:
            filtered[i] = median
            replacements += 1

    return filtered, replacements

def rolling_median_filter(values, window):
    """Apply a centred rolling median while leaving unsupported ends unchanged."""
    y = np.asarray(values, dtype=float)
    filtered = y.copy()
    n = len(y)
    w = max(int(window), 5)
    if w % 2 == 0:
        w += 1
    if n < w:
        return filtered

    half = w // 2
    for i in range(half, n - half):
        local = y[i - half:i + half + 1]
        local = local[np.isfinite(local)]
        if len(local) >= 5:
            filtered[i] = float(np.median(local))
    return filtered
