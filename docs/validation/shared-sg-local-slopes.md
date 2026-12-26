# Shared SG local slopes and retained spline

Implemented and checked 2026-12-26. This note describes the adopted local-SG
path, not the rejected construction that differentiated a cubic interpolator
through SG-filtered stress. Source measurements, identities, hashes, comparison
figures and per-specimen results remain private; no research data are bundled.

The application spline has since moved from a noise budget to a strain scale;
see [the spline revision](strain-scale-spline.md). The SG polynomial/slope contract below is unchanged; its default window
is now 0.75 pp, and selection uses the highest crossing. Strength-20 comparisons below are explicitly historical.

## Calculation contract

1. Preserve acquisition data, fracture endpoint and raw elastic/offset-yield
   calculation. Select supported loading sections above 0.2% true plastic strain.
   Confirmed strain recoil trims the returning branch from its actual high-water
   point. Missing support remains missing.
2. Apply optional Hampel and then rolling median to engineering stress.
3. Choose SG or the retained smoothing spline. SG defaults to a full **0.75
   engineering-strain percentage-point window**, order **2**. Each supported
   section is linearly resampled on a uniform grid based on median measured
   spacing, capped at 50,001 points. Requested/effective width and spacing are
   audited. Shift full windows inward at the ends, matching SciPy `interp`.
4. Retain each SG window's polynomial coefficients. Use its central stress
   and its own slope. The windows advance one grid point and overlap by N−1
   of N points. Normalized polynomial projection weights are computed once
   and convolved across the section. No second cubic, derivative smoothing,
   integration or peak anchor is used.
5. For off-grid queries, linearly interpolate the sampled stress and slope
   estimates **separately**. These overlapping estimates are not a single
   globally differentiable curve; the derivative of the connected stress
   values is a different estimator and is never substituted for the SG slope.
   The spline option continues to use its analytic derivative.
6. Identify supported positive-to-negative engineering-slope crossings. Select
   the **highest-stress crossing**, with latest strain used only for exactly
   equal stresses. Preserve that crossing's stress/strain pair. The former
   tolerance control is removed; saved tolerances cannot reactivate it.
   There is no nearest-crossing fallback or manufactured boundary UTS.
7. UTS inspection, specimen WH and Considère use that same stress/slope pair.
   Landmark averaging transforms and averages both fields with the established
   stage strain/stress scales, without refitting. Every shape contributor must
   support an interval. Full measured/aligned elastic stress remains plotted.

With engineering strain `e` in pp, engineering stress `S`, slope `D=dS/de`
and `f=1+e/100`, use `sigma=S*f`, total true strain `100*log(f)`, and total
hardening `H=sigma+100*f²*D`. Plastic strain is `100*log(f)-100*sigma/E`;
plastic hardening is `H/(1-H/E)` on valid support. WH triangles use converted
table stress and strain, not derivative height. A Considère intersection
therefore does not imply equality of the plastic hardening rate and UTS stress.

Neither current application method uses the adjacent-point noise estimator.
The historical spline comparisons below used it; the new spline uses a strain
scale and optional local peak-overshoot protection. Residual RMS measures
stress agreement and cannot certify derivative quality or physical necking.

## Historical real-data checks: SG versus strength-20 spline

The frozen inventory contains **222 samples in 32 groups**, of which **213**
are eligible for calculated UTS under saved data-use settings. All 222 were
exercised with both methods, including excluded/bad records separately. Source
file and parsed-array hashes were checked before fitting. No source, saved
setting, research export or running application was modified by validation.

All **444 specimen checks** passed shared stress/rate conversion and bounded
Group UTS axis checks. At the original 1% tolerance, SG resolves 207 eligible UTS values; the
spline at strength 20 resolves 206. SG finds one additional brittle crossing
inside a shifted end window, which is explicitly flagged. The remaining six
SG and seven spline cases remain unresolved. No physical necking conclusion is
inferred from the additional mathematical crossing.

Both methods were checked across all **32 landmark groups**. The 31 supported
groups per method preserve the independently evaluated aligned specimen
stress/slope mean and WH/Considère conversion. The remaining brittle group has
no supported mean. Raw elastic prefixes remain present. Mixed SG/spline
composition is also covered by a focused regression.

Seven SG widths were exercised on all samples (1,554 fits). Counts below use
the 213 eligible samples; stress overshoot measures the sampled fitted stress
against the recorded maximum, independently of the selected slope crossing.

| Full window (pp) | Resolved UTS | Multiple crossings | Stress overshoot >1 MPa |
|---:|---:|---:|---:|
| 0.15 | 211 | 183 | 0 |
| 0.20 | 210 | 174 | 0 |
| 0.30 | 210 | 136 | 0 |
| **0.40** | **207** | **98** | **0** |
| 0.50 | 206 | 77 | 1 |
| 0.75 | 206 | 34 | 4 |
| 1.00 | 206 | 20 | 6 |

The initial 0.40 pp recommendation was rejected after direct derivative review:
residual fluctuations were unacceptable for the intended WH plots. The default
is now 0.75 pp. The sweep also shows why that is not a universal solution: four
eligible records had more than 1 MPa fitted-stress overshoot at sharp falls.
Those cases remain explicit review items. The direct SG local slopes are
unchanged; no extra fit or derivative smoothing has been added.
Second-derivative sign changes are diagnostic, not an automatic monotonicity
constraint or a universal smoothing-success condition.

At the tested fitting defaults, the spline has 58 multiple-crossing cases versus SG's
98. Some dense records retain extremely noisy spline derivatives at strength
20, despite small stress residuals. Both methods retain these review cases;
there is no silent replacement of their method or automatic exclusion.

For the 206 eligible samples resolved by both **using the original 1% selection
tolerance**, the median absolute difference
in selected UTS is **0.0511 MPa**, and uniform elongation **0.0845 pp**. The
95th-percentile differences are **10.565 MPa** and **4.006 pp**; maxima are
**10.983 MPa** and **5.447 pp**. These include the requested latest-within-1%
selection rule: late noise crossings in a shallow descending stress trace can
move the selected strain substantially. Comparing the highest crossing instead
gives median/95th-percentile stress differences of **0.0411/0.3286 MPa** and
strain differences of **0.0556/0.2572 pp**. The private CSV includes both, so
selection-convention effects are distinguishable from stress-fit differences.

Review flags cover zero/multiple crossings, confirmed recoil, competing peaks
spanning more than 0.1 strain pp, substantial stress overshoot and SG end-window
influence. The overshoot review threshold is max(1 MPa, 0.1% of the measured
maximum); this differs intentionally from the fixed 1 MPa reporting column.
View bounds crop derivative extremes only; full arrays and Show extreme values remain
available. No output is forced to look smooth or meet its marker.

## Historical tolerance revision — superseded by highest-crossing selection

The default allowance was reduced from 1% to 0.1% following inspection of
late ripple crossings on declining traces. Explicit saved values are retained.
This changes candidate selection only; it cannot repair an inadequately
smoothed derivative. The original 1% comparison above remains historical.

Re-selecting candidates from the same cached fits, without refitting, gives
these absolute SG–spline differences across the same 206 eligible pairs:

| Allowance | Median UTS (MPa) | 95th UTS (MPa) | Median UE (pp) | 95th UE (pp) |
|---:|---:|---:|---:|---:|
| Highest only | 0.0411 | 0.3286 | 0.0556 | 0.2572 |
| 0.1% | 0.0529 | 0.7515 | 0.0845 | 0.8050 |
| 1% | 0.0511 | 10.5650 | 0.0845 | 4.0064 |

The number of spline selections more than 1 strain pp later than their own
highest crossing falls from 42 to 9; SG falls from 15 to 10. A narrow stress
allowance can still admit widely separated crossings on a flat curve. Four
real-case plots retain raw data, both current fits, old-LP stress, all three
selection rules and the total-strain crossing residual. No research files or
personal saved settings were changed. Eight real-case recomputations (four
samples, both methods) confirm these candidate selections and unchanged fitted
stress/slope arrays. All 49 focused selection, settings and shared-consumer
tests pass with the revised default.

## Automated verification

- SG values and own first derivatives match SciPy's SG implementation for
  orders 1–5, including shifted end windows. Wide high-order polynomial
  reproduction checks numerical conditioning without a stress anchor.
- Both methods, latest/highest selection, no-root/recoil/gap handling, raw
  plateaus, end-window warnings, mixed landmark composition, elastic display,
  bounded axes, settings persistence and background-worker propagation are
  covered by tests.
- Full suite before the tolerance revision: **912 discovered; 898 passed and 14 skipped**, combining the
  restricted run with the separately passing read-only process-list check.
  Four native Tk cases require an interactive desktop; ten existing skips
  remain. No test server was left running.

Private scientific plots show the same raw acquisitions and identities with
SG 0.40 pp, SG 0.75 pp and spline strength 20. They include broad peaks, sharp
drops, a brittle end-window crossing, recoil, bad extensometer data and the
largest method disagreements. Historical old-LP comparisons retain that old
method's original highest-peak rule and plastic-domain window, so those deltas
must not be interpreted as a smoothing-method-only experiment.


## Highest crossing and wider SG default — 2026-12-26

The latest-within-0.1% convention still selected separate, lower secondary
maxima and late bumps on shallow declines. Paired real-data plots separated
highest-crossing changes from this selection effect and exposed the old LP
post-peak search cutoff. At the user's direction, the allowance is removed
entirely, including existing saved analysis/group allowances. Highest supported
crossing selection applies identically to SG and spline. UTS method identity
changes to invalidate cached older selections. Raw plateaus retain their last
point only at the exact maximum stress.

The SG default is 0.75 engineering-strain pp, order 2; explicitly saved custom
windows are preserved. Both methods are rechecked on the frozen real-data
inventory with highest-crossing selection, shared-consumer checks, landmark
composition, elastic prefixes and bounded axes. Private figures compare the
0.40 and 0.75 pp derivatives and expose the sharp-drop overshoot cases instead
of treating lower crossing counts as proof of adequate smoothing. Historical
figures and their selection rules remain labelled rather than overwritten.

Final verification used all 222 real records in 32 groups with unchanged
source-file and parsed-array hashes. Counts below exclude the nine records
already ineligible for UTS; those records were still exercised diagnostically.

| Current method | UTS resolved / eligible | Multiple descending crossings | Maximum crossing count | Fitted-stress overshoot >1 MPa |
| --- | ---: | ---: | ---: | ---: |
| SG 0.75 pp, order 2 | 206 / 213 | 34 | 6 | 4 |
| Spline 0.50 pp, sharp-peak protection | 206 / 213 | 50 | 7 | 0 |

Every resolved result equals its highest supported crossing. All 444 specimen
checks passed for shared WH/Considère stress and coordinate-converted rates,
along with bounded Group UTS axes. Both methods' 31 supported landmark groups
match independent specimen composition and retain measured elastic stress.
The brittle group remains unsupported; no fallback result was invented.

SG's four flagged fitted-stress overshoots are 1.87–2.35 MPa. Their selected UTS
values are instead 0.16–0.44 MPa below the recorded peak. The distinction matters:
SG's central stress estimates and own-polynomial slope estimates are shared,
but the derivative of the connected central-stress line is not the SG slope.
Private plots explicitly show both fields near each sharp drop, alongside the
0.40 pp comparison and retained spline. Neither fewer crossings nor a small
stress residual certifies derivative quality or makes 0.75 pp universally safe.

The final local suite discovered 920 tests: 905 passed and 15 skipped, including
unavailable native-desktop/platform checks. Regression tests exercise ignored
saved analysis/group allowances, highest selection even for a secondary peak
less than 0.1% lower, preserved explicit SG windows, and the removed control's
absence from worker policies and newly saved settings. No real-data test server
was started. Research identities, inputs and generated figures remain private.
