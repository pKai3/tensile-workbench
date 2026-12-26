# Strain-scale spline

Implemented and checked 2026-12-26. SG remains the default method (now 0.75
engineering-strain pp, order 2). This revision changes the selectable spline,
whose adjacent-point noise budget could retain dense correlated ripples even
at strength 20. Source data, identities, plots and specimen results remain
private. No source measurements or saved analysis settings were rewritten.

## Calculation contract

1. Reuse the existing loading/support selection, optional stress filters and
   plastic-region cutoff. Raw elastic and offset-yield calculations, fracture
   endpoints and full elastic stress display remain unchanged.
2. Fit a natural cubic smoothing spline directly to prepared engineering
   stress at measured strain locations. Trapezoidal strain-cell weights
   approximate an integrated squared stress residual, reducing dependence on
   local acquisition density. Numerical coordinate coincidences within 64
   machine epsilons are merged to avoid singular intervals; original readings
   remain available for residual diagnostics.
3. Normalize strain to unit span. For requested scale L and physical strain
   span R, use `lambda = (L / (2*pi*R))**4` in SciPy
   [`make_smoothing_spline`](https://docs.scipy.org/doc/scipy/reference/generated/scipy.interpolate.make_smoothing_spline.html).
   Both L and R use engineering-strain percentage points. L is an approximate
   interior half-amplitude wavelength for the continuum smoothing response;
   it is neither an SG window nor a sharp cutoff. Boundary response differs.
4. Default L is **0.50 pp**. With **Protect sharp peaks** enabled, evaluate
   analytic descending maxima within 1% of the highest fitted maximum. Compare
   each with the measured maximum within ±0.05 engineering-strain pp, widened
   to twice the median sample spacing for sparse support. If the excess exceeds
   **0.02% of measured peak stress**, reduce L by a factor of 0.8 and refit.
   Stop when the check passes or L reaches **0.05 pp**. Retain the chosen fit
   and expose requested/effective scales, reduction count, excess and limit.
   An unmet check at the floor requires review.
5. Use that retained spline and its analytic derivative for UTS, WH and
   Considère. No downstream fit, integration anchor or curve adjustment is
   introduced. Existing landmark composition carries the same functions and
   stage transformations through to group outputs.
6. Select the **highest supported descending crossing**. The former
   latest-within-0.1% allowance has been retired, including saved overrides.
   This does not change the **0.02%** local overshoot guard. Competing broad
   peaks, unsupported brittle maxima and reversals remain review cases.
   No single-crossing, monotonic-hardening or curvature-sign constraint applies.

The old strength setting is preserved but inactive in application fits; it is
not reinterpreted as a strain scale. Missing new settings receive the new
defaults. Explicit new settings are preserved. The low-level noise-budget API
remains available only for historical reproductions that omit the scale.

## Verification and selection evidence

An eight-setting study used the same frozen real-data inventory: four direct
residual budgets and four strain scales. Fixed residual budgets still left
dense derivative fluctuations on some records. Strain-scale smoothing gave
more consistent short-wavelength suppression. A 0.50 pp starting scale was
chosen after inspecting the real derivatives; the local guard was added for
sharp falls that a fixed larger scale could distort. This is an empirical
default and guard, not an automatic certificate of physical validity.

All 222 records across 32 groups were exercised with the final application
spline, including saved exclusions as separate diagnostics. Source and parsed
array hashes were verified. Specimen WH/Considère stress and slope conversions
were checked directly. All supported landmark groups were checked against an
independent evaluation of their aligned specimen functions; raw elastic
prefixes and bounded Group UTS axes were verified. No test server was started
on real data. The brittle group remains without a supported landmark mean.

For the original comparison in this note, SG was recomputed at the then
current 0.40 pp default and 0.1% peak tolerance. Those comparisons are historical;
see the SG validation note for the subsequent highest-crossing/0.75 pp revision. Private group comparison figures use paired eligible specimens and
table units (engineering stress and uniform engineering elongation). They show
mean, median, interquartile and full ranges, plus paired/eligible counts.
Unsupported results are missing, never zero. Comparisons against old LP retain
its original method and selection; those deltas therefore include both fitting
and selection changes. They are not a pure smoothing-only experiment.

Regressions cover independent SciPy values and derivatives, uneven acquisition
density, floating-point coordinate coincidences, preservation of two broad
maxima, automatic scale reduction and an explicitly unmet guard at its floor.
UI/settings/export regressions cover method switching, group overrides,
background-worker payloads and the new diagnostics. The final local suite
discovers 920 tests; 905 pass and 15 are skipped (including native desktop
cases unavailable in this environment).

Small stress RMS or agreement of UTS stress between methods does not certify
the derivative or uniform elongation. Broad flat maxima can give appreciable
strain shifts with tiny stress differences. Reducing the scale near a sharp
fall can retain more fluctuations; all ordinary crossing/reversal review flags
still apply. The available settings allow inspection rather than hiding this
trade-off or selecting a different method silently.
