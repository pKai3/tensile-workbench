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


def local_polynomial_derivative(x, y, window=31, order=2):
    """
    Smooth and differentiate y(x) with a centred local polynomial fit.

    This is a small NumPy-only equivalent of a Savitzky-Golay derivative and
    avoids amplifying point-to-point noise as strongly as a raw gradient.
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    n = len(x)
    if n < max(order + 2, 5):
        return np.full(n, np.nan)

    w = max(int(window), order + 2)
    if w % 2 == 0:
        w += 1
    w = min(w, n if n % 2 == 1 else n - 1)
    if w < order + 2:
        return np.full(n, np.nan)

    half = w // 2
    derivative = np.full(n, np.nan)

    for i in range(n):
        lo = max(0, i - half)
        hi = min(n, i + half + 1)
        if hi - lo < w:
            if lo == 0:
                hi = min(n, w)
            elif hi == n:
                lo = max(0, n - w)

        dx = x[lo:hi] - x[i]
        yy = y[lo:hi]
        finite = np.isfinite(dx) & np.isfinite(yy)
        if finite.sum() < order + 2:
            continue

        coeff = np.polyfit(dx[finite], yy[finite], order)
        derivative[i] = coeff[-2]

    return derivative

def strain_window_to_points(strain_percent, window_percent, minimum_points=5):
    """Convert a window width in strain percentage points to an odd point count."""
    x = np.asarray(strain_percent, dtype=float)
    steps = np.diff(x)
    steps = steps[np.isfinite(steps) & (steps > 0)]
    if len(steps) == 0 or not np.isfinite(window_percent) or window_percent <= 0:
        return int(minimum_points) | 1

    points = max(int(round(window_percent / float(np.median(steps)))), minimum_points)
    if points % 2 == 0:
        points += 1
    return points

def uniform_polynomial_derivative(grid, values, window, order):
    """Same centered polynomial derivative, evaluated efficiently on a uniform grid."""
    n = len(grid)
    w = min((max(int(window), order+2) | 1), n if n % 2 else n-1)
    if w < order+2:
        return np.full(n, np.nan)
    half = w//2
    h = (grid[-1]-grid[0])/(n-1)
    z = np.arange(-half, half+1)/half
    basis = np.polynomial.polynomial.polyvander(z, order)
    projection = np.linalg.pinv(basis)
    factors = np.arange(1, order+1)
    derivative_basis = basis[:, :-1] * factors / (half*h)
    slope = np.empty(n)
    slope[half:-half] = np.convolve(values, projection[1, ::-1]/(half*h), mode='valid')
    slope[:half] = derivative_basis[:half] @ (projection @ values[:w])[1:]
    slope[-half:] = derivative_basis[-half:] @ (projection @ values[-w:])[1:]
    return slope
