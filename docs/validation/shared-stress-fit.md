# Shared engineering-stress fit: numerical checks

**Current SG/spline comparison:** see [shared SG local slopes](shared-sg-local-slopes.md)
for the adopted two-method policy, default SG window, crossing selection and
all-data validation. The spline construction and historical experiments below
remain documented separately; SG does not use this noise estimator.

The retained spline is fitted directly to measured engineering-strain locations.
Its stress, analytic derivative and stationary roots
come from one cubic piecewise polynomial. No uniform-grid resampling, separate
derivative smoothing or integration anchor is involved. Acquisition segments
remain separate. Smoothing off uses piecewise-linear measured stress; a corner
has no unique derivative and supplies no artificial stationary root.

Both methods fit only the plastic region (≥0.2% true plastic strain),
with default spline strength 20. Elastic modulus and offset yield use the original
raw-data calculation, independently of the spline. Explicit saved strengths
are preserved. The full-domain experiments below document the earlier design
and its limitations; they are not validation of the current plastic-only policy.

## Landmark composition and elastic display correction — 2026-12-25

An independently smoothed landmark mean did not preserve the specimen fits:
estimating noise on resampled synthetic stress gave a different residual
allowance and distorted the derivative. Group hardening now uses an exact
composition of the existing specimen polynomials. For each landmark stage,
the original strain mapping and stress scaling are applied to each polynomial;
their coefficients are averaged on the union of the mapped knot intervals.
No additional spline optimization or noise estimate is performed. The chain
rule therefore includes the alignment scales. The fixed shape cohort supplies
every supported interval; a gap in any contributor leaves a group gap.

The aligned specimen maxima coincide at the mean UTS strain. Their actual
analytic slopes establish the smooth Considère crossing. Raw-mode corners
and derivative discontinuities at stage joins remain undefined at the corner.
The composed curve is shared by group work hardening and Considère. It is not
the pointwise average of unaligned specimen derivatives, so alignment can still
move a group curve outside their unaligned envelope.

The elastic stress prefix is displayed from measured/aligned data in Considère,
with no extrapolated spline or invented hardening outside fitted support.
Analytic synthetic tests cover identity, affine alignment and derivative
scaling, missing contributor support and elastic-prefix retention. Read-only
checks on two existing experimental analyses compare the old and corrected
group derivatives with individual specimens; no research exports are produced.

## Method and controls

The adaptive-knot cubic uses the Dierckx residual-budget formulation, through
the public [`scipy.interpolate.splrep`](https://docs.scipy.org/doc/scipy/reference/generated/scipy.interpolate.splrep.html)
FITPACK interface. The optimized backend matters for nearly coincident strain
readings. It returns explicit convergence status; failed fits and results
outside the requested residual allowance are unavailable, with a reason.
The equivalent Python `make_splrep` implementation can choose slightly different
knots and was much slower on the dense irregular-strain fixture.

Baseline precision weights are adjusted for estimated local noise variance,
then normalized to mean one. The allowed weighted residual sum of squares is
`n × (strength × standardized_noise_sigma)²`; the solver receives square-root
precision weights. The historical trial strength
**1.10** permits 10% more standardized residual RMS than the estimated noise, or 21% more
squared residual. It is an empirical compromise from the finite comparison
below, not a statistical confidence limit or universal optimum.

Noise is estimated from adjacent triples at their actual strain positions.
Subtracting the line through the outside readings from the middle reading
cancels a locally affine signal. If its coefficients are `(-a, 1, -b)`, the
contrast is divided by `sqrt(a²/w_left + 1/w_middle + b²/w_right)`. The median
absolute deviation of these standardized contrasts is divided by
`Φ⁻¹(0.75)`, the Gaussian consistency factor. This is an order-one,
adjacent-triple form of the [Czesla–Molle–Schmitt beta-sigma method](https://doi.org/10.1051/0004-6361/201730618).
It assumes independent errors and adequately resolved, locally linear signal;
the overlapping contrasts are not independent samples for uncertainty estimates.

A single noise scale is inadequate when strain error becomes much larger
stress error in a steep elastic region than in plastic flow. Local scale uses
one centered MAD window of the smallest odd integer at least `sqrt(m)`, with
`m` the number of contrasts and a minimum of three. Full windows shift inward
at the boundaries. Precision is divided by the squared local scale and the
standardized global scale is re-estimated. The window is an explicit empirical
choice; neither its size nor the robust MAD variant is prescribed by
the [local variance estimation literature](https://www.su.se/polopoly_fs/1.279753.1565013263%21/menu/standard/file/Ruppertetal_LocalPolVarEst_Technometrics_1997.pdf).
There is no second variance smoother: it would spread large elastic variance
into the quieter plastic side of an abrupt transition. Local estimates that
remain unresolved use the measured global scale, with a reported fallback
count. If the global scale is also unresolved, the interpolation limit remains
explicit. MAD windows are processed in bounded chunks.

The fit reports the median/minimum/maximum implied local noise, standardized
global scale, noise window and fallback count, requested and achieved weighted
residual sums, weighted and unweighted residual RMS, and knot count.
Zero resolved contrast noise is explicit: the
smooth path takes its cubic interpolation limit. It does not invent noise to
force a visually smoother result. Duplicate coordinates use precision-weighted
mean stress and summed precision; original inputs remain in the fit record.

## Reproduce

With the application dependencies installed, run:

```sh
python tools/validate_shared_fit.py --output-dir /tmp/shared-stress-fit-check
python -m unittest discover -s tests -p test_curve_fit.py -v
```

The script generates synthetic data only, prints a compact summary, and writes
the full results only to the explicitly selected output directory. It records
NumPy/SciPy versions. The main comparison has 270 fits: 1501 measured locations,
uniform or sorted uniform-random spacing, seeds 0–14, independent Gaussian
stress noise with standard deviations 0.1, 0.3 and 0.75 MPa, and strengths
1, 1.05 and 1.1. No experimental datasets are used.

With engineering strain `x` in percentage points, the reference curve is
`1200x` below 0.5%; above it the curve is
`600 + 180(1 − exp(−(x − 0.5)/2))`. Both portions additionally subtract
`7 max(x − 7, 0)^(3/2)`. The reference peak is obtained from its analytic
derivative, and the yield reference is its intersection with
`1200(x − 0.2)`. The derivative error near UTS covers ±1.5 percentage points.

An additional 12 fits use a broad quadratic peak and a smooth saturating
curve, each with independent noise or AR(1) correlation 0.8. The innovations
are scaled to retain 0.75 MPa stationary noise standard deviation. Seed 20
and irregular measured coordinates make this check reproducible.

## Observed tradeoff

### Current limitation from instrument-data checks

Read-only checks on dense instrument records exposed a limitation that the
synthetic sweep did not bound: strength 1.10 can retain thousands of knots,
take seconds per specimen and produce unstable derivatives despite a small
stress residual. A substantially larger strength reduced both fitting time
and near-peak derivative fluctuations while retaining close stress agreement
there, but increased residuals in the elastic window and shifted offset yield.
This motivated restricting the spline to plastic flow and restoring raw-data
yield calculation. Strength 20 remains an empirical setting requiring review
for other acquisition conditions.

Inspect residuals by region, not only across the full curve. A direct
raw-reading RMS is `sqrt(mean((f(x_i) - stress_i)^2))` over finite original
readings within supported acquisition sections. It differs from the solver's
weighted residual and from the unweighted residual after duplicate aggregation
or optional filters. Elastic-window, plastic-region and near-UTS residuals
answer different questions. Small stress residuals alone do not validate the
derivative. No private records or measured results are included here.

### Synthetic sweep

The following results used SciPy 1.18.1. Each entry is median / maximum across
the 15 seeds; this table shows the most demanding 0.75 MPa noise level.

| Locations | Strength | Yield absolute error, MPa | Peak absolute error, percentage points | Near-peak derivative RMS, MPa/percentage point | Near-peak stationary roots |
|---|---:|---:|---:|---:|---:|
| Uniform | 1.00 | 0.340 / 0.992 | 0.089 / 0.180 | 1.805 / 10.780 | 3 / 27 |
| Uniform | 1.05 | 0.151 / 0.539 | 0.021 / 0.204 | 0.872 / 5.075 | 1 / 11 |
| Uniform | 1.10 | 0.148 / 0.591 | 0.037 / 0.203 | 1.017 / 2.179 | 1 / 3 |
| Irregular | 1.00 | 0.241 / 0.759 | 0.038 / 0.107 | 2.176 / 6.301 | 3 / 13 |
| Irregular | 1.05 | 0.146 / 1.736 | 0.032 / 0.109 | 0.839 / 1.871 | 1 / 1 |
| Irregular | 1.10 | 0.315 / 2.753 | 0.041 / 0.109 | 0.921 / 1.140 | 1 / 1 |

Local variance estimation is essential for strongly heterogeneous noise, but
it adds estimation variance when the underlying noise is constant. The default
1.10 reduces the worst near-peak derivative error relative to 1.05 while
increasing some yield errors; it still leaves multiple stationary points in
some cases. More smoothing reduced the worst variance but could bias a shallow peak and
the offset yield. Even a small derivative error in MPa per percentage point
can be substantial after conversion to work hardening per unit true strain;
the conversion includes a factor `100 × stretch²` and a stress term.

Correlation is a clear failure case for the noise assumption. At AR(1)=0.8,
the estimate was about 0.29 MPa despite the true 0.75 MPa noise. Strength 1.10
then left near-peak derivative RMS errors of 19.77 and 18.61 MPa per percentage
point, with 37 and 22 stationary points for the quadratic and smooth-knee
curves. A noise-derived allowance therefore cannot certify derivative quality.
Unresolved curvature, quantization, varying noise and sparse knees also require
judgment. The raw trace, processing choice and fit diagnostics must remain
available for review.

## Heterogeneous-noise regression

Four fixed-seed regressions in `tests/test_curve_fit.py` reproduce a failure
that a constant-noise assumption concealed. With 10000 stress-uniform readings,
0.006 percentage-point strain noise implies approximately 4.2–6.6 MPa stress
scatter in the seating/elastic regions but only 0.118 MPa in plastic flow.
A global scale forced thousands of spline knots and could produce an apparent
stress maximum above 900 MPa between observations near 350 MPa. The local-noise
fit preserves the original observations, reduces the knot count to tens, and
does not create this remote peak. A fourth case has 30000 readings and an
especially short elastic region. All four test both the full fitted extrema
and the analytic offset-line intersection.

The related all-seed elastic audit gives yield values 503.77–503.97 MPa against
an analytic 504 MPa intersection. This is not an agreement test against the old
raw interpolation result. A second arithmetic smoother of local variances was
rejected because it spread the much larger elastic variance into plastic flow:
the fitted stress error at the true intersection reached 0.88 MPa, about 7.5
times the known local measurement-noise standard deviation. The single MAD
window avoids that extra variance spreading. Window size remains an empirical
choice; comparisons with a minimum of 31 contrasts and doubled windows did
not show a consistent advantage across 101, 301 and 1501-point checks.

On a separate dense synthetic strain-tracking fixture, 8002 readings included
a minimum spacing of approximately `1.22e−8` percentage points. The final
shared fit, including local MAD precision estimation and default strength 1.10,
took about 0.031 seconds and used 41 distinct spline knots in the local check.
Timing is illustrative, not a performance guarantee. Every measured coordinate
entered the fit; there was no point or knot cap.

The focused tests additionally cover exact analytic roots, derivative/value
consistency, unit and precision rescaling, duplicate aggregation, segment gaps,
raw corners, zero-noise diagnostics, serialization and explicit solver failure.
These checks establish implementation consistency and synthetic accuracy under
specified conditions. They do not constitute validation of experimental tensile
properties or a material model.
