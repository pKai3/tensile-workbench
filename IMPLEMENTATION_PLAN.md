# Implementation record

## Change notes — 2026-12-26

### Remove root compatibility clutter — completed 2026-12-26

- Follow-up to `a688852`: the user rejected leaving the old root file pile.
  Remove 65 internal wrappers; retain only the workbench, startup and standalone
  core entry points used by existing notebooks and copied analysis projects.
- First-party imports now use canonical package paths. A lazy compatibility
  resolver inside `tensile` supports old internal imports after an existing
  entry point or the package is loaded. No Python installation/startup hook,
  environment change, scientific change or personal-file migration is needed.
- Launch preflight checks packaged files and imports. Actual update rehearsals
  from both flat commit `830e8c7` and `a688852` pass, including removal/rollback
  of all 65 obsolete files and preservation of settings/data/environment
  pointers. Both reuse the existing environment with zero setup calls.
- Full regression run exercised 930 tests in 167.850 seconds with 15 host/
  platform skips and zero retained widgets. Its only failure was a test still
  expecting the old module name in `sys.modules`; after updating that assertion
  and the lightweight-import guard, all 31 environment tests pass on rerun.
  Numerical and UI implementations are unchanged; only their import consumers
  and bootstrap validation use the new paths.

### Application package organization — completed 2026-12-26

- User requested a TEM-style source organization without reinstalling. Finish
  the filter/test batch first, then group application implementations by
  responsibility. Preserve existing imports, launcher paths, external Python
  environment pointers, saved settings and data locations.
- Grouped 68 implementation modules into `tensile/app`, `analysis`, `data`,
  `storage`, `plotting`, `ui` and `runtime`. Legacy root files alias canonical
  modules; internal imports use package paths. Resource/default-root resolution
  uses one application root. Keep private engine globals for both packaged and
  copied legacy project folders. No dependency, numerical, launcher or updater
  implementation changes; no architecture diagram refresh or release.
- Real update rehearsal from copied flat commit `830e8c7` to a private candidate
  passes actual preflight/import checks, reuses the existing environment without
  setup, preserves synthetic personal/data/output files and verifies rollback.
  Old/new import identity, historical worker pickle lookup, alternate working
  directory resources and isolated engine loaders pass focused checks.
- Full suite passes: 930 cases in 170.573 seconds, 15 platform/host skips,
  zero failures/errors and zero retained widgets after collection. Three
  compatibility tests cover legacy imports/pickles, resources and isolated
  workspace engines. AST comparison confirms numerical implementations are
  unchanged apart from imports. The real-data prefilter audit also completed.

### Filter controls and test-suite cleanup — completed 2026-12-26 (`830e8c7`)

- User-directed: centre the sample-folder disclosure carets and arrange shared
  fit controls in their actual processing order: plastic support/modulus,
  Hampel, rolling median, then SG/spline. Keep explanations in accessible help.
  Numerical processing and saved filter settings are unchanged.
- UTS zoom now changes axes only, retaining the recorded and supported fitted
  traces through the window edges. Shared axes and manual zoom can reveal the
  retained data; no extrapolation or fitted-value changes. Rename All values
  to Show extreme values: this controls derivative-driven automatic Y limits.
- Review the prefilters on the existing complete real-data cohort, comparing
  no prefilter, Hampel, median and both with SG, spline and smoothing disabled.
  Use read-only inputs and private results; do not change personal settings.
- Completed 1,998 comparisons over all 222 curves / 32 groups without errors;
  all source hashes are unchanged. With SG 0.75 pp/order 2, Hampel changes
  input points for 66/213 eligible specimens (median/max absolute UTS change
  0/0.110 MPa); median changes 213/213 (0.0083/0.294 MPa). Maximum absolute
  uniform-elongation changes are 0.158 and 0.222 engineering-strain pp. Spline
  and unsmoothed comparisons are retained in private results. These measure
  sensitivity, not improved accuracy; neither prefilter replaces stress
  smoothing. Keep both optional and disabled by default.
- Isolate test-owned workbenches, widgets (including layout/style models) and
  figures per case. Keep launcher-only checks independent of analysis imports.
- Consolidate palette/order rendering and both-method fit-reuse assertions;
  remove cosmetic constants and move pure order validation out of a specimen
  fixture. Remove only identical zero-noise seed repetitions from fracture
  sweeps; preserve the other scientific scenarios and edge cases. Retain and
  explicitly identify historical spline compatibility coverage.
- Reuse the full analysis workflow as the main/release gate instead of running
  it twice. Fold standalone Windows-bootstrap checks into desktop checks with
  the union of path triggers. The full macOS suite also owns the updater unit
  checks on push/PR; standalone manual desktop checks remain self-contained.
  Retain native launcher and release prerequisites.
- Full local suite: 931 cases / 166.419 seconds before, 927 / 170.755 seconds
  after (2.6% slower with resource cleanup and the expanded zoom display).
  Registered widgets remaining after GC: 559,017 before, zero after. Fifteen
  identical platform/host skips; the baseline template test initially lacked
  the temporary environment’s Jupyter resource path and passes on corrected
  rerun (0.084 seconds). The cleaned full run passes, including traitlets
  deprecation-as-error checks. No claim of a single-pass speed improvement.
  The CI reduction removes one duplicate full macOS suite on main, repeated
  macOS updater tests, and the separate duplicate Windows bootstrap job.
  Workflow validation passes actionlint; scientific cases remain in every
  full run, including both-method noisy/clean sharing and fracture edge cases.

### CI runtime allowance and duplicate checks — implemented 2026-12-26

- Investigated the cancelled PR analysis check at `e50e28b`: GitHub stopped it
  at the 20-minute job limit after checkout DNS and dependency-download retries.
  No test assertion failed before cancellation. The push run on the same commit
  passed all 931 cases (10 platform skips), with 758.875 seconds in the suite.
- Give both branch/PR and release analysis jobs 35 minutes including setup, with an
  independent 25-minute limit on the full test step. Retain every test, runtime
  requirement and release dependency. No application or numerical change.
- Validation: actionlint passes for all four workflows; all seven release-preparation
  tests pass on synthetic repositories.
- User-directed follow-up: same-repository PR events skip duplicate analysis,
  desktop-update and Windows-bootstrap jobs; branch pushes remain checked.
  Fork PR events still run, as do manual and reusable release workflows. TEM's
  current main/local workflow files were inspected; both still had duplicate
  push/PR execution, so there was no landed implementation to copy.
- Further proposal, not implemented: reduce repeated UI fixture/render setup.
  The successful CI log contains 931 unique test IDs; group-order and
  colour-palette tests alone account for approximately 96 seconds. Preserve
  scientific invariants and edge-case coverage while separating quick feedback
  from comprehensive integration checks.

### Automatic plot updates and compact fit warnings — implemented 2026-12-26

- Remove the auto-update option. Every analysis updates in the background on
  opening and when its selections/settings change, including analyses saved
  with the retired pause preference. Headless/script rendering stays explicit.
- Label the optional action **Redraw plots**, with a visible automatic-update
  note and help explaining that no manual click is required after editing.
- Replace long group UTS/yield warning paragraphs with compact labelled badges;
  reveal complete warnings on hover, keyboard focus or tap. Allow headings to
  expand instead of placing warnings inside a fixed-height scrolling area.
- Preserve numerical calculations, local progress, deferred folded plots,
  instant removal, cancellation guards and current-result export checks. Table
  refreshes retain pending plots; selected source changes restart current results.
- Validation: the full suite exercised 931 cases with 15 existing skips. Its
  only two failures were assertions expecting retired UI wording; both were
  updated and all eight tests in their modules pass on rerun. Startup checks
  cover old enabled/disabled/missing preferences and real background completion
  without a manual click. Warning checks cover all three UTS view modes.
  No numerical method or research input changed.

### Usable peak fallbacks, local progress and memory — implemented 2026-12-26

- User-directed: when a supported descending crossing cannot be selected, use
  the maximum of the retained fitted stress curve on the measured-peak branch,
  or the recorded maximum if it has no fitted support. Missing peak coordinates
  stay unavailable. The result and its elongation estimate are review-flagged;
  actual slopes remain untouched and Considère reports no confirmed crossing.
- Loading popups/page-wide input traps are removed. Pending specimen cells,
  group summaries, individual fit cards, group-review plots and inspector values
  show local progress. Table updates and review loading use background jobs;
  stale/cancelled work cannot publish over newer settings.
- Current-group UTS/yield widgets survive unrelated group selection changes.
  Invalidation follows that group's rows, source generation and fit inputs.
  A specimen inspection no longer loads unrelated groups along its lookup path.
- Reproduced and repaired layout/style-widget retention: 15 redraws of one UTS
  review left 90 registrations previously, and zero extra registrations after
  the fix. Apply owned-widget cleanup to plot, inspector and comparison views.
- Bound derived caches by serialized size and entry count (models 96 MiB,
  previews 128 MiB, tables 32 MiB; one oversized current entry is permitted).
  Release duplicate Future payload bytes, completed-job callback cycles, and
  worker idle request/results. These budgets exclude active views, loaded raw
  records and process overhead; a fresh live-session footprint still needs
  observation. The single high-memory snapshot alone did not prove a leak.
- Both methods rechecked on all 222 real records / 32 groups. All existing
  supported selections are bit-for-bit unchanged. The seven brittle Max
  specimens now have usable, flagged maxima: 213/213 UTS-eligible specimens
  and 32/32 landmark groups produce results for each method. Shared WH/Considère
  arrays, independent group composition, elastic prefixes and bounded axes pass.
  Additional static/interactive Max rendering passes with its real, nonzero
  crossing residual; no fake intersection is added. No research files changed
  and no real-data test server was started.
- Regression checks cover local pending/error/cancel states, unchanged-group
  widget identity, asynchronous review completion, cleanup, cache budgets and
  Future payload release. Full suite: 929 discovered, 914 passed, 15 skipped
  (native-desktop/process-list integration and existing platform skips). A final
  unresolved-result audit-label check also passed all 37 focused numerical tests.

### Highest crossing and wider SG default — implemented 2026-12-26

- User-directed: remove the lower/later-peak allowance entirely. Always select
  the highest-stress supported descending crossing; use the latest only for an
  exact stress tie. Retired saved analysis/group allowances cannot restore it.
- Remove the allowance control and its audit/export fields. Keep multiple/zero
  crossing, recoil, SG boundary and overshoot review. Invalidate older cached
  selections; specimen/group UTS, WH and Considère share the selected endpoint.
- Change the default SG full window from 0.40 to 0.75 engineering-strain pp,
  order 2. The earlier recommendation was not adequate on real derivative
  plots. Preserve explicitly saved custom windows and the selectable spline.
  No extra fit, derivative filter or automatic method substitution is added.
- Rechecked all 222 real records across 32 groups with both methods. Highest
  selection, shared specimen WH/Considère, bounded review axes and all 31
  supported landmark groups pass; the brittle group remains unsupported.
  Each method resolves 206 of 213 UTS-eligible records. SG 0.75 pp retains four
  fitted-stress overshoot flags (1.87–2.35 MPa) near sharp drops; these are not
  overshoots of the selected UTS values. Private plots show actual 0.40/0.75 pp
  stress and derivative comparisons plus all four flagged cases.
- Full suite: 920 discovered, 905 passed, 15 skipped. No real-data test server
  was started. See [the validation note](docs/validation/shared-sg-local-slopes.md).

### Strain-scale spline with sharp-peak protection — implemented 2026-12-26

- Implementation commit: `ac97a8e` (feature PR #2).
- User-directed: replace the inadequate adjacent-point noise-based spline
  control with a useful default or per-specimen adaptation. SG remains the
  default; the then-current 0.40 pp window is superseded by 0.75 pp above.
- Adopt a natural cubic spline with strain-cell residual weights and a 0.50
  engineering-strain pp scale. No DER_SNR or neighbouring-point noise estimate
  controls the application spline. Preserve the old strength as inactive legacy
  state rather than converting its units.
- Protect sharp peaks by reducing scale in 20% steps when near-peak fitted
  maxima exceed nearby measured stress by more than 0.02% of the measured peak.
  Stop at 0.05 pp; flag an unmet guard. Expose effective scales and residual RMS.
  Preserve broad secondary maxima. The 0.1% selection used in this step is
  superseded by highest-crossing selection above.
- Reuse the retained spline and analytic derivative everywhere, including exact
  landmark composition. No second fit, forced marker alignment, raw elastic/YS
  change or automatic exclusion. New controls propagate to background workers.
- Final implementation exercised on all 222 real records and 32 groups, with
  shared-consumer, independent landmark composition, elastic-prefix and axis
  checks. Private comparisons summarize paired deltas by sample group; only
  conspicuous individual cases need separate inspection. See
  [the validation note](docs/validation/strain-scale-spline.md).
- Full suite: 920 discovered, 905 passed, 15 skipped, including unavailable
  native-desktop cases. No real-data test server was started.

### Narrower crossing-selection allowance — superseded

- User-directed revision: reduce the default Peak tolerance from 1% to 0.1%.
  Explicit saved analysis/group settings remain unchanged. Highest-crossing,
  SG/spline fitting, derivative conversion and review rules are unchanged.
- Inspection of the existing all-data comparison found that a 1% stress
  allowance can select late ripple crossings on a declining trace, well after
  its main peak. Re-selecting the same fitted candidates at 0.1% substantially
  reduces this effect but does not establish adequate smoothing or necking.
- Private plots compare highest, latest-within-0.1%, and latest-within-1%
  crossings on four real edge cases. Preserve the earlier 1% comparison as
  historical evidence; do not relabel its statistics as 0.1% results.
- Verification: 49 focused selection/settings/consumer tests pass. Eight real
  edge-case recomputations reproduce cached-candidate selection exactly and
  preserve fitted stress and slope arrays.

### Shared SG local slopes and retained spline — implemented 2026-12-26

- Implementation commit: `2cf8ffd` (feature PR #2).
- Approved: retain both methods, default to SG, and use each local SG
  polynomial's central stress and own slope throughout UTS, WH and Considère.
  The rejected SG-stress → cubic → derivative candidate was not promoted.
  SG windows advance one uniform-grid point; off-grid stress and slope queries
  interpolate their sampled estimates linearly. No second fit, reintegration
  or peak anchor. These estimates are not one globally differentiable curve.
- Initial default (superseded above): 0.40 engineering-strain pp, order 2. The
  first window sweep suggested 0.30–0.50 pp; direct derivative review rejected
  that recommendation. Wider group
  windows can suppress broad-peak ripples but may distort sharp drops. The
  strength-20 spline retained in this step is superseded by the strain-scale
  revision above; its historical noise estimate never controlled SG.
- Initially approved selection (superseded above): latest supported descending crossing within 1% of the
  highest crossing stress, adjustable via Peak tolerance. Preserve the selected
  stress/strain pair and audit the highest crossing, stress loss and eligible
  strain span. This is a selection convention, not estimated uncertainty.
- Carry stress and slope together through exact landmark alignment/averaging,
  including stage scales, gaps and actual corners. Keep raw elastic/YS
  calculations, full elastic stress display, fracture endpoints, UTS stress
  markers and bounded Group UTS axes. No automatic exclusion or no-crossing
  fallback is introduced.
- Confirmed recoil trims the returning branch from its actual high-water point.
  Require measured post-peak support. Flag zero/multiple crossings, broad
  near-equal crossings, fitted-stress overshoot and SG end-window influence.
  Method-dependent brittle crossings remain visible for review.
- Validation: all 222 real records in 32 groups exercised with both methods;
  seven SG widths exercised on the same immutable inputs (1,554 fits). Private
  source/array hashes and specimen identities are retained with the comparison.
  Stress and converted slopes agree between shared consumers; source data,
  personal settings and running workbench were not changed by validation.
  Final test/group results and aggregate figures are recorded in
  [the numerical validation note](docs/validation/shared-sg-local-slopes.md).

### Bounded UTS review display — implemented

- Automatic UTS review Y limits retain stress traces and UTS markers while
  bounding derivative-driven expansion to −1 to 5 times the displayed peak
  stress (plus padding). Full curve retains the recorded strain range.
  Shared axes combine these bounded ranges instead of spreading one extreme
  derivative across the entire specimen grid.
- Show a visible notice when derivatives extend beyond the displayed range.
  All values restores the complete numeric range without recomputing fits;
  manual axis limits retain priority. Label the ordinate as true stress.
- Verification: 24 focused UI, yield and shared-curve tests pass. Read-only
  validation of all 14 real B007 records reproduces the existing strength-15
  UTS values and derivative arrays exactly; the new bounds alter display only.
  The proposed strain-scale smoothing method remains an external diagnostic
  experiment and is not installed by this change.

## Change notes — 2026-12-25

### Explicit Considère stress basis — implemented

- Label main and inset axes as true stress and work-hardening rate. UTS hover
  labels say "True stress at Calc UTS" and include engineering Calc UTS for
  direct comparison with the tables. No plotted coordinates or calculations
  change; a read-only check confirms the reported discrepancy is exactly the
  engineering-to-true stress conversion at the group's UTS strain.

### UTS stress markers — implemented

- WH triangles use the calculated specimen UTS stress and strain, converted
  to true stress and true plastic strain. Group triangles use the existing
  group UTS/UE property landmarks. Neither ordinate is sampled from a derivative,
  and derivative support no longer hides or relocates a valid UTS marker.
- Optional bars use specimen UTS stress/strain scatter, not hardening-rate
  scatter. Labels identify the displayed stress basis. Fits, derivatives,
  table properties and Considère calculations are unchanged.
- Verification: 49 focused tests pass. Marker regressions change derivative
  height and truncate its support while checking unchanged UTS coordinates,
  SD bars, automatic bounds and static/interactive consistency.

### Interactive curve fidelity — reverted after user review

- Disable Plotly's additional screen-space line simplification so the existing
  sampled curve is retained when zooming out. This changes drawing only: no
  added smoothing, numerical-method change, marker movement or export-value
  change. The existing 4,000-point cap for dense interactive previews remains;
  the current 800-point WH traces are below that cap.
- Verification: 21 plot/Considère tests pass; an 800-point synthetic curve keeps
  identical coordinates at two view widths with renderer simplification off.
- User reported no visual improvement; restored Plotly's default simplification.

### Landmark derivative fidelity and elastic stress display — implemented

- Remove the independent spline/noise estimate on the resampled landmark mean.
  Compose the existing specimen polynomials using the established stage strain
  alignment and stress scaling, then average their coefficients exactly.
  Group WH and Considère share this curve and its analytic derivative; no
  specimen drops out within supported intervals, and missing support stays a gap.
- Align the already-supported specimen UTS maxima at the mean UTS landmark.
  Preserve actual stage corners and raw-mode undefined peak derivatives.
  Remove the now-unused construction of a post-UTS mean for a second fit.
- Restore measured elastic stress in every Considère layout and specimen context.
  Keep spline fitting and hardening restricted to plastic support; retain the
  restored raw elastic/offset-yield calculation and smoothing default 20.
- Validation: 115 focused tests pass, including exact analytic alignment and
  derivatives, missing-support and elastic-prefix regressions, plus read-only checks of both the
  heat-treatment and CO₂ analyses. No research plots/tables or settings written.

## Change notes — 2026-11-11

### Consistent controls and specimen review settings — implemented

- Adopt TEM Workbench's control geometry: 6 px corners, 36 px control heights,
  10 px panel corners, shared system typography, focus outlines and hover borders.
  Apply it to both themes without replacing the illustrated selectors or the
  compact controls within data tables.
- Align the property toolbar and filters using a single spacing rule, natural
  label widths and consistent row gaps. Wrap controls on narrow pages; keep tab
  names readable with horizontal scrolling when needed. Give ordinary text its
  own line spacing rather than inheriting the control height.
- Move the R² warning threshold into a Review settings popup alongside specimen
  table actions. Keep specimen warnings inside that section. Opening or closing
  settings does not calculate properties; the existing global threshold and save
  behaviour are unchanged.
- Verification: 67 focused UI, theme, elastic-fit, layout and startup checks
  passed. Synthetic browser checks covered both themes, rounded panels and
  fields, aligned filter controls, narrow layouts and the relocated threshold;
  no JavaScript errors observed.

### Release startup-check dependency fix — implemented

- Load contextual-help components only when constructing the property-plot
  editor. Keep saved-setting validation and the launcher's quick check free of
  interface dependencies; the compact workspace change had broken that boundary.
- Verification: all 44 focused environment, web-interface and required-location
  checks passed, including the nine preflight failures reported by release CI.

### Sample visibility without experimental recalculation — implemented

- Showing/hiding bundled examples refreshes only their inventory. Reuse the
  experimental group inventory, loaded curves, calculated tables and previews;
  do not rescan experimental folders or reread their CSVs for this action.
- Refresh the group selector without resetting the current analysis. Keep
  displayed plots, tables and export readiness when no contributing groups
  change, including with live preview enabled. Previously selected examples
  still enter/leave the analysis when revealed/hidden; preserve their saved
  selection, exclusions and ordering.
- Verification: 33 focused checks passed, including guarded CSV/discovery and
  calculation calls, result-object retention, both live-preview states, sample
  preference persistence/rollback, project watching and group ordering.

### Compact workspace and explicit data-use effects — implemented

- Give analysis, name, title and group-label controls sensible maximum widths;
  align project filtering, search, sample visibility and refresh in one wrapping
  toolbar. Keep healthy folder-watch, move-check and sample-visibility messages
  out of permanent page rows. Errors and pending reviews remain visible.
- Use compact inline help icons for routine guidance; move palette, backup,
  plot-variant and location-chart explanations into contextual help. Keep save
  status brief, with revision information available on hover.
- Add a hover/focus comparison beside Data use showing retained properties and
  curve contributions for every mode. Show a short effect summary below partial
  exclusions and provide native help for each dropdown option. Derive the guide
  from the existing property/curve eligibility rules; numerical behaviour is
  unchanged. Explain that eligible properties still feed landmark anchors,
  while omitted EL removes individual strength–EL pairs.
- Verification: 71 focused synthetic checks passed. Browser verification covered
  compact control alignment, hidden routine notices, saved partial exclusions
  and the comparison guide. No JavaScript errors observed; the isolated preview
  server and its kernel were stopped and checked for exit.

### Inline contextual help — implemented

- Place help beside related controls in plot galleries, table filters, group
  reviews, the inspector, variable editors and settings. Keep responsive wrapping
  for narrow windows, without reserving a separate row for each help prompt.
- Rename the manual move-check action to **Check now**; its tooltip explains that
  startup and settled folder changes trigger checks automatically. Migration
  approval remains explicit.
- Verification: 58 focused checks passed; synthetic browser checks confirmed
  inline gallery help and compact variable controls, with no JavaScript errors.
  The isolated preview and its kernel were stopped afterwards.

### Plot-control grouping and consistent card sizing — implemented

- Separate display mode and specimen visibility into labelled rows.
- Use matching responsive columns across plot-type sections, up to four per row.
  Keep empty slots in shorter rows instead of stretching the remaining cards;
  align card heights and Settings buttons within each row.
- Replace group-order, custom-variable and gauge-reconstruction expanders with
  compact illustrated buttons and popups. Reuse the existing editors and save
  behaviour, including deferred specimen-variable loading; support Done, Escape,
  outside click and keyboard focus return.
- Use a shared browser-modal shell for plot and workspace settings. Centre it
  in the viewport even within scrolling notebook containers; lock background
  scrolling while retaining scrolling inside the popup. Require backdrop
  pointer-down and click before dismissal, preventing tab-layout changes from
  accidentally closing Custom variables. Keep help and loading indicators in
  the dialog's top layer.
- Keep Custom variables at a fixed responsive height across both tabs. Scroll
  the contents within the dialog while retaining its title and Done button.
- Preserve existing scrollbar gutters while locking background scroll, so the
  centred main panel does not shift sideways on popup open/close.
- Match TEM Workbench's header: LOCAL ANALYSIS, application title, running version
  and a live local-Python connection badge. Remove the introductory paragraph.
  Observe the existing kernel connection rather than adding polling or marking
  lengthy calculations as disconnected.
- Validation: 86 focused checks passed; synthetic browser checks covered narrow
  and wide card grids, all workspace popups, repeated variable-tab switches,
  scroll locking, viewport centring, help, Escape and focus return.

### Folder/project workflow — approved and implemented

- Reuse TEM's named-source management workflow: Add/Remove projects, browse
  source/output folders, optional project output, and main output for combined
  analyses. Reject overlapping sources/output locations. Preserve original IDs;
  namespace additional groups by project name. Project renames use reviewed
  content matching; changing a project's root path retains its relative IDs.
- Add project and text filters without changing hidden group selections.
- Watch CSV/PDF metadata every 15 seconds while visible and idle. Require two
  stable scans; pause during edits, popups and calculations. Refresh discovery
  and move proposals, retain unrelated curve caches, and invalidate affected
  outputs instead of doing expensive analysis in the background. Stop the
  watcher when a workspace is replaced/restored or its browser view is closed.
- Generalise SHA-256 move matching across independent roots. Preserve explicit
  approval per group, duplicate/conflict rejection, and rehash at approval.
- Keep Tensile's existing checksummed, rotating external backup vault (more
  extensive than TEM's settings recovery). Include source configuration in its
  validation and snapshots; protect snapshots before source changes/migration.
- Verification: 90 focused synthetic checks passed, covering independent duplicate group names,
  cross-project moves, ambiguous copies, unavailable/relinked roots, filtering,
  output routing, watcher debounce and settings/backup compatibility.
- Browser verification confirmed folder navigation, readable project controls,
  selection-preserving project filtering and automatic appearance of a newly
  copied group. No JavaScript errors; temporary server and both kernels stopped.

### Consistent group editing and compact display choices — implemented

- Follow the saved sample-group order in Labels and colours and the shared
  group-override selector. Preserve the selected group and pending label/colour
  edits during reordering; refresh correctly on selection and analysis changes.
- Replace renderer/individual-display dropdowns and checkboxes with illustrated
  selectors. Keep the existing saved settings and export behaviour compatible.
- Show routine ⓘ help in floating hover/focus previews, without page expansion;
  keyboard and touch activation remain available.
- Require preview-server cleanup in AGENTS.md. Verification uses an isolated
  temporary launch entry, synthetic data and an automatic shutdown limit, then
  explicitly stops and verifies cleanup before finishing.
- Verification: focused group-order, palette, saved-display-mode and existing UI/
  theme checks pass. Browser verification confirms illustrated selections and
  floating keyboard help; the preview server and process group have exited.
- Release follow-up: update three curve-only assertions for the new default
  marker traces and complete the browser mock used by the zoom/theme probe.
  All 23 partial-data and plot-loading checks pass with strict traitlets warnings.
- Keep hover-help dependencies local to the variable editor so startup settings
  validation remains lightweight. Isolate count-reconciliation checks from the
  representative-curve UI refresh. All 37 setup and required-location checks pass.

### Compact help, illustrated views and review acknowledgements — implemented

- Make plot-card bodies clickable while keeping Settings separate. Open settings
  in a popup with keyboard focus handling, Escape, outside-click and Done dismissal.
  Preserve existing controls, autosave and saved definitions.
- Replace permanent instruction blocks with hover help and expandable ⓘ labels
  across the workspace, tables, variables, inspectors and plot settings/gallery.
  Keep active checks and result status visible. Avoid widget-container tooltips,
  which trigger a JavaScript error in the installed widget frontend.
- Illustrate group Measured/Landmark-aligned and inspector Yield/Failure/Full
  selectors; start all group property markers enabled. Preserve SVG backgrounds
  in dark buttons and give the plot action row proper spacing.
- Bound Plotly zoom/pan to each initial view; refresh the limits when changing
  inspector views or shared yield-fit axes. No measurement processing changes.
- Save reversible acknowledgements per specimen, bound to source/summary hashes,
  calculated results and checks. Remove acknowledged notifications from review
  counts and filters; preserve diagnostics in the inspector and Excel Audit.
  Carry saved acknowledgements through confirmed group moves. Changed checks
  require review again; numerical results and inclusion are unaffected.
- Verification: focused UI, inspector, theme, migration, export, acknowledgement
  and zoom-bound checks pass. Browser review with synthetic data confirms card
  selection, illustrated dark-theme controls, popup rendering and keyboard
  dismissal. No research data or saved analyses were changed.

### Plot selection and control guidance — implemented

- Open specimen properties by default. Keep its existing collapse control and
  calculation behaviour.
- Replace the long plot-selector stack with three categories of responsive
  cards, each with a lightweight SVG sketch and short description. Retain the
  existing selection widgets, saved definitions, shared controls and plot order.
  Expand one settings card to the full row at a time.
- Add labelled action icons, gear-labelled plot settings and native tooltips
  across analysis editing, import/export, custom variables and specimen review.
  Keep text labels alongside icons and fit button widths to their contents.
- Verification: 33 focused existing checks pass, covering analysis persistence,
  group order, variants, inspector layout, themes, variables and deployment
  preflight. Visual review uses a separate synthetic-data preview.

## Change notes — 2026-11-06

### Explicit platform names for installation and launch — implemented

- Rename the four public entry files to `Install/Launch Tensile Workbench -
  Windows.bat` and `Install/Launch Tensile Workbench - macOS.command`. Update
  app paths, repair messages, instructions and shell/bootstrap checks together.
- Retire unchanged old wrappers after installation, with recoverable backups.
  Preserve modified files and symlinks. Keep installed app/shortcut names and
  personal settings unchanged.
- Verification: 77 focused platform/setup checks pass (five Windows-only skips
  on this Mac); native Windows execution is covered by GitHub CI. The renamed
  macOS launcher compiles and its bundle signature verifies.

### Mac updater speed and shutdown — implemented

- Reuse the installed launcher executable when its bundled Swift source,
  architecture, signature, build recipe and installation path match. Always
  refresh the app metadata, icon, licence and signature; rebuild when validation
  fails. Wire reuse into both staged updates and the standalone installer.
- Fix the observed updater hang: `terminateLater` nested AppKit's quit loop
  inside the polling timer that needed to finish shutdown. Keep the ordinary
  event loop running until the owned server group has exited, then acknowledge
  the updater and terminate. Preserve the updater's independent actual-exit
  check before replacing any files.
- Add focused reuse/preparation checks and an opt-in native event-loop probe
  to the Mac CI job, using dummy child processes and temporary files only.
- Verification: 56 focused installer/updater checks and three native shutdown
  probes pass. The probes cover an active server, an already-stopped server,
  and quitting during shutdown without opening the workbench or user files.

## Change notes — 2026-11-05

### Keep unloading out of loading calculations — implemented

- Select the original acquisition prefix through the first maximum engineering
  stress before sorting strain or resolving duplicate strains. Use this loading
  phase for automatic/manual elastic fits, offset-yield crossings, Instron YS
  marker placement and start-to-UTS landmark shapes. Keep the existing elastic
  window selection thresholds and fracture detector.
- Use the same loading phase for original work hardening and individual WH
  traces, including their exported arrays. Build the post-UTS landmark stage
  from the separately selected fracture prefix; unloading after that endpoint
  cannot re-enter a shape through strain sorting.
- Retain full measurements and endpoint marker/range behaviour in the inspector
  and raw group review. Do not discard a specimen or change its saved overrides
  to make a group average available.
- Show the specimen and underlying cause when a landmark fails, rather than
  presenting the pointwise tail-estimation log as the landmark failure.
- Verification: 136 focused synthetic checks passed, including reversing,
  advancing and fixed-strain unloading, duplicate strain values, automatic and
  manual fits, short post-UTS stages, inspection markers and WH export arrays.
  Read-only numerical checks on the reported group resolve all seven fits and
  both landmark models. No research files, exports or personal settings changed.

## Change notes — 2026-11-04

### Repeated layout warnings — implemented

- Replace unsupported `Layout(gap=...)` arguments with the supported `grid_gap`
  trait across control rows, group selection/review, overrides and plot galleries.
  The browser accepts this as the CSS gap alias for flex and grid layouts.
- Treat Traitlets deprecations as errors in release verification so unsupported
  widget arguments fail checks instead of producing repeated warning output.
- Verification: the full 575-test synthetic suite passes with Traitlets
  deprecations promoted to errors (seven platform skips).

### Automatic updater releases — implemented

- Each completed push to main runs the full synthetic suite and native
  Windows/Mac update checks, then advances the patch version and publishes the
  updater ZIP/checksum. Explicit larger versions and curated notes are retained.
- Package the committed revision; publish only after uploaded digests match.
  Serialize releases, skip superseded runs, atomically push version/tag without
  overwriting concurrent work, and resume interrupted publication without reusing
  a version for different code. Published releases are left unchanged on retry.
- Document the workflow and automatically generated version commit for future
  maintenance. The desktop user's install/restart choice remains unchanged.
- Local verification: 575 tests passed (7 platform skips), including synthetic
  release repositories for version ordering, stale runs, retries and archive
  consistency. Native Windows/Mac checks and the full suite gate publication.
- Run the full release suite on macOS, a supported desktop runtime; Linux
  intentionally fails the app's platform gate and is used only for packaging.
  Use the supported Intel Mac runner pool to avoid the ARM capacity queue.
- Match installed-app isolation in CI with a temporary virtual environment
  outside the checkout. Check the supported runtime and isolation up front so
  setup mistakes fail before dependency installation and the full test run.
- Verify draft assets through their release ID/API URL; GitHub's published-tag
  endpoint returns 404 while a release remains a draft.

### Plot loading and initial theme — implemented

- Keep a chart's space reserved while its colours are applied; reveal it after
  the matching colours are rendered. A five-second browser timeout reveals the available
  plot even if theme communication fails; a later theme update still applies.
- Observe the entire reserved chart area, not a one-pixel sentinel, and preload
  1,000 pixels ahead. A throttled viewport check handles nested scrolling
  containers that clip the observer's margin, plus jumps into a tall card.
- Browser verification: Dark charts reveal without invoking the fallback,
  Light/Dark switches complete, and below-screen cards are already loaded before
  scrolling. Synthetic browser-event checks exercise timeout and late-theme cases.

### Move-protection placement — implemented

- Place move protection immediately above Sample group order, beneath the
  sample-group selector. Move review and approval behaviour are unchanged.
- Updated the layout regression check; included in the passing full synthetic
  suite (566 tests, 7 skipped).

### Interactive dark theme and compact legends — implemented

- Follow the existing browser-local Light/Dark selector across interactive
  galleries, the calculation inspector (including manual fit/EL previews),
  measured/aligned group curves, group yield fits and comparison charts.
  Restyle existing figures without recalculating, changing saved state, or
  resetting zoom, layer choices and edit handles. Newly mounted charts pick up
  the browser's active theme. Static/publication figures are unchanged.
- Match navy backgrounds, light axes/text, grids, tooltips and modebar colours.
  Lift dark trace/marker colours for contrast and restore exact original colours
  in Light. Keep external inspector/group keys consistent with the canvas.
- Use two-column Plotly gallery legends, wrapping labels and reserving height
  by rows beneath the x-axis. Preserve group order and legend click behaviour;
  very narrow panels use one column.
- Verification: full synthetic suite passed (566 tests, 7 skipped). Browser
  checks covered remembered Dark on startup, newly mounted gallery charts,
  two-column legends, inspector/manual-preview styling, group curves, yield-fit
  grids and comparison charts. Theme checks preserve zoom, layer visibility,
  draft edits and saved project bytes; static/export colours remain unchanged.

### Large datasets: CSV import, previews and incremental updates — implemented

- Parse ordinary numeric CSV tokens directly and apply whitespace/decimal-comma
  cleanup only to values that need it. Convert only the measurement channels
  used by the analysis, keeping the original text for units/precision checks.
  Defer persistent on-disk caching as requested.
- Dense interactive gallery lines and measured group-review curves use every
  Nth reading (about 4,000 points), plus endpoints and missing-data boundaries.
  No new smoothing or feature-selection algorithm. Keep property dots/error
  bars exact and retain full-resolution measurements in the inspector,
  calculations, source artists and exports. Overview zoom uses the same subset.
- Create interactive gallery charts near the viewport, or on explicit enlarge;
  discard late visibility events from replaced galleries.
- Fit/EL edits invalidate the changed specimen and affected group results.
  Preserve unrelated in-session properties/models/figures. Keep presentation
  settings out of numeric model keys and skip unchanged table rebuilds, including
  redundant table refreshes with live preview. Include Location/count edits in
  table dependencies so their review messages cannot stay stale.
- Synthetic comparison: 30 tests × 200,000 rows, 16.2 MB per file, 487 MB total.
  Profiled initial properties/tables: 35.39 → 8.13 s. Interactive individual-curve
  conversion: 9.23 → 0.33 s; serialized chart: 157.3 → 3.3 MB. One fit edit:
  31 → 2 specimen-calculation calls (the edited fit and its automatic comparison),
  with no refits of the other 29 specimens. These are local synthetic timings,
  not guarantees for other hardware or all curve shapes.
- Direct import comparison without profiling: one 200,000-row, 15.88 MB,
  six-column CSV, five alternating runs per version. Median 0.651 → 0.355 s
  (1.84× faster); measurement arrays, retained indices and printed-precision
  checks match exactly. The profiled 35.39 → 8.13 s comparison above includes
  profiler overhead and should not be interpreted as a wall-clock speedup.
- Verification: 562 tests pass (seven platform skips), including numeric-token
  compatibility, full-resolution preservation, sampled gaps/endpoints, lazy
  gallery lifecycle and targeted invalidation. An isolated browser gallery
  confirmed viewport loading, explicit enlargement of an unloaded chart and
  return to the gallery. Landmark-resolution changes and explicit result
  invalidation still refresh the review views. Research data/settings were not
  changed or exported; all large fixtures were temporary and synthetic.

## Change notes — 2026-11-03

### Release updates without Git on colleagues' PCs — implemented

- A copied `.git` directory/file must not require colleagues to install Git.
  When Git is unavailable, verify the application against its release manifest
  (or download its original published release) and use the existing file-update
  transaction. Keep Git metadata, personal settings and research files intact.
- Record the release-update method in the installed manifest, so later Git/PATH
  changes cannot silently switch that installation back to checkout updates.
  Available Git checkouts retain clean/fast-forward checks; discover optional
  Windows/GitHub Desktop installations outside PATH.
- Accept only verified CRLF/LF equivalence for UTF-8 text during adoption; keep
  exact original hashes for backup and rollback. Code edits, missing files,
  unsafe paths and conflicting new files still block replacement. Line endings
  alone do not rebuild the dependency environment.
- Publish 1.0.2 and document the one-time manual repair needed by already blocked
  older updaters. No Git installation or Git-history deletion is required.
- Verification: 38 focused updater checks pass, including no-Git adoption with
  and without a manifest, update/rollback preservation, Windows line endings,
  edit rejection and persistence of release mode. Full suite: 553 tests,
  seven platform skips. Native Windows/Mac checks gate the release.

### One install / launch workflow per platform — implemented

- Remove duplicate root Setup wrappers and the Windows console launch wrapper.
  Keep one **Install_Tensile_Workbench_App** file and one desktop-app launch file
  per system. Normal updates use **Check for updates** in the app control window.
  Console setup/server launch remain internal `tools` commands for troubleshooting.
- Make the Mac installer perform prerequisite checks, Python package setup and
  app installation in one flow, matching Windows. Check for a running Dock app
  before changing packages. Make the public Mac Launch file open the installed
  app for this checkout; preserve the existing owned-server path used by older
  Dock launchers through `TENSILE_DESKTOP_APP=1` to avoid recursive app launches.
- For old ZIP installations, retire only exact stock copies of the obsolete
  wrappers after successful installation. Keep backups outside the checkout;
  preserve customised scripts and symlinks. Release-based updates already remove
  obsolete managed files through their normal backup/recovery transaction.
- Update all user-facing installation/repair guidance and publish version 1.0.1
  through the built-in updater. Local installer/environment/update checks: 106 tests,
  five Windows-only skips. Full release suite: 548 tests, seven platform skips;
  native Windows/Mac release checks gate publication.

### Desktop release updates — implemented

- Add background stable-release checks, release notes, and **Install update and
  restart** to the Windows control window and native Mac launcher. Checks run
  separately from calculations. Preparation/download finishes before shutdown;
  a private acknowledgement plus process exit prevents replacement while the
  launcher is still running. Refuse other active sessions using the checkout.
- Windows ZIP installations need neither Git nor a GitHub login. Use versioned
  GitHub assets with SHA-256 verification, a per-file release manifest, safe path
  validation and protected personal/research paths. Support source ZIPs by first
  verifying their original release. Git checkouts require clean tracked files
  and a fast-forward to the verified official release commit; preserve local
  edits and refuse untracked collisions or branch changes.
- Preserve the stable application folder, data/output and personal definitions.
  Keep code/settings snapshots and a durable transaction journal outside the
  checkout. Restore previous code/environment/launcher on installation failure;
  offer interrupted-update recovery and retain an independent recovery helper.
  Validate backups and refuse to overwrite later code edits during recovery.
- Build changed dependencies in a separate external environment, selected using
  an ignored `.tensile-environment.json`. Keep the old environment. Check staged
  dependencies/defaults without calculating research data; compile Mac launcher
  changes before shutdown, preserving the installed app path and Dock identity.
- Add a committed `VERSION`, release notes, reproducible tracked-file packaging,
  release-publishing workflow and native Windows/Mac update checks. Update user
  installation/recovery instructions and maintainer release guidance. Existing
  users need one manual code/app-installer update to gain the update button.
- Verification: full local suite passed (540 tests, seven Windows-only skips),
  including synthetic installation, rollback, collision/hash/path protection,
  settings/data preservation, separate dependency preparation, Git recovery and
  an actual update-window button workflow. Native Mac launcher compiled and
  codesign verification passed. The final 60 focused checks passed locally.
  Native Windows and Mac CI each completed 74 checks (nine Mac-only skips on
  Windows; five Windows-only skips on Mac), including the actual update-window
  button workflow and native process inspection. Run: [Desktop update checks](https://github.com/pKai3/tensile-workbench/actions/runs/41589198155).
  The built release contains only 168 tracked files; unpacking/hash verification
  passed, with no personal project file or research data directory included.

### Reusable analysis colours and ten-colour palettes — implemented

- Allocate automatic colours only to the analysis's selected, available groups,
  rather than every group discovered in the data folder. Save active palette
  positions with the analysis; removed groups release theirs. Keep retained
  colours where possible and repair avoidable repeats after an oversized
  selection shrinks. Table/legend order does not change colour assignment.
- Keep manual colour overrides, including those for temporarily deselected
  groups. Reopening/switching analyses preserves each analysis's automatic
  assignments. Move approval remaps them; Forget group clears them. Hidden
  examples and unavailable/unselected groups do not consume palette positions.
- Extend every palette to ten colours, preserving its existing leading colours
  and identity. Also supplement a shorter custom Classic cycle. Use the same map
  for plots, previews, comparison charts and exports; retain the separate
  YS/UTS/EL property colours. Update swatch guidance and usage documentation.
- Verification: 502 tests passed, with seven native Windows checks skipped on
  Mac. All 11 focused palette tests also passed after the final swatch-sync
  adjustment. Covered repeated add/remove cycles, overflow recovery, saved
  assignments/overrides, analysis switching, group moves, ordering, static and
  interactive plot colours. Visually reviewed all sixteen expanded palettes.

## Change notes — 2026-11-02

### Windows missing-runtime installer routing — implemented

- Correct interpreter probes that treated any exit code below 1 as success.
  Python's Windows install manager reports a missing runtime with `0xA0000006`,
  seen by `cmd` as `-1610612730`; the old check selected that failed launcher
  and bypassed the installer offer. Accept only exit code zero at every probe.
- Apply the same nonzero-failure handling after the installer and first-launch
  environment setup. A negative failure must stop, not retry or continue.
- Add native Windows batch regression checks using synthetic executables and
  temporary folders. Cover missing runtimes with positive and negative codes,
  existing Python, installer failure, rediscovery and setup-before-launch.
  Run them automatically in GitHub's Windows installer workflow. They do not
  install software or use research files; the interactive installer remains a
  separate manual check.

### Guided installation when Python is missing — implemented

- Mac and Windows entry points now offer the official Python 3.14 installer
  when interpreter discovery fails. Download only after acceptance, validate
  its published SHA-256, open the normal installer UI and resume discovery.
  Preserve normal licence, scope and administrator prompts. Windows also checks
  Authenticode; Mac completes Python's supplied certificate-installation step.
- Pin Python 3.14.10 installer URLs and checksums together in
  `tools/python_installers.conf`. Downloads are temporary and removed on success,
  cancellation or failure. An unverified file is never launched. No execution
  policy or certificate-verification protections are disabled.
- Recheck normal Windows installation locations without depending on a refreshed
  PATH. Disable Python install-manager auto-install during probes so detection
  cannot start a download before the offer. Do not offer the x86-64 installer on
  unsupported Windows architectures.
- After a newly installed interpreter, a first launch completes the isolated
  Workbench environment before opening the application. Setup failures stop the
  launch; cancellation is not retried automatically. Existing interpreters skip
  the guided install. Update installation and upgrade instructions.
- Verification: 498 tests pass on Python 3.14.7; two native Windows process tests
  are skipped on Mac. Shell tests cover consent, cancellation, real checksum
  verification, failed downloads/installers, cleanup, rediscovery and setup-before-
  launch. Both actual official installer downloads match the pinned checksums;
  neither installer was executed in these checks. The Windows interactive
  installation flow still needs a native Windows smoke check. Confirmed the Mac
  launcher selects the new environment, HTTPS works after completing the existing
  Python installation's certificate step, and Python 3.13.4 remains available.

### Python 3.14 runtime migration — implemented

- Move setup, runtime checks and Mac/Windows interpreter discovery to standard
  64-bit Python 3.14. Continue to reject free-threaded builds. Mac discovery
  includes Python.org and both Homebrew installation prefixes.
- Use `py314/venv` below the existing per-user application-support directory.
  Repeated setup reuses that environment; its configuration and caches are
  separate from the previous Python 3.13 environment. Preserve old default and
  legacy Windows environments, project settings, overrides and research data.
- Keep custom environment paths explicit: an old interpreter is rejected before
  pip can modify it. Document how to select a fresh custom path and refresh
  desktop shortcuts. The historical Windows requirements file is no longer
  used for environment selection.
- Created the new local environment with the already-installed Python 3.14.7.
  Package consistency, full import checks and saved-definition validation pass.
  The regression suite passes 489 tests, with two native Windows checks skipped
  on Mac. A real server run using synthetic specimens verifies authentication,
  occupied-port fallback, application loading and graceful shutdown on 3.14.

### Windows desktop control window — implemented

- Added a persistent dark launcher following the TEM Workbench interface, with
  **Start/Stop**, **Open Workbench** and **View log**. The log updates live,
  follows new output unless scrolled back, and supports copying. Normal launches
  through the installed shortcuts do not open a console.
- Added **Install_Tensile_Workbench_App.bat** for setup and per-user Desktop /
  Start-menu shortcuts, plus **Launch_Tensile_Workbench_App.bat**. Reuse the
  existing external Python environment, including custom paths. Retain the
  original console launchers. Package the source and multi-resolution icon in
  Git; personal settings, data and generated shortcuts remain local.
- Keep preflight and server startup off the UI thread. Read the authenticated
  ready address from a private pipe after the server binds an available port.
  Configure authentication through Voilà's token option and redact tokens from
  the rotating log. Scope the control-window mutex and logs to each checkout.
- Own the server and its calculation processes through a Windows Job Object.
  Request normal kernel cleanup on Stop/Close, with bounded forced cleanup of
  this job only. The server waits for job assignment before creating children;
  the browser remains outside the job. Closing the control window stops its
  server; minimising it keeps the app running.
- Verification: regression suite completed with 486 passing tests and two
  native Windows checks skipped on Mac. Focused checks cover shortcut paths,
  environment reuse, start/stop/restart, delayed shutdown, token handling and
  installation failure. A real server check using temporary synthetic data
  verified authentication, occupied-port fallback, page loading and graceful
  shutdown. Native Windows UI, shortcut and process-job behavior still require
  a Windows machine; documented the smoke checks in `windows/README.md`.

## Change notes — 2026-10-29

### Dark interface — implemented

- Added **Theme → Light / Dark** beside Page width. Light remains the
  default. Dark uses navy page/panels, pale text and teal accents.
- Theme choice is browser-local, shared by open tabs on the same app address.
  It does not modify the project file or trigger recalculation. If browser
  storage is unavailable, the control works for the session and says so.
- The shared theme bootstrap runs before Voilà's loading screen and is reused
  by notebook controls. Tables, variable editing, overrides, specimen reviews,
  warnings and the busy overlay use matching semantic colours.
- Publication figures, plot palettes and exports retain their original colours.
  Chart swatches and the inspector's external legend retain readable white
  surfaces. Notebook appearance is scoped to workbench content.
- Setup preflight now checks both bundled theme assets. Verified saved-theme
  loading, table/editor contrast, the inspector legend and static plot previews
  in an isolated browser session with synthetic specimens. All 469 regression
  tests passed, including preference persistence, unavailable storage, cross-tab
  changes and the real streamed startup template.

## Change notes — 2026-10-26

### Elastic-fit range-sensitivity review

- Add a warning-only diagnostic when credible overlapping fit intervals give
  moduli differing by more than 10% of the selected E. Retain the v5 selector,
  all calculated values, inclusion and raw readings.
- Compare sustained alternatives from the stricter supported tier, requiring
  at least 30% UTS width, 75% of the selected width, 25% overlap and twelve
  common readings. Require the comparison interval to end below calculated YS
  so a separate plastic region does not trigger an elastic-fit ambiguity alert.
- Show the warning in specimen Checks, review counts/filter, the inspector and
  group yield-fit cards. Retain full-precision alternative E, bounds, R² and
  difference in Excel Audit. Manual fits suppress the active automatic warning
  while retaining its audit details. Add a separate review/cache version.
- Verification: all 459 tests pass, including the 14 elastic-selection tests
  and five new warning, manual-override, property-eligibility, UI and Excel
  integration tests.
  A read-only 169-curve comparison flags six, including both reported examples;
  all E/YS values remain unchanged. No personal settings or research exports
  were rewritten.

### Overlapping elastic-fit interval correction

- A short early steep patch could override a sustained loading region because
  the contextual comparison required full containment. Compare partially
  overlapping windows as well, using the same common readings for both lines.
- Require the wider supported interval to span at least 1.5 times the local
  range, overlap at least half of it, and share at least twelve readings. Keep
  the existing residual limits and stricter support-tier requirement.
- Preserve the seating cutoff, distinct short elastic regions, manual fits and
  raw readings. Advance the method/cache version to v5 and update the inspector
  explanation and guide.
- Add regressions for early tracking transients and distinct short elastic
  regions followed by broad plastic flow. All 454 tests pass, including all 14
  focused elastic tests.
  A read-only comparison of 168 previously checked curves changes nine moduli
  by more than 0.01%; 159 remain unchanged and no E/YS result becomes unavailable.
  Three earlier reported fit cases checked here remain unchanged. This checks
  availability and regression scope, not physical accuracy of every fit.

### Seating cutoff and review-view refinements

- Automatic elastic fits exclude readings below 10% UTS. Preserve measured
  curves and manual ranges. A supported, much stiffer region entirely below the
  cutoff triggers manual review instead of returning a later plastic modulus.
- For broad high-R² intervals only, scale half-slope tolerance with residual
  scatter so correlated tracking variation does not force a short local fit.
  Keep existing known-modulus accuracy limits for eligible automatic fits;
  low-yield fixtures now verify cutoff rejection and accurate manual recovery.
- Add matched Instron YS hollow diamonds to the group yield overview using the
  inspector's shared CSV-crossing calculation; include them in the detail range.
- Put import counts in a collapsed table, while keeping actual import failures
  visible. Move Calculation inspector to the final tab and update navigation.
- Reclassify acquisition strain reversals and longer-target-gauge EL reduction
  as notes in inspector details and Audit; neither increases review counts.
- Verification: 452 tests pass. Focused numerical checks on the reported raw
  specimens select broader regions above the cutoff. Additional read-only checks
  cover 168 unambiguously located curves; finite results indicate availability,
  not calibrated accuracy. Synthetic UI fixtures check display/navigation only.
  No research plots, tables, source files or personal settings were rewritten.

### Group yield-fit overview

- Add a lazy **Group yield fits** tab with naturally ordered specimen cards,
  shared or individual axes, responsive one/two/three-column layouts and a
  direct **Inspect / adjust** action for each specimen.
- Reuse the calculation inspector's exact fit points, lines and yield marker;
  show R² to five decimal places on every plot, including unavailable/review
  states. Identify saved manual fits, exclusion modes and duplicate withholding.
- Crop display arrays to the yield region without changing acquisition order,
  preserving reversals and gaps. Changing columns or scales does not recalculate.
- Verification: 448 tests pass, including five new rendering, lifecycle and
  inspector-integration checks. Browser review on synthetic data verified
  initial shared axes, aligned cards, column/axis controls and inspector navigation.

### Automatic elastic-fit local-patch correction

- Real-curve review exposed a second problem in v2: a short, locally straight
  tracking fluctuation could displace a better-supported loading trend just
  because its slope was steeper. Producing a finite fit did not establish accuracy.
- Search wider loading intervals as well as the existing higher/lower/shorter
  ranges. Set a local candidate aside when a wider supported line also explains
  its readings. Keep the distinct-elastic-region check so long plastic or seating
  regions cannot win simply through their length.
- Prefer broad supported regions; allow a single limited boundary refinement
  where removing edge contamination substantially reduces residual scatter.
  Keep source readings, manual overrides and the separate R² warning threshold.
- Add known-modulus regressions with correlated tracking drift, including several
  periods/phases, and a short noisy elastic region between seating and plastic
  flow. Keep the existing modulus/yield accuracy limits unchanged. The wider fit
  can legitimately improve R², so test noise-tolerant acceptance on the short
  noisy fixture instead of requiring every noisy full curve to have low R².
- Update the method/cache version and inspector explanation; document the
  contextual residual checks and selection limits in the guide.
- Verification: all 443 tests pass. A read-only check of the same 185 raw curves
  confirms that the two reported local-patch cases now use broader supported
  regions. All curves return finite E/YS, which is an availability observation,
  not validation of every selected slope. No personal state or research exports
  were changed.

### Automatic elastic-fit rejection regression

- Reproduced the audit change rejecting real curves: it searched only lower
  loads, required near-noiseless R² and imposed a rigid 2.5% half-slope limit.
- Search higher and lower loading ranges and half-width windows between seating
  and yielding. Prefer stricter supported fits, but permit R² ≥ 0.98 with 5%
  half-slope agreement when no stricter window exists. Keep unsupported fits
  unavailable and retain manual overrides and the user-set review threshold.
- Prefer a substantially steeper supported region over linear seating or plastic
  hardening. Do not choose an unchecked maximum slope or smooth measurements.
- Report actual selected bounds in the inspector and retain selection support
  and half-slope difference in the exported Audit.
- Add known-modulus tests with seating, quantisation and measurement noise,
  short elastic regions, and linear plastic hardening. Preserve the existing
  Ramberg–Osgood accuracy checks and inadequate-data rejection tests.
- Verification: all 441 tests pass. A read-only comparison of 185 local raw
  curves resolves automatic modulus and YS for 184, versus 96 accepted by v1.
  No previously accepted curve becomes rejected. One remains unavailable for
  manual review. These counts demonstrate availability, not physical calibration;
  research files, overrides and saved analyses were not changed.

### External audit — fracture selection milestone

- Closed the near-zero denominator failure in the single-reading sudden-drop
  rule. Require a 5%-of-peak decrement and twelve noise units even when a later
  reading falls below 2%; retain the separate multi-reading collapse path.
- Synthetic regression sweep covers 1,980 progressive-failure combinations of
  noise, quantisation, sampling density and tail curvature, plus 60 abrupt
  controls. All select their expected original measurements. This is an
  independent fixture, not the auditor's unavailable reproduction archive.
- Update the inspector explanation and method version (v11). Describe Calc EL
  as total engineering strain at the endpoint. Remove unverified current-edition
  clause citations; numerical rules do not certify standards compliance.
- Continue with units, identity/duplicate review, import/export eligibility,
  automatic elastic-region selection and saved-state hardening below.

### External audit — import and calculation integrity

- Prevent parent stray files/empty export folders from pooling nested groups.
  Explicit `.tensile-group` boundaries support intentional combined runs.
  Summary searches exclude other discovered groups, including nested PDFs.
- Quarantine connected duplicate candidates (contents, export row or assigned
  summary row) until only one remains included. Preserve all source files and
  use existing global/analysis data-use controls for resolution.
- Resolve engineering stress/strain/time units explicitly; reject unknown,
  missing, conflicting and true-only declarations. Preserve conversion metadata,
  decimal-comma precision and original acquisition order.
- Withhold unverified Instron values from reference statistics, gauge conversion
  and Location; retain candidates/evidence for inspection. Expose failed imports
  and separate inventory/load/error counts, including diagnostic-only export.
- Align eligible specimen export columns with Summary populations. Preserve raw
  values in a separate labelled sheet. Audit Location inference and warn softly
  about ambiguous tokens or build-wide numbering beyond the group count.
- Use one reversal-preserving preparation policy; acquisition-order fracture
  detection remains unchanged. Flag significant tracking reversals. Reject
  ambiguous representative overrides rather than taking the first match.
- Search supported lower-stress elastic windows when the starting window is
  curved; require stable half-window slopes and sufficient points. Unsupported
  automatic E/YS remain unavailable with review guidance and manual controls.
  Keep measured maximum stress; expose long exact-maximum plateaux affecting UE.
- Regression coverage includes full-session matching, reconstruction, population
  gating and Excel mean/SD/n consistency for every data-use mode. Synthetic data
  only; no research exports or personal state are regenerated.

### External audit — settings and recovery

- Merge only edited custom-variable cells against their saved baseline; preserve
  unrelated saved changes and refuse same-cell/deleted-column conflicts. Keep
  unsaved drafts through analysis switches and reloads within the same session.
  Conflicts identify saved/draft values; Discard draft edits reloads saved values
  without writing them.
- Reject a manually entered specimen count below the found-test minimum with a
  clear error. Startup/reload still raises absent or obsolete totals as requested.
- Retain hourly checkpoints within 48 hours of saved history in addition to 20
  recent versions, 30 daily checkpoints and protected originals. Test a burst of
  edits and external file replacement with a preserved timestamp.
- Document that local locks/digest checks cannot coordinate offline editing on
  different computers. Keep the existing atomic writes and conflict checks;
  do not claim moving a lock outside the synced folder solves distributed edits.

### External audit — final verification

- All 433 synthetic tests pass, including 1,980 smooth-fracture combinations and
  60 abrupt controls within the detector regressions.
- Browser verification confirms visible import failures, inspector duplicate
  warnings, and restoration of the retained specimen after excluding its copy.
  The browser session used temporary synthetic data and settings only.
- Detailed resolutions and evidence limits are recorded in
  `docs/audits/2026-10-26/05-remediation-status.md`. The auditor's referenced
  reproduction ZIP was not supplied; independent fixtures were used.

### Optional summaries and PDF fallback — implemented

- Keep raw stress–strain CSVs usable when no summary exists. Show a clear
  availability notice, retain filename-based display names and leave Instron
  fields blank. Do not create failed name/UTS comparisons for missing summaries;
  genuine fit, fracture, reconstruction and identity issues remain flagged.
- Prefer embedded/external CSV summaries. Where no relevant CSV summary exists,
  read numbered text tables from an Instron PDF report in the same sample group.
  Join split panels/pages by printed specimen row ID and preserve units, operator
  labels, exclusions, printed precision, source file/hash and page provenance.
  Retain dataset/export-row or exact-label identity matching and independent UTS
  verification. Never match by numerical similarity or extract curves from images.
- A present but malformed, unmatched or conflicting CSV stays a review issue;
  do not replace it silently with PDF data. Unreadable/scanned/unsupported PDF
  reports explain the limitation while leaving raw calculations accessible.
  Missing gauge metadata still cannot support requested reconstruction.
- Use cached PDF metadata in both the lightweight specimen catalogue and full
  analysis; invalidate on Reload data. Preserve overrides and source identities.
  Recognise Instron report filenames as sample-group containers for nested raw
  exports. Continue respecting hard-ignore markers for both CSV and PDF files.
- Identify PDF fallback in the tables area and inspector; record format, PDF
  pages and source paths in Excel Audit. Keep publication legends unchanged.
  Share exact raw measurement headings between curve/summary readers so summaries
  stop before numeric CSV data, including exports without a Time channel.
- Add the PDF reader to Mac/Windows setup dependencies and update installation
  and usage guidance. All 406 tests pass, including synthetic CSV/PDF fixtures,
  raw-only plotting, reload/override preservation and Excel provenance. Browser
  review confirmed the notices and blank/populated Instron columns. The temporary
  preview was stopped. Research files and personal settings are untouched.

### Saved analyses and individual plots — implemented

- Use **analysis** for a saved setup of sample groups, settings, overrides,
  plots and tables. Individual figures and their variant controls use **plot**.
- Update the selector, name field, actions, override scopes, inspector help,
  loading/error messages, backup summaries, export labels, notebook and guides.
  Size the longer labels and action buttons to keep them readable.
- New setups and automatic replacement drafts are named **New analysis**.
  Recognise legacy unnamed drafts as **Untitled analysis (draft)** without
  renaming existing user definitions. Keep internal storage keys, scope values,
  identifiers and recovery snapshots compatible with saved project files.
- Verification: exercised the 388-test synthetic suite, updated old wording
  assertions and reran the final affected check successfully. Browser review
  confirmed readable analysis controls and the new plot-variant labels. No
  research files or personal settings were changed; the preview was stopped.

## Change notes — 2026-10-23

### Table-only custom-variable editing — implemented

- Remove the One variable editor and the One variable / Table view selector
  from both Sample groups and Individual specimens. Use the editable table
  directly, with names in row 1, units in row 2 and values below.
- Retain add-column, confirmed delete-column, save and CSV/TSV copy/paste
  workflows. Preserve existing values, manual overrides, automatic Location
  defaults and required-variable protections; this is a UI simplification,
  not a change to the stored variable data.
- Keep selected/all-group browsing, shared ordering and the lightweight specimen
  catalogue. Update documentation and editor tests to use the table workflow;
  do not retain hidden single-variable controls or duplicate save/delete paths.

### Tested versus total specimen count — implemented

- Present Specimen count as `X tested of [Y]`: a grey, read-only prefix and an
  editable whole-number total in the table-only variable editor.
- Derive X from imported specimens in each group and refresh it at startup and
  Reload data. Include excluded specimens; exclusion does not mean untested.
  Clarify that the count covers tests found in the imported data, not unseen files.
- Y remains the saved total of tested plus reserved/untested specimens. Keep the
  existing minimum of X and preserve larger totals across startup and reload.
- Keep clipboard copy/paste and saved/exported variable values numeric: only Y
  is editable variable data; the prefix is display context, not another variable.
- Show an unavailable tested count as `— tested of`, not an invented zero. Keep
  required headers read-only and name each total input for accessibility.
- Verification: all 388 synthetic tests pass, covering both editor scopes,
  1,000-specimen browsing, drafts, minimum counts, reload, persistence and
  exports. Browser checks verified grey count labels, numeric TSV copy, CSV
  paste with additional columns, confirmed/cancelled deletion, required headers
  and Location override/reset. No research data or personal settings changed.

### Hash-number location defaults — implemented

- Recognise operator labels such as `705_AB_#1`, `Wall#04` and `#4` alongside
  underscore-, hyphen- and space-separated specimen numbers. Do not infer a
  location from a CSV row suffix, an unseparated group code or conflicting labels.
- Keep one parser for the lightweight catalogue, variable editor, specimen
  plots and exported effective locations. Preserve manual overrides; clearing
  an override restores the detected number without saving defaults as edits.
- Verification: all 21 focused synthetic location, catalogue and specimen-plot
  tests pass, including editor/table defaults, reload, override/reset, plot
  positions and Excel values. No research data or personal settings changed.

### Regression clean-up and safe Undo — implemented

- Update older tests to the current consolidated workbooks, two-decimal result
  display, five-decimal fit diagnostics, operator/CSV specimen labels, global
  exclusions and combined fit/EL review rules. Keep independent checks for the
  calculation behaviour; do not replace regression checks with blanket skips.
- Fix Undo delete after the last analysis is deleted: apply schema migrations to
  both the automatic draft and its recovery snapshot. Remove only an untouched
  replacement draft; preserve a genuinely edited new analysis.
- Fix a gap-related fracture-search regression: an earlier acquisition gap
  must not shorten the supported collapse duration. Keep every comparison
  inside an uninterrupted segment, with the whole-test sampling scale.
- Verification uses synthetic data only. All 363 tests pass, including the
  original gap fixture without changing its strain curve and both UI Undo cases.

### Settings backup history and recovery — implemented

- Keep 20 recent changed versions plus 30 daily checkpoints outside the
  installation. Preserve manual, pre-migration and pre-restore snapshots.
- Cover project definitions and local folder preferences, with checksums,
  atomic writes, conflict checks and visible backup failures.
- Add Backups & restore with explicit confirmation, safe recovery at startup,
  and tests for corruption, interrupted writes and concurrent sessions.
- Keep the previous-save fallback. Preserve damaged originals before repair;
  never seed starter definitions when recovery history exists. Launch checks
  report personal-file problems without preventing access to recovery; invalid
  shared defaults and missing dependencies still block startup.
- Restore project and folder preferences independently. Reopen from disk, do
  not flush old widgets over restored settings, and require existing sessions to
  reload even when a restore returns to byte-identical older contents. Do not
  create missing restored data/output folders without explicit confirmation.
- Verification: all 386 tests pass, including 23 new backup/recovery tests.
  Tests redirect backups to temporary folders and use synthetic settings only.
  Browser checks verified recovery from damaged settings, cancellation, explicit
  restore confirmation, reopening analyses, manual backup of both files and
  switching between project/folder histories. The temporary preview was stopped.

### Specimen bars, quadratic trends and plot group selection — implemented

- Use grouped YS/UTS/EL bars in the specimen-location section, one plot per
  chosen sample group. Keep YS/UTS on the strength axis and EL on its own axis;
  an EL-only selection uses a single axis. Omitted properties create no zero
  bars. Duplicate locations stay separate, with adjacent bars and specimen
  names in interactive hovers.
- Default to quadratic (order 2) trends, with Linear and None still available.
  Fit actual measured locations, never the visual bar offsets. Require three
  distinct locations for quadratic fits. Retain dotted extrapolation through
  reserved, untested positions without inventing measurements or fit weight.
- Add an All sample groups checkbox and individual workspace-group checkboxes
  in each specimen plot variant's Settings. Save independently per variant;
  do not alter workspace selection, tables or specimen exclusions. Keep shared
  group order, dormant selections, approved moves and forget-group handling.
  An empty selection clears these plots with an actionable message.
- Verification: 117 synthetic tests ran; 114 passed. Three older strength–EL
  expectations (hover labels and the automatic endpoint) fail identically in
  the preceding commit. New bar/filter tests and variable/export tests pass.
  Browser checks confirmed select-all, clear-all and individual-group selection,
  quadratic defaults, dual-axis bars and reserved positions. Static output was
  visually checked. Research data and personal settings were not changed.

### Separate specimen plots and required integer variables — implemented

- Split **YS/UTS/EL by specimen** from **YS/UTS/EL by sample group & custom
  variable**. Specimen variants have independent settings and generate one
  figure per selected group, in shared group order, with a simple property
  legend and no duplicate with/without-individuals versions.
- Make **Location** the single permanent specimen variable. Default to the
  unambiguous operator specimen number, allow integer overrides, and restore
  the default when cleared. Do not substitute CSV row numbers or save defaults
  as overrides. Keep integer display in editors, axes, hovers and Excel.
- Make **Specimen count** a permanent whole-number sample-group variable in
  Custom variables. At startup and Reload data, use the lightweight catalogue
  to raise it to at least the imported count, including excluded specimens.
  Preserve larger tested + untested totals. Location plots extend to 1–count
  without fabricated observations, zero-valued points or trendline fit weight.
- Protect both variables from deletion/renaming and reject fractional edits
  and pastes. Keep unrestricted numeric custom variables for physical units.
  Migrate trial specimen plots and saved integer Location values; convert
  old 1:N reservations into shared counts. Preserve fractional/unit-based
  legacy locations separately rather than rounding away their values.
- Include counts and locations in stale-preview/export checks, approved moves
  and forgetting groups. Automatic inventory counts do not cause move
  protection to fingerprint every data group. Split-plot exports retain all
  rendered groups and use unique figure filenames.
- Verification: all 93 focused synthetic tests pass. Expanded coverage ran
  193 tests: 184 passed and nine older failures/errors reproduce unchanged at
  the preceding commit (selection/export expectations, inspector layout,
  analysis undo and old workbook filenames). These were not new regressions.
  Browser checks verified all-specimen browsing, editing/clearing Location,
  minimum-count correction, integer ticks and separate group plots. No
  research data, outputs or personal settings were changed.

### Fast individual-specimen variable catalogue — implemented

- Build the location/name editor from bounded CSV header and summary reads,
  using the same identity-matching rules as analysis. Do not load numeric curves,
  hash entire files, fit properties or run fracture detection to list specimens.
- Cache the catalogue until data reload. Render the editor once per scope
  change, paginate the single-variable editor at 100 rows, and coalesce table
  redraws. Preserve unsaved values across pages and selected/all-group switches.
- Verification: 38 focused synthetic catalogue, variable, clipboard and plotting
  tests pass, including 1,000 editable specimen identities and a guard that
  fails if Show all invokes curve loading or property calculations.

### Individual specimen properties versus location — trial implemented

- Add Group means / Individual specimens modes to independent YS/UTS/EL plot
  variants. Existing saved group plots retain their behaviour. Specimen mode
  starts with markers only and the operator specimen number as the numeric X-axis;
  CSV acquisition indices and ambiguous names are never inferred as locations.
- Add separate Sample groups / Individual specimens tabs under Custom variables.
  Reuse single/table editing, clipboard paste and confirmed deletion. Seed the
  initial editable Location draft from operator numbers, with a fill-blanks
  action. Load the specimen catalogue lazily; include excluded specimens for
  editing, retain stable IDs, shared group order and natural specimen ordering.
- Preserve untested locations with a per-plot Planned locations field (inclusive
  integer range or numeric list), without inventing measurements or statistical
  weight. Optional linear/quadratic trends fit only real eligible observations;
  dashed in-range segments become dotted extrapolations beyond each property's
  measured range. Keep repeated locations separate and fits/connections per group.
- Respect partial exclusions, fit/EL overrides and gauge reconstruction through
  the existing property pipeline. Show no SD bars or duplicate with/without views
  for individual plots. Preserve specimen identities in interactive hovers and
  planned numeric ticks in static and interactive plots.
- Persist shared specimen variables separately from group variables. Include
  cache/export invalidation, project validation, approved move/forget handling,
  sample-data namespace migration and a numeric Specimen variables export sheet.
- Verification: 83 focused tests pass covering synthetic numerical/UI,
  clipboard, persistence, partial exclusions, moves and setup. A browser trial
  confirmed operator-number defaults, a two-column TSV paste/save and locations
  1–10 with real points only at 1, 4 and 7 and dotted extrapolation to 10. No
  research data, outputs or personal settings were changed.

### Animated tensile-coupon loaders — implemented

- Replace the circular busy indicator and initial Voilà spinner with one bundled
  cartoon dogbone SVG: stretch, snap, recoil and reset, with a surprised face.
  Use CSS animation only; no image service, new dependency or animation timers.
- Keep the initial loader's existing streaming/removal hooks and progress text.
  Preserve the busy overlay's nested operations, input lock, focus restoration
  and short-operation delay. Use a static intact coupon for reduced motion.
- Include the artwork inline in both contexts so it works before widgets load,
  in notebook mode and under a non-root server URL. Validate the new bundled
  files during launch checks.
- Verification: 38 focused tests pass (artwork/template streaming, activity,
  browser launch and setup). Synthetic browser preview checked both loaders,
  changing stretch/break states and normal page/control restoration. No research
  data or personal settings were used.

### Custom-variable deletion — implemented

- Add Delete variable in the single editor and an accessible × button per
  table column. Require confirmation, list affected plot variants (including
  deleted analyses), and allow cancellation without writes.
- Remove only the selected variable and its group values globally; preserve
  other unsaved edits. Unsaved-column removal does not write the project.
  Keep existing plot references explicitly unavailable rather than silently
  changing axes. Invalidate stale exports and require a new X-axis selection.
- Reject deletion if the saved target changed after confirmation was opened;
  leave drafts intact on failed saves and cancel pending deletion on analysis or
  editor switches. Document the workflow and use synthetic regression checks.
- Verification: 67 focused synthetic tests pass (variables, clipboard, group
  ordering/property plots and setup). Browser checks confirm table-column
  deletion, cancellation, affected-plot warnings and the single-editor control;
  no personal project variables were changed.

### Property plot and custom-variable labels — implemented

- Rename the plot-view label to "YS, UTS and elongation by sample & by custom
  variable" and update the matching documentation. The internal plot ID, saved
  definitions and generated/custom plot titles are unchanged.
- Rename the editor section to "Custom variables · shared by all analyses" and
  keep navigation guidance and messages consistent.

### Automatic title units — implemented

- Put units in parentheses in both the property-plot automatic title and its
  grey placeholder, matching the variable-axis label: Heat Treat Time (h).
  Omit parentheses when units are blank; retain script formatting and custom
  title overrides. Verify with synthetic title/editor/plot regression checks.

### Variable table, clipboard editing and automatic plot titles — implemented

- Add a Table / One variable editor switch. The table shows editable names in
  row 1, units in row 2 and group values below, with fixed group identities,
  sticky headers, scrolling, Add variable (column) and Save all variables.
  Both editors share drafts; row order follows the analysis and Show all includes
  unselected groups. Saving validates the entire batch before updating shared
  variables; hidden-group values and stable variable IDs are preserved.
- Support rectangular CSV/TSV/Excel paste at a chosen cell, quoted fields,
  blank units/values, zero and scientific notation. Grow variable columns as
  needed, but reject row overflow, ragged/invalid blocks or nonfinite data
  without partial edits. Copy variable cells as TSV for spreadsheet use.
  Clipboard edits remain drafts until explicitly saved.
- Use the same automatic property-plot title for plotting and the grey title
  placeholder: YS/UTS/EL vs. variable name and unit. Follow selected variables,
  enabled properties and plot variants without persisting generated text or
  overwriting custom titles. Format numeric sub/superscripts (CO_2, mm^2,
  m^{-3}) as Unicode in these titles and variable-axis labels only; keep saved
  text, numeric data and spreadsheet exports unchanged.
- Verification: all 63 focused synthetic editor/clipboard/plot/order/setup
  tests passed, plus an actual browser preview including a three-column paste,
  invalid-block rejection, save, TSV copy, editor switching and 60-group scrolling. No research outputs or
  personal settings changed.

### Show all sample groups scrolling — implemented

- Prevent variable-entry rows from shrinking into the capped list viewport;
  keep readable inputs and scroll through all groups. Allow wrapping on narrow
  screens and keep the save button compact. Clarify that Show all does not
  change the analysis's selected groups.
- Verification: 19 synthetic variable/order tests passed. A standalone browser
  preview with 60 fake groups confirmed readable rows and scrolling to the
  final group. Draft values and selection remain unchanged when toggling.

### Setup-test fixtures and lightweight preflight — implemented

- Include the required template and favicon in synthetic installation fixtures
  so launch/check/missing-environment tests reach their intended checks.
- Move gauge, failure-override and property-plot settings validation into a
  shared standard-library-only module. Keep existing calculation-module imports
  compatible via re-exports. Route active, disabled and historical saved
  policies through the same validators without loading the numerical/UI stack.
- Property-plot colours use the project's existing six-digit hex rule,
  including nested plot variants, without importing Matplotlib to validate.
  Keep full setup/check imports intact; ordinary launch remains lightweight.
- Strengthen the cold-process import guard and test populated saved projects,
  disabled overrides, histories, variables and plot variants. Invalid values
  must still fail with useful messages and leave saved files untouched.
- Verification: all 24 setup tests and the final 63-test setup/variable/plot/
  order/saved-override run passed. A broader 115-test synthetic run had
  111 passes and four unrelated failures reproduced on pre-fix commit 0c5bffe:
  two old fit tests expect the retired workbook filename/fit-only review count;
  two fracture tests expect different detection statuses around missing force
  or time gaps. No detector algorithm or test expectation was altered to hide
  those failures. These four remain for a separate regression review.
- No research data processed, user environment replaced, or personal settings
  changed. The five setup failures previously recorded below are resolved.

### Variable editor follows sample group order — implemented

- Apply the shared per-analysis order to variable-entry rows, including the
  Show all sample groups view; append unranked groups alphabetically.
- Refresh on order changes and analysis load without discarding unsaved numeric
  entries. Preserve zero, deselected-group values and the variable name/units.
  Numeric plot X positions still use their actual numeric values.
- Verification: 18 synthetic variable/order tests passed, including reorder,
  Show all toggling, draft preservation, save/reopen and switching analyses.

### Sample-group variables and multiple property plots — implemented

- Add a collapsed Sample-group variables editor below sample selection/order.
  Save named numeric variables with optional units and per-group values across
  all analyses. Blank means missing, zero remains valid; reject nonfinite values
  and duplicate names. Keep values in the ignored personal project, preserve
  unselected groups and remap/forget them with approved folder operations.
- Extend the YS/UTS/EL plot to choose sample names or a numeric variable.
  Use real numeric spacing and ascending X order, with separate groups at
  equal X values. Flag missing values/overlap outside publication figures.
  Keep group/specimen identities and valid n in interactive hover text.
- Add any number of separately configured plot variants within one analysis.
  Each has independent X variable, YS/UTS/EL switches, title, axis limits,
  short categorical labels, connecting lines, colours and SD bars. The editor
  switches between saved variants; Add copies the current one, Remove deletes
  only that plot. Existing analyses load as one compatible plot. Only EL or
  only strength uses a single axis; mixed plots retain dual axes.
- Preserve property eligibility, independent means, sample SDs, reconstruction
  policy and shared limits with/without individuals. Variables affect display,
  not specimen calculations. Invalidate cached numeric plots when values
  change and reject exports from stale variable settings.
- Render/export every variant with unique readable filenames and complete
  settings provenance. Include a numeric Group variables workbook sheet;
  do not generate unselected average curves or duplicate property tables.
- Verification: 57 focused synthetic checks passed across numeric plotting,
  all property-switch combinations, two independent numeric X variables,
  static/Plotly conversion, control save/reopen, legacy categorical behaviour,
  folder moves, export values/filenames and related colour/order/writer tests.
  Visually inspected a synthetic dual-axis numeric plot. No research outputs
  regenerated; personal analysis definitions and data were not edited.
- Broader setup checks: five existing failures reproduced unchanged from
  commit 33b1c1d (four fixtures omit required web assets; one test forbids a
  NumPy import already made by project validation). They are not caused or
  repaired by this feature.

### Shared group order — implemented

- Add a saved per-analysis Group order list with Move up/down in a collapsible
  Sample group order panel directly below the sample selector, above the tables.
  Group legends follow it in static and Plotly plots and both specimen
  display variants; WH comparisons keep the two methods adjacent per group.
- Summary/specimen tables use it for their default Group sort; explicit other
  sorts and filters remain available. Apply the same order to Calc–Instron
  plots/SD tables and numeric Excel table rows. The categorical YS/UTS/EL
  plot now uses this same order for its x-axis; its property legend stays fixed.
- Preserve colours, calculations, curve geometry, specimen eligibility and
  within-group row order. Reorder cached table frames without recalculating.
  Remember deselected/hidden groups, append new selections, remap on approved
  folder moves and remove the saved reference when a group is forgotten.
- Verification: five focused ordering tests and 49 related regressions passed
  with synthetic data only (including all nine group-legend plot families,
  both individual variants, Plotly conversion, table/export-frame invariance,
  autosave/reopen, folder moves and the sample-data toggle). Updated one stale
  sample-data test assertion to check the existing global exclusion store.
  No research plots/tables regenerated.
- Placement follow-up: move the order controls out of Labels and colours into
  their own collapsed panel below sample selection. Layout and saved-order
  persistence checks passed; ordering behaviour is unchanged.
- Single-order follow-up: remove the triple-property plot's separate selector
  and move buttons. Remove the old setting entirely, with no migration/fallback
  into the shared order. Ignore it on load and strip it from active/deleted
  analyses and new-analysis defaults on normal saves. Only shared order participates
  in folder-move tracking. No shared order means alphabetical folder order.
  Update the triple-plot cache key and short-label editor to follow shared order.
  Twenty-nine focused synthetic plot/control/persistence/move checks passed,
  including obsolete-setting removal and x-axis cache invalidation.

### Aligned summary statistics — implemented

- Render summary means, ± symbols and SDs in separate aligned tracks, sized
  consistently down each property/source column. Use tabular digits and
  right-aligned numeric values so decimal places line up without padding text.
- Preserve singleton means without SD, missing-value dashes, blank unavailable
  reconstruction cells and per-cell n notes. Keep intrinsic table sizing and
  horizontal scrolling; no changes to calculations or numeric Excel exports.
- Verification: four focused synthetic HTML/data-integrity tests passed and
  the rendered table was visually checked in a temporary browser preview.
  No research data loaded or research outputs regenerated.

## Change notes — 2026-10-21

### Excel export performance and compact scatter counts — implemented

- Stream workbook rows with shared immutable styles and per-column number
  formats. Remove the second cell-formatting pass and omit styled blank
  padding between unequal-length curves. Retain all numerical points, full
  precision, sheet/column order, headings, filters and freeze panes.
- Preserve literal text (including formula-like labels), native booleans and
  dates, missing-value handling and atomic replacement. Clean streaming XML
  and incomplete workbook files on failure. No new dependency or progress UI.
- Scatter legends use one n when strength and EL counts match; split counts
  only when they differ. Applies to YS–EL and UTS–EL, static/Plotly and both
  individual-display variants. Means, SDs and population selection unchanged.
- Verification: 12 focused synthetic writer/plot/export checks passed.
  A 24-curve, 5,000-row, 48-column benchmark (171,000 populated values) fell
  from 4.777 s to 1.459 s on this machine, about 3.3× faster. This is not a
  timing guarantee for research datasets. No research outputs regenerated.

### Landmark population labels — implemented

- Show a single n only when the shape population and all relevant landmark
  coordinate counts match. Otherwise use shape n plus separate YS/UTS/EL n
  in tensile landmark/comparison legends, identically with/without individuals.
- Follow-up: landmark-derived WH legends show only shape n, including the WH
  comparison view. Keep YS/UTS/UE input-population counts in the calculation
  log and curve export; do not add anchor error bars to WH plots. Apply to both
  static/Plotly and with/without-individuals views. Pointwise-only labels unchanged.
- Attach strain/stress counts to landmark marker artists for Plotly hover,
  regardless of whether SD bars are shown. Also expose them on group-review
  aligned mean markers. Preserve existing Curve checks count columns.
- Display-only change: no alterations to eligibility, calculations, curve
  geometry, error bars, saved definitions or property/shape populations.
- Verification: eight new display/hover tests and two existing population/
  unchanged-shape regression tests passed using synthetic data only. No
  research plots/tables regenerated and no workbench server started.
- WH simplification follow-up: all nine updated count/hover tests passed,
  covering equal/split/legacy populations and the WH comparison legend in
  static and Plotly views, with and without individuals. Synthetic data only.

## Change notes — 2026-10-19

### Reproducible Mac Dock launcher — implemented

- Track the native launcher/live-log source, generic bundle metadata and icon.
  Keep machine-specific launcher/environment paths out of shared source; fill
  them in only when building the local app. Ignore built apps and runtime logs.
- Mac Setup attempts app installation after successful Python setup. Add a
  separate Install_Tensile_Workbench_App.command to rebuild/update the app
  without installing dependencies, starting servers or reading research data.
- Build on macOS 13+ for the current Mac architecture using Apple Command Line
  Tools/Xcode. Missing tools do not invalidate successful Python setup; explain
  installation and retain the existing Terminal launcher as a fallback.
- Install under the current user's Applications folder, preserve the app
  directory for Dock references, refuse running/unrecognised app replacements,
  back up old Contents and roll back failed replacement. Remove temporary
  compilation caches. Preserve data, environments and private settings.
- Retain the launcher controls, owned-process shutdown and in-app live log
  (auto-scroll toggle, jump to latest, copying and bounded recent text).
- Document installation, Dock usage, updates, moving the checkout and custom
  environment paths. Windows setup/launch remains unchanged.
- Verification: ten focused installer tests and two existing shell-wrapper
  tests passed. Native Apple Silicon compilation, local installation and
  signature verification succeeded; the temporary compiler cache was removed.
  No server launch, research plots or table generation. Intel compilation and
  interactive runtime testing remain unverified.

## Change notes — 2026-10-09

### Strength–EL mean populations — implemented, not runtime-tested

- Add **Group means** to each YS–EL / UTS–EL plot's Settings, independently
  persisted per analysis: all eligible values per property (default), consistent
  with summary-table means, or paired specimens. Apply the default to fresh
  analyses and missing settings; preserve explicit saved choices. Update the
  starter definitions, renderer/UI fallbacks and export documentation together.
- Remove the README's B-number naming reference; describe arbitrary sample
  names and the new scatter default for external users.
- Keep individual dots paired in both modes. Independent means use each axis's
  own count and sample SD; omit that axis's SD below n=2, and omit the group
  marker if either coordinate has no eligible values. Show separate counts.
- Apply identically to static/Plotly and with/without-individuals views; preserve
  shared axis limits. Update omission warnings, export provenance and guide.
- Leave tables, landmark anchors and exclusions unchanged. Add regression
  coverage for differing populations, SDs, empty/disjoint populations, plot
  caching, settings persistence and exports. Source review only; no tests run
  or research plots/tables generated.

### Stable sizing, loading feedback and comparison identities — implemented, not runtime-tested

- Replace intrinsic table/plot width measurement with an explicit **Page width**
  selector (default 1600 px, capped to the viewport). Remember the selection in
  browser storage for this app address. Loading, clearing and switching samples
  must never change the preferred page width; wide tables scroll locally.
- Give the outer Analysis / Saved specimen overrides tabs content-sized labels;
  retain horizontal navigation scrolling for narrow windows. Follow-up: increase
  selector specificity above ipywidgets' fixed-width tab and clipping rules so
  the full label fits regardless of stylesheet load order; inner tabs unchanged.
- Add a shared loading overlay for long UI operations: folder changes, data
  reloads, property/plot calculation, inspector previews, comparisons, group
  review, move checks and exports. Use nested exception-safe scopes; lock
  pointer/keyboard interaction while active and restore previous focus/state.
  Delay the visible spinner briefly to avoid flicker for quick actions. Do not
  alter measurement calculations or generate outputs merely to show activity.
- Use formal sample-group names in Calc–Instron plot ticks/hover, ignoring
  publication aliases. Preserve full internal IDs for grouping and leave
  publication labels and comparison numbers unchanged.
- Source review only; no tests, app launch or research outputs generated.

### Nested groups and move review — implemented, runtime verification deferred

- Discover/select sample groups in arbitrarily nested organisational folders.
  Preserve full relative paths as identities, but default publication labels to
  the final group name; retain explicit custom labels.
- Require approval for content-verified moves before transferring saved settings.
  For deliberately removed groups, a compact **Forget group** button opens a
  confirmation and clears references, overrides and tracking without a deletion
  log. Never delete source data or exports.
- Keep page width stable across specimen-table tabs; wide tables scroll within
  their panel rather than expanding the page.

### Saved specimen overrides page — implemented, runtime verification deferred

- Show current overrides across all specimens and analyses, including unavailable
  data, independently of the current analysis selection. This is a settings view,
  not an event/history log.
- One row per override: group, specimen, type, global/analysis scope, setting,
  reason, active/disabled status and data availability. Search and filter rows.
- Provide selection tickboxes, select/clear visible selection, and bulk Disable,
  Enable and Remove actions. Disable must retain values while preventing their
  use in calculations; Remove requires confirmation and restores inheritance or
  automatic behaviour. Never modify raw data.
- Persist disabled settings in the ignored personal project file; cover move
  migration and forgetting as well as cache invalidation and refreshed UI.
- Keep analysis-wide colour/gauge settings in their existing editors.
- Add a top-level **Saved specimen overrides** page beside **Analysis**. Opening
  it reads settings and cached identities only, without processing specimen data.
  Refresh on entry; clearly distinguish unavailable data and CSV-name fallbacks.
- Disabled entries are moved out of active maps into a per-scope
  `disabled_specimen_overrides` mapping. Existing calculations, tables and exports
  therefore see only active policies; re-enabling preserves the original values
  and source fingerprint. A new explicit edit replaces any parked old setting.
- Confirm bulk removal, reject stale selections/conflicting re-enables, use the
  existing atomic save, and clear stale previews after changes. Do not trigger
  plotting or export from the settings page, even with live preview enabled.
- Do not regenerate research outputs or run tests under the current instruction.

## Change notes — 2026-09-24

### Property-specific specimen exclusions — requested for later

- Allow a specimen's individual properties to be excluded without discarding its
  valid remaining measurements. Keep whole-specimen exclusion available.
- Record the property, reason and scope against the stable specimen identity;
  default to specimen-wide persistence across analyses, with explicit analysis
  exceptions consistent with the existing inclusion policy.
- Preserve imported/calculated values for inspection and audit; mark them as
  excluded rather than deleting or overwriting them. Atypical values alone are
  not automatically invalidated.
- Apply exclusions consistently to statistics, plots, comparisons and Excel
  exports, with separate valid n per property and paired n for paired analyses.
- Define dependency rules before implementing: excluding an unreliable EL must
  also affect reconstructed EL, endpoint-dependent toughness and affected
  average/representative curves, without needlessly discarding valid pre-peak
  YS, UTS, uniform elongation or WH. Avoid silently retaining an invalid input
  in downstream results. Clarify any distinction between an invalid measurement
  segment and excluding only a reported result.
- UI, dependency behaviour and export schema require a separate implementation
  request. No property-specific exclusion logic is added in this change.

### Summary-page Instron/Calc comparison — implemented after design approval

- The user selected percentage differences around zero instead of paired
  100%-normalised bars. Calculate 100 × (Calc − Instron) / Instron for each
  included specimen/property pair; show group mean ±1 sample SD of those
  percentages. This is not the percentage difference between group means.
- The collapsible plot below Summary renders only when opened. Properties
  use compact panels three across (two/one on narrow screens) with independent percentage-axis ranges, so larger
  discrepancies cannot hide small ones. Hover reports paired n,
  original-unit means and the count of pairs carrying specimen checks.
- UTS is omitted from these plots and their spread tables. Its existing
  original-CSV-versus-summary check still flags disagreements beyond exported
  precision tolerance; no matching logic or tolerances were relaxed.
- Each panel has a spread table below it: paired n, Instron sample SD, Calc
  sample SD and 100 × (SD Calc / SD Instron − 1). The two SDs use exactly the
  same paired specimens as that panel. n<2 has no SD, and zero Instron SD
  leaves percentage change unavailable. Less scatter is not proof of accuracy.
  This is distinct from the plot's SD of paired percentage differences.
- Use existing reference assignments and include decisions; require both
  finite values and a nonzero Instron denominator. Do not filter out numerical
  disagreement or existing review warnings to improve apparent agreement.
- Omit properties without comparison data; n=1 gets no SD bar. Explain that
  the bars show specimen spread, not uncertainty of the paired difference.
- Compare measured Calc with Instron on the original gauge basis, not
  reconstructed EL/toughness against uncorrected Instron values. EL endpoint
  definitions may differ; label that distinction rather than treating all
  differences as calculation errors.
- The same aggregate values are included in a Calc-Instron agreement sheet
  in the existing results workbook when usable comparison pairs exist,
  including the SD comparison and audit-only UTS aggregates.

### Inspector layout — implemented

- Specimen check messages now sit above the analysis and update with
  specimen selection and unsaved fit/EL previews; an empty check list is hidden.
- Show on plot stays directly below the plot as an always-visible checkbox
  legend whenever a specimen plot is present; it is outside all folds.
- Adjust elastic fit and Adjust failure elongation are individually collapsible
  directly below specimen warnings and above the plot, outside the details fold.
- Calculation/source/gauge reports and method explanations are collapsible
  within one outer Inspector controls and calculation details fold. The selector
  and view toolbar remain visible.

## Historical implementation notes

The notes below describe earlier change sets and are not a current test report.

Status: Excel consolidation, per-group gauge reconstruction and inspector
measured/reconstructed overlays implemented. Runtime verification not performed.
Tests and output generation deliberately not run, at the user's request.
The runtime uses each specimen's imported Strain 1 gauge length as confirmed
AVE initial dot spacing. Each sample group has its own persistent toggle and
target gauge length within each analysis. Invalid metadata in enabled groups
blocks reconstructed plots rather than silently substituting measured curves.
No specimen geometry or manual peak/endpoint editor has been added.

## Latest change set — implemented, not tested

The user subsequently authorised implementation, explicitly without tests.
The following scope supersedes the historical design notes farther below.

- Gauge controls are compact auto-saving rows (group, target, checkbox), not a
  one-group-at-a-time dropdown. The editable project-wide R² warning threshold
  is visible beside fit warnings above the collapsible specimen tables.
- Publication plots omit explanatory footers and gauge labels. Only the
  landmark marker key is retained where its three marker types are displayed.
  Gauge basis/targets and method notes remain in logs, tables and metadata.
- Replace the former all-groups reconstruction controls with controls for each
  sample group: enabled/disabled and target gauge length in mm. Storage
  is per-group settings inside each analysis definition, alongside the existing
  per-group overrides. This permits two groups with different targets in one
  comparison without changing the imported specimen metadata.
- Preserve existing analysis-wide choices through explicit legacy fallback or
  migration to the analysis's existing groups. Newly added groups should default to
  measured/off, not silently inherit an unrelated target.
- Resolve one effective group policy centrally for plots, properties, caches,
  inspector previews and exports. Retain each specimen's own AVE dot spacing;
  never replace it with a group-average spacing. Exports and UI audit fields
  expose each group's active basis and target, including mixed measured/derived
  views, without adding them to publication plot legends.
- Replace the hard longer-target rejection with a documented model warning.
  The algebra is defined for any finite positive gauge ratio: ratios below one
  reduce the post-peak increment, while ratios above one increase it. This is
  an extension of the proposed localisation model, not a standards-validated
  conversion. Both gauge intervals must capture the relevant localisation;
  deformation outside the measured interval is not recovered by the formula.
  Invalid lengths, missing strain at the actual force peak, incompatible strain
  channels and invalid endpoints remain review errors, with no automatic
  exclusions or measured fallbacks.
- Add a display-only "Overlay measured / reconstructed" toggle to the existing
  specimen inspector. Show a dashed, labelled estimated curve over the measured
  curve and expand full-curve axes to include both. The preview may be inspected
  before enabling reconstruction for that group, provided a target is entered.
  It must not change saved settings, fit selections or measured properties.
- Show AVE spacing, target, ratio, model warning/status, measured/estimated
  failure elongation and toughness, and the actual acquisition peak marker and
  row/time. Keep elastic-fit controls and the measured baseline unchanged. When
  preview is unavailable, display the specific reason rather than a fake curve.
- The earlier peak error incorrectly depended on survival of the peak row in a
  plotting-cleanup grid. That check has already been removed. Subsequent review
  must distinguish a valid original peak removed by cleanup from a genuinely
  absent/nonfinite strain at maximum force; never guess a replacement peak.
- Peak/endpoint manual repair tools discussed earlier remain a separate planned
  feature, not implemented by adding the overlay.
- Do not run tests or regenerate research outputs under the current instruction.

## 1. Consolidated Excel exports — approved

Produce at most two Excel workbooks per analysis export in the existing snapshot
folder. Do not regenerate historical research outputs or change source files.

### `{graph_name}_results.xlsx`

- **Summary:** one row per sample group; properties as columns with calculated
  and Instron results adjacent. Retain separate numeric mean, SD and valid n.
- **Specimens:** one row per specimen; inclusion status and reason, stable ID,
  group/name, calculated/Instron property pairs, yield strain, pre-break stress
  and explicit manual-fit override status.
- **Checks:** specimen fit quality and bounds, warnings, automatic-fit baseline,
  readable override fields, Calc–Instron differences and source references.
  Do not expose raw override JSON as a wrapping table column.
- **Instron comparison:** paired group-level agreement statistics, including
  paired n, mean/SD difference and mean/max absolute difference.
- **Export info:** export identity/time, analysis and calculation settings, units,
  software identification and source provenance. Distinguish fitted specimen
  modulus from the modulus configured for work hardening.

Excluded specimens remain visible and flagged, but do not enter summaries.
The existing hard-ignore rule for files/directories containing `!` remains.
Remove redundant standalone property, uniform-elongation and landmark-summary
workbooks; preserve their nonredundant fields in the consolidated tables.

### `{graph_name}_curves.xlsx`

Conditional sheets, only for methods in the views actually being exported:

- **Tensile landmark**
- **Tensile pointwise**
- **Tensile representatives**
- **WH specimen average**
- **WH landmark**
- **Tensile individuals** and **WH individuals**, when requested by an exported
  view; export each underlying dataset only once.
- **Curve checks:** group/method, contributing n, curve coverage/completeness,
  diagnostics and integrated mean-curve toughness versus mean specimen
  toughness. Do not report a full-curve percentage error for an incomplete mean.

Use adjacent X/Y column pairs per curve with unmerged, single-row headers and
explicit units. Keep each curve's own coordinates and length; leave trailing
cells blank rather than extrapolating, padding or resampling for table layout.
Pointwise curves use strain, measured-stress and projected-stress columns so
external software can draw measured and projected portions separately.

Export-selection rules:

- A landmark-only export must not produce pointwise curves or pointwise area
  statistics merely because shared computation currently builds both models.
- Comparison plots require both methods, once each.
- Static/interactive and with/without-individuals views must not duplicate data.
- Distinct calculation settings in separate views must produce distinctly
  identified datasets. Do not recompute all exported data using the first view's
  settings.
- A table-only export creates only the results workbook and does not calculate
  average curves.
- Strength–elongation scatter plots reuse Summary and Specimens properties.
- Preserve full numerical precision while displaying three decimal places;
  counts are integers, missing numeric results are blank, and missing-data
  reasons/statuses remain explicit. Freeze identifying columns/headers as needed.

## 2. Gauge-length elongation estimate — requested; full reconstruction selected

Add an opt-in choice between measured failure elongation and a derived
standard-gauge elongation estimate. Default to measured data. Never overwrite
source measurements or imply that the estimate is a standards-compliant test.

Using total engineering strain consistently, for each specimen:

    ratio = actual_dot_spacing_mm / target_gauge_length_mm
    estimated_failure_strain_pct = peak_force_strain_pct + ratio * (
        measured_failure_strain_pct - peak_force_strain_pct)

Only the post-peak increment is scaled. Calculate at specimen level before
forming group statistics; do not apply one ratio to group-average properties.

### Dimensions and persistence

- The current summary importer recognises Thickness, Width and Strain 1 gauge
  length (with supported-unit conversion to mm). These are currently exposed
  through diagnostic exports, not a separate editable geometry model.
- Preserve imported values and their provenance independently of overrides.
- Add explicit actual AVE dot spacing and target gauge length in mm. Do not
  silently equate an arbitrary instrument gauge field with confirmed dot
  spacing, or confuse either with overall specimen/reduced-section length.
- Overall specimen length and parallel-section length are distinct optional
  metadata; neither is an input to this formula.
- Allow persistent specimen-level entries/overrides shared across analyses, with
  convenient group/bulk entry and specimen exceptions. Bind overrides to stable
  specimen/source identity and flag changed sources rather than silently reuse
  stale overrides. Personal values remain in ignored local settings.
- Record target-standard identification when provided, but do not infer a
  standard or hard-code a required length from the example values.
- The display/analysis basis selection is persistent per analysis. Show the active
  basis clearly in tables, axes, tooltips and exports.

### Import and endpoint audit

- Preserve original acquisition order, original measurement-row identity, time,
  force and the selected strain/stress channels before cleaning/sorting.
- Use the actual maximum-force point, retaining its original row/index and time.
  Validate finite matching strain at that point; do not silently select another
  peak because its strain is more convenient.
- Where force is unavailable, only permit an explicitly identified maximum
  engineering-stress proxy when the stress channel is confirmed to use a fixed
  original cross-sectional area. Document this fallback and peak-tie policy.
- Preserve the selected failure endpoint's original row/time and selection
  method. The existing final prepared strain is not proof of an independently
  identified physical fracture event; avoid silently changing the historical
  endpoint definition while adding the correction.
- Store measured total engineering strain at peak and at the failure endpoint,
  both lengths and sources, ratio, estimate, basis and validation status.
- If post-peak extension in mm is exported, convert percent to a fraction:
  `post_peak_extension_mm = L_dots * (epsilon_f_pct - epsilon_u_pct) / 100`.

### Validation and interpretation

- Require positive, finite lengths, a confirmed compatible engineering-strain
  basis, a valid peak and a valid failure endpoint at/after that peak.
- Missing or conflicting metadata gives an unavailable estimate with a reason,
  never a silently substituted raw value in a corrected-only group statistic.
- Equal lengths give the measured value; zero post-peak increment is unchanged.
  Warn/block requests outside the supported shorter-target-gauge scenario.
- Preserve raw and derived elongation side by side, with valid n for each.
  Instron agreement checks continue comparing like-for-like measured results;
  do not score the derived estimate against an uncorrected Instron value as a
  calculation error.
- Explain the model assumption: the post-peak extension is assigned to a shorter
  gauge centred on the neck/fracture. Deformation/unloading outside that gauge
  cannot be resolved from a single gauge history. Reprocessing spatial/video
  measurements is preferable when available.
- This estimate remains a total engineering-strain quantity at the chosen test
  endpoint; it is not automatically permanent elongation measured after fracture.

### Full reconstruction scope — user selected

Apply the relation to every point after maximum force, using acquisition order
to identify the segment:

    epsilon_estimated(i) = epsilon_measured(i)  # at/before peak force
    epsilon_estimated(i) = epsilon_u + ratio * (epsilon_measured(i) - epsilon_u)
                                             # after peak force

Stress/force values are unchanged. Preserve original measurements and construct
a separate derived curve; the correction must not mutate raw arrays.

When the derived basis is selected, consistently rebuild individual tensile
curves, representative selection/curves, pointwise and landmark averages,
failure-elongation summaries, strength–elongation plots, curve-area statistics
and the corresponding Excel datasets from the per-specimen derived curves.
Do not move just the terminal point or correct an already averaged curve.
Explicit representative overrides continue to select the same specimen.

The pre-peak response, YS, UTS, fitted E and uniform elongation are unchanged by
this correction. Pre-peak work-hardening calculations and their averaged or
landmark-derived outputs must remain unchanged; test against indirect effects
from sorting, resampling, smoothing and property-cache dependencies.

Maintain separate measured and estimated elongation/toughness properties in the
results workbook and identify the active basis in curve headers/metadata.
The corrected area is an integral of a reconstructed engineering curve, not a
new directly measured or gauge-independent material toughness. Compare the area
of a derived average curve with the mean of the derived specimen areas, never
with a mismatched measured population/basis.

For a selected derived basis, specimens without a valid correction must not be
silently plotted/averaged using raw post-peak data. Report availability and
explicit omissions, require consistent populations for method comparisons and
make missing metadata actionable in the specimen editor. Their unaffected raw
properties remain inspectable. A missing length must not trigger silent changes
to the specimen inclusion flags or unrelated YS/UTS/WH calculations.

### Verification before release

Use synthetic fixtures, not regenerated research outputs:

- The supplied 10% peak / 18% failure / 50 mm dots / 25 mm target example gives
  26%, while peak strain stays 10%.
- Equal gauges, zero post-peak increment, invalid/missing lengths, missing force,
  unavailable peak strain, duplicate strain values, nonmonotonic acquisition
  histories and explicit endpoint selection.
- No pre-peak/WH changes; no alteration of imported Instron values; corrected
  statistics never mix raw fallbacks without explicit labeling.
- Persistence across analyses/restarts, source-change invalidation and cache
  invalidation when lengths or the selected basis change.
- Excel sheet selection, wide numeric curve layout, preserved precision and
  agreement between exported arrays/settings and the displayed views.
