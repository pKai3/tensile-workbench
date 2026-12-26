# Tensile Workbench

## Open or update the workbench

1. Download and extract the latest release, or clone the repository. Existing desktop users can choose **Check for updates → Install update and restart** in the control window.
2. First-time users: run **Install Tensile Workbench - Windows.bat** (Windows) or **Install Tensile Workbench - macOS.command** (Mac). Then open **Tensile Workbench** using its installed shortcut or Dock icon. Use the installer again for repairs or after a manual Git update. See [installation instructions](SETUP.md).
3. The web app opens in your browser and starts automatically. No notebook or kernel commands are needed.
4. On first run, choose data and output folders, defaulting to **./data** and **./output** relative to the workbench folder. Expand **Folders** at the top to change these later.

The current analysis definitions live in ignored `tensile_workbench.project.json`; machine-specific folder choices live in ignored `.tensile-paths.json`. Generic defaults and three synthetic example groups are bundled, but no research data or generated outputs. Personal definitions are not uploaded: back them up or share them separately if desired. Existing environments can be reused. Use Git commits and tags for code history, not version suffixes on filenames.

**Page width** at the top sets a steady preferred width (1600 px by default), capped to your browser window. It is remembered in this browser for the app address, independently of your analysis definitions. Loading samples, changing tabs and clearing results do not resize the page; wide tables scroll within their panels. Plot-card sizing remains a separate display setting.

During data loading, calculations, inspector updates and exports, a loading overlay temporarily blocks further clicks and keyboard edits. It clears when the operation finishes or reports an error; brief operations may complete before the spinner appears. It does not change which data is included or automatically export anything. The initial server startup still uses Voilà's startup screen.

Use **Show sample data** beside the sample-group selector. It adds **Ductile (sample)**, **Balanced (sample)** and **Strong (sample)** in the expandable **Sample data** folder alongside your own groups, without changing either folder path. The toggle is remembered for this installation. Unticking it hides samples from the selector and excludes them from tables and plots; their saved analysis selections and specimen exclusions remain intact and return when re-enabled. Fresh installations show samples by default and include a **Demo comparison** analysis. Existing users can create an analysis and tick the Sample data folder or its individual groups. See [examples](examples/README.md) for provenance and scope.

## Choosing analyses

Deselecting a plot type immediately removes its generated plots, including all specimen and layout variants. Remaining plots keep their current view without recalculation. Removed plots are omitted from subsequent exports; unrelated pending settings still require an update before export.

An **analysis** is a saved setup containing its selected sample groups, settings,
plots and tables. A **plot** is one figure produced within that analysis. Older
project files remain compatible; their internal field names are unchanged.

The **Saved analyses** selector lists named analyses first, then unnamed drafts. **＋ Create new analysis…** is always the last option; choose it, give the analysis a name, then select sample groups and plot views. Existing unnamed `New graph` entries and new `New analysis` entries are displayed as **Untitled analysis (draft)**, without deleting or renaming their saved definitions. **Duplicate analysis** starts from the current analysis's settings. Changes save automatically; hover over the saved-status message for revision/file details.

**Delete analysis** asks for confirmation naming the current analysis. It removes only the definition, never data or exported files. **Undo delete** restores the most recently deleted analysis (and its specimen selections), even after reopening the app; repeat to restore earlier deletions. Deleting the last analysis leaves a blank draft. Undo removes that automatic draft only if you have not edited it. A name collision during restoration gets a “restored” suffix rather than replacing another analysis.

Select sample groups using the exact-name checkboxes. Organisational folders can be nested to any depth: tick a folder to select every group below it, or expand it to make a partial selection. Each ancestor shows a mixed checkbox when only some of its groups are selected. The groups remain separate in statistics and plots, even when selected together. Saved analyses store exact group paths rather than a live folder rule; new groups require selection after **Reload data**. See the [data-folder examples](README.md#add-your-own-data) for how group boundaries are recognised. There is no numbered-range helper; any naming format is supported. The plot-display selector offers **Static plots** and **Interactive Plotly**. Enlarged plots open in a fitted popup; press Escape, click outside the chart or choose Close to return to all plots. The popup itself does not scroll.

Loading never covers the page or locks its controls. Pending specimen values, group summary rows and individual review plots show local spinners. Review calculations run in the background; changing an unrelated group keeps the current group’s UTS review plots. Failed or cancelled jobs replace progress with a visible status.

**Auto-update plots** defaults to on for fresh installations and newly created analyses. Existing analyses retain their saved preference, and duplicating an analysis copies it. Plots calculate in a separate background worker while controls remain available, including inside plot Settings. Rapid changes are combined; results from older settings cannot replace newer ones. Each affected plot shows an **Updating…** spinner, with **Previous plot shown** when retaining an older preview until its replacement is ready. Unaffected charts keep their zoom and display state. Failed plots show an error instead of retaining an old result as current.

Turn **Auto-update plots** off to pause automatic calculation; unfinished previews are labelled **Not up to date**. **Update plots** starts a background update manually. With automatic updates paused, closing an edited plot Settings dialog still applies its changes and starts one update. Exports remain unavailable while the selected visible results are stale or updating. Folded sections remain deferred until opened. Background calculation never exports files.

For large datasets, dense lines in **Interactive Plotly** and measured **Group curve review** use every Nth reading, targeting about 4,000 points per curve. Endpoints and missing-data boundaries are retained; no smoothing, averaging or feature-selection algorithm is used. Property dots, landmarks and error bars keep their exact values. Zooming these overviews magnifies that same subset; open the **Calculation inspector** for all recorded readings and precise manual adjustments. Static plots, publication exports, numerical results and exported curve data retain their existing resolution. Interactive gallery cards are created as they approach the visible area, or when explicitly enlarged.

**Theme → Dark** applies to all interactive charts, including the calculation inspector, measured/aligned group curves, group yield fits and Calc–Instron comparisons. Backgrounds, axes, grids, hover labels and plot keys follow the interface; colours too dark to see are lightened for display. Switching themes preserves zoom, hidden layers and unsaved manual-fit/EL previews without recalculating or saving analysis settings. Returning to Light restores the original colours. Static publication previews and exported figures keep their original appearance. Interactive gallery legends use two columns with wrapped labels and space beneath the x-axis; very narrow panels fall back to one column.

CSV import converts only the strain, stress, force and time channels used by the analysis, with a direct numeric path for ordinary exports and cleanup for decimal-comma or unusual-whitespace values. Original unit declarations, printed precision and missing readings are retained. No persistent data cache is created. During a session, changing one specimen's fit or failure endpoint retains the other specimens' calculated properties; plot-only settings do not rebuild the property tables.

Individual hover labels across tensile, representative, scatter and both WH plots use the matched **operator specimen name**, as in the specimen table. Without that label they use the actual CSV stem, never an arbitrary curve number. WH labels stay attached to the original specimen even if another specimen has no valid WH curve. Source IDs and filenames are unchanged; publication legends remain group-only. The inspector selector also uses specimen names.

Plot group names default to the final sample-group folder name, not its full organisational path. Saved display names and analysis-specific label overrides take precedence. Full relative paths remain internal identities and are available in the selection/data views. Use custom labels if two groups have the same leaf name and need distinguishing in a figure.

The page keeps the summary table's natural-width requirement across property-table tabs. The wider specimen table scrolls horizontally within its own panel instead of widening the page when selected. Plot size/layout settings still control the space reserved for plot cards.

### Moving data and retaining settings

Open this version **before renaming or moving existing data** and let the initial check finish. The app records SHA-256 fingerprints of raw specimen CSVs for research groups with saved selections/settings. Summary reports are read and verified separately; editing a summary label does not change raw specimen identity. Previously indexed groups remain tracked even when not selected. Unchanged files reuse cached fingerprints without tensile calculations. Missing or changed identities trigger a search across configured projects; bundled examples are separate.

Checks run at startup, after folder changes settle while the page is visible and idle, and through **Reload data** or **Check now** beside the selector:

- Unique, unchanged files renamed within the same group reconnect automatically. This includes renamed export subfolders and simultaneous filename swaps, even when the old paths still exist.
- A complete group rename also reconnects automatically when the old group disappears, exactly one previously unknown group matches its entire indexed inventory, and no settings conflict. Saved group labels remain as set; a folder rename does not change a treatment description.
- Individual transfers into a different group require **OK, migrate settings**. Specimen fits, exclusions, data-use modes, variables and RA assignments follow the specimen. The destination retains its group settings and existing analysis group selections stay unchanged. A transferred representative is cleared from its former group.
- Partial historical evidence, multiple matching destinations, ambiguous identical renamed files and conflicting saved settings need review. No arbitrary match or overwrite is made. Original paths that now contain different data are checked against the old fingerprints rather than silently replacing them.

Pending identity changes are withheld from calculations, even when an analysis explicitly includes that path. The specimen table and inspector explain the review requirement. Underlying inclusion choices are retained. Missing or unreadable sources retain their saved settings; an offline project root is not treated as a move. Unresolved prompts return on subsequent checks. Making a copy while keeping the original does not transfer its settings.

Whole-group reconnection updates analysis selections, plot order/labels, colours, gauge and modulus settings, representative choices, global specimen exclusions/data-use modes, analysis-specific exceptions, manual YS/EL overrides and histories, variables and RA assignments. Recoverable deleted analyses are updated too. All mappings are applied together, so filename swaps cannot exchange specimen settings accidentally. Raw-content fingerprints on manual overrides are retained. Source CSVs and previous exports are never edited or regenerated.

Every automatic or approved transfer is verified again before saving, preserves a protected pre-migration backup, records old/new paths and its automatic/approved basis in the personal project history, and clears previous results for rebuilding. To recover a mistake, restore the corresponding project backup **and** the original file layout; restoring settings alone while leaving renamed files in place can cause the rename to be detected again.

For a deliberately removed group, use **Forget group** beneath its missing-location message and confirm. This clears its saved analysis references, specimen settings and move history; no forgotten-group log is kept. Source files and exports are untouched. An available group cannot be forgotten through this control.

Existing manual-override fingerprints can provide partial evidence when no older full inventory exists. Unverified settings remain at their original paths. Without prior fingerprints, restore the old layout and reload once before reorganising it. Byte changes to a raw file (including re-exported headers or line endings) are not automatically treated as a rename; restore the original data or resolve the identity discrepancy first. Keep summaries with their group and update export identifiers consistently: hash recognition does not substitute for verification of the correct summary row.

## Property tables

### Saved specimen overrides

The top-level **Saved specimen overrides** page is independent of the current analysis and group selections. It lists one row per current elastic-fit override, manual failure endpoint, whole-specimen exclusion or data-use policy, including analysis-specific exceptions. Search by group/specimen/path/reason, or filter by type, scope and enabled/disabled status. The group and specimen identify each setting; expand **Source identity** for its exact relative CSV path. Already-loaded operator labels are used when available; otherwise the table explicitly identifies the CSV filename. Unavailable specimens are retained and marked, not silently removed. Deleted-analysis recovery snapshots and historical events are not part of this current-settings view.

- Tick individual rows, or the header checkbox for all visible rows. Changing a filter clears the selection so hidden rows cannot be changed accidentally.
- **Disable selected** saves the values but stops applying them. **Enable selected** restores those exact values. Disabling an analysis exception restores the global policy; disabling a global override restores automatic/default behaviour unless an analysis exception remains active. Disabling an exclusion can therefore re-include a specimen.
- **Remove selected…** asks for confirmation before deleting settings. Removed overrides cannot be re-enabled; source data and exports are untouched. You can create a new override through the usual specimen editors.
- A conflicting re-enable or a setting changed since selection aborts the whole action rather than overwriting it. Refresh and review before retrying. Existing source-fingerprint validation still applies to enabled manual fits/endpoints.
- Saving a fresh setting in the specimen editor replaces any disabled older setting of the same type/scope. Global data-use edits replace parked global exclusions/data-use choices; analysis exceptions remain independent.

Changes persist in your ignored personal project file. This is not a history log, and bulk actions do not append a removal log. Disabled settings follow approved moves and are cleared by **Forget group**. Opening this page does not calculate curves; after changing settings, return to **Analysis** and choose **Update tables** or **Update plots**. Old previews are cleared so they cannot be mistaken for updated results.

### Current analysis's property tables

Expand **Specimen properties · tables and calculation inspector** above the plot controls to see the tables and their update/export buttons. This section starts collapsed and can be folded away without clearing or recalculating its data. The tables work with **all plots switched off**. Changing selected sample groups updates the tables. **Update tables** refreshes the view without making plots; **Reload data** rereads files after source data or summaries change. **Export tables only** writes Excel tables without constructing any average curves or plots.

**Reload data** is available at the top of the specimen-properties section as well as beside **Update plots**. The tables button rereads source CSVs and summary files, refreshes the tables and clears stale plots without rebuilding them. The plot-area button also updates selected plots. Neither requires a page refresh. Source-code updates still require restarting the app. Reloading discards unsaved inspector previews; applied overrides remain saved (and are checked against the source fingerprint).

- **Summary:** one row per group, with properties as columns and adjacent **Calc / Instron** cells showing mean ± sample SD. **Uniform Elongation** and **Tensile Toughness** retain both columns; missing/unsupported Instron imports remain placeholders. The parser supports uniform elongation from Strain 1 at maximum force; Instron toughness import is not yet implemented. Elongation has **Instron / Calc / Reconstruct**: the reported break result, selected CSV endpoint, and its gauge reconstruction. Reconstruct is blank unless enabled for that group and available. Last valid CSV strain is not a main-table column. Included n is shown beside the group; each cell shows its own valid n when different. These are statistics of individual included specimens, not properties measured from an average curve. Missing values show “—”. Excel keeps means, SDs and counts in separate numeric columns, with the same property order and basis.
- **Selectable summary table:** the button above Summary opens the same group statistics with **Mean**, sample **SD** and **n** in separate numeric cells. Drag across cells to select a rectangular range, use Ctrl/Cmd+C to copy it as TSV, or use **Copy CSV** / **Copy TSV** for the selection or full visible table. The view follows Summary search and group order, keeps full numeric precision when copied, and does not recalculate results.
- **Specimens:** **Data use** dropdowns at the far left and an **Applies to** selector, followed by the same properties and source-specific EL columns as Summary. Calc elongation always shows the unreconstructed detected endpoint; Reconstruct shows its correction separately. Calc toughness uses the group's selected measured/reconstructed basis. Instron remains the original reported value where provided. Peak-force row numbers, timestamps, final-reading bookkeeping and plotting-grid diagnostics remain in the inspector/audit data. Useful fit, geometry and **EL source for plots** fields remain at the right. Operator **Specimen text input** is displayed when available; the underlying CSV identity remains in the tooltip and export. A single **Checks** column contains only failures/review items, one per line; it is blank when nothing is flagged. Excluded rows remain dimmed; individually excluded properties remain visible but crossed out.
- **Calculation inspector:** click a specimen name to see its measured values, original Instron values and exact differences, plus fit and gauge details. **Original CSV ↔ Instron verification values** gives the values and tolerances used for matching checks. **Source and preparation details** contains full source paths and acquisition provenance. Separate Instron and Checks tabs are no longer needed; detailed diagnostic records remain available on the exported **Audit** sheet.

Filtering and sorting affect only the displayed tables, not analysis selection or exported populations. Ordinary results display two decimals. Summary means, ± symbols and SDs align separately down each property/source column for easier comparison. Elastic-fit R², its warning threshold and fit/yield strain details display five decimals in tables, inspector readouts and Excel; yield-detail strain tooltips also use five decimals. Calculations, comparisons and Excel cell values retain full precision. Counts and row identifiers remain integers. Editable settings retain their entered precision. Missing/unresolved results remain blank, never zero. Summary SD is unavailable for n=1.

### Group yield fits

The **Group yield fits** tab shows one yield-detail plot per specimen in the chosen sample group, ordered by specimen name. Every plot shows the measured curve, selected fit points, elastic line, 0.2% offset line and Calc YS, with **R² to five decimal places** above it. Available matched **Instron YS** values appear as hollow diamonds at the first ascending pre-UTS crossing of the CSV curve; their plotted strain is interpolated from the CSV, not supplied by Instron. Missing or unverified reference values do not create a marker. The heading identifies automatic or saved manual fits and shows E and YS. Missing fits show “R² unavailable”; high R² alone does not establish that the selected interval represents the elastic region.

Choose one, two or three columns, and use **Use the same axes** to compare specimens on common scales. Narrow windows reduce the number of columns automatically. Fully excluded specimens are visible by default with their exclusion labels; display controls do not change inclusion or calculations. **Inspect / adjust** opens that specimen in the existing calculation inspector. The grid loads only when its tab is opened, uses the current analysis settings and saved overrides, and does not refit specimens when changing scales or columns.

The tabs run **Summary → Specimens → Group curve review → Group yield fits → Calculation inspector**. Above them, expand **Import summary** for a table of tests found, curves loaded, duplicate candidates and imports needing attention. Actual import failures remain visible outside the fold.

### Summary comparison and inspector layout

Calc–Instron comparison plots use the **formal sample-group name** (the final group-folder name), not the publication label override. Folder-qualified identities still distinguish otherwise identically named groups internally. Publication plots keep their own chosen labels.

On **Summary**, expand **Calc–Instron comparison · percentage differences** below the table. For every included specimen with both values, it calculates `100 × (Calc − Instron) / Instron`. The bars show each group's mean paired percentage difference, with ±1 sample SD error bars. Compact panels run **three across** on wide screens, two or one on narrower screens. Each property has its own independent percentage-axis scale, so large discrepancies in one property do not hide small differences in another. **UTS is not plotted here:** differences beyond exported-value rounding tolerance remain flagged in specimen Checks. Zero means agreement; positive means Calc is higher. These are means of specimen-level differences, not ratios of group means, and SD shows specimen scatter rather than a confidence interval. Hover for paired n, original-unit means and the number of specimens carrying review checks. A single pair has no SD bar. Properties without usable comparisons are omitted, as are nonfinite values and zero Instron denominators.

The **Spread · SD** table directly below each panel shows Instron SD, Calc SD, paired n and `100 × (SD Calc / SD Instron − 1)` for each group. Both sample SDs use exactly the same paired specimens as that property's plot, in the original property units. Negative change means less scatter in Calc, not necessarily greater accuracy. This compares the spread of the two sets of values, distinct from the plot's SD of paired differences. For n<2 both SDs are unavailable; with zero Instron SD the percentage change is unavailable, not zero. Unavailable entries display a dash. Values smaller than the two-decimal display precision show `<0.01` instead of a misleading zero; hover reveals additional precision. These statistics are also included in the existing **Calc-Instron agreement** worksheet, where UTS is retained for audit only.

This comparison uses **measured** calculations even when gauge reconstruction is enabled. Failure EL compares the selected measured CSV endpoint with the imported Instron break result; their definitions can differ. Existing identity and calculation checks still require review—numerical discrepancies are not automatically discarded. The plot reuses existing tables and renders only when expanded; it does not generate publication plots or rerun tensile calculations. Summary group filtering affects the displayed plot, not the export population. The same numbers are available in the **Calc-Instron agreement** worksheet of the normal results workbook when paired data exist.

In the **Calculation inspector**, the selected specimen's check messages appear above the plot. They refresh during unsaved override previews and are hidden when nothing is flagged. **Adjust elastic fit** and **Adjust failure elongation** sit directly below these warnings and above the plot, each independently collapsible and outside the larger details fold. **Show on plot** stays directly below the plot as its visible checkbox legend; it is not inside a collapsible section. Expand **Inspector controls and calculation details** below the legend to access property comparisons, endpoint details, the gauge model, source information and method explanation. The specimen selector and view buttons also stay outside this fold.

### Include/exclude specimens

The explanatory text above **Specimens**, including inclusion rules, source labels
and the current EL basis by group, is under the initially collapsed **About the
specimen table · inclusion, checks and data sources** section. Filters, Data use
controls and the specimen-specific Checks column remain visible outside it.

The **Data use** dropdown is **global by default**, saved in the personal project file. **Exclude specimen entirely** applies to existing and future analyses, including statistics, Instron comparisons, both tensile averages, both work-hardening methods, representative selection and individual plots/exports.

For an exception, first change **Applies to** to **This analysis only**, then set Data use. This explicitly overrides the global setting for this specimen in this analysis. Choosing **Global default** again removes the exception and restores the current global choice; it does not copy the local choice into the global setting. Changes to the global default leave other analyses' explicit exceptions untouched. The row shows the global data-use mode while an override is active.

On first opening this update, existing exclusions from active analyses are promoted to global exclusions, retaining their reasons. Deleted analyses' historical exclusions are kept as local overrides if those analyses are restored. A new analysis inherits the global choices; duplicating an analysis also copies its explicit exceptions. The previous project save remains in the normal backup. An excluded representative override falls back to an included specimen; a group with no included usable specimens has zero summary counts and is omitted from plots.

Fully excluded specimens remain in per-specimen/diagnostic exports, with effective inclusion, data-use mode, excluded properties, scope, global default, specimen identity and reason; they never contribute to averages. Searching/sorting is display-only. With live preview off, changing Data use clears the old plots and requires **Update plots**. With live preview on, plots update automatically. Tables update independently of plot selection. All selection settings are private/ignored, not shared deployment defaults.

Partial exclusions distinguish **AVE failed after UTS / Broke outside dots** (retain YS, UTS, E, uniform EL and pre-peak WH), **AVE failed after yield, before UTS** (retain YS, E and Instron UTS), and **AVE unreliable throughout** (retain Instron UTS only). Calc UTS needs reliable strain around the peak; the recorded stress peak remains in the audit. The outside-dots option assumes strain remained reliable through UTS. Stress must remain trustworthy; YS requires trustworthy strain through the offset intersection. All partial modes omit failure EL, reconstructed EL, full-test toughness and full tensile shape. Instron properties use the same eligibility except that reported UTS does not require strain data. Raw values remain available for inspection and audit rather than being deleted.

**Exclude from shape** retains all valid properties, including measured/reconstructed EL, toughness, uniform EL and imported Instron comparisons. It omits the specimen from both tensile averaging shapes, representative selection, and both work-hardening curve methods. It remains eligible for strength–EL scatter pairs and for the property means that anchor landmark curves. This is not an AVE-failure mode: choose it only if those properties remain trustworthy. Its saved scope/reason and analysis exceptions work exactly like other data-use modes; no source data are deleted.

**Group curve review → Measured** overlays one selected group's raw curves without fracture trimming, reconstruction or smoothing. It loads on opening the tab. Specimens are sorted naturally by displayed name (1, 2, 10). Click a curve or specimen name to highlight it; use **Inspect highlighted specimen** for fit/endpoint review. Each exclusion mode has its own line style and a short label in the specimen key outside the plotting area. Hover shows the full mode. The key has no inclusion or visibility checkboxes: clicking a name only highlights the curve, even if clicked again. Data-use and scope controls in the table below are the only exclusion controls. Fully excluded specimens are visible by default as faint long-dashed lines; **Show fully excluded specimens** is a display-only filter. A recorded-time axis is available when strain itself is unreliable.

The review's **YS**, **UTS** and **EL** toggles independently show calculated landmarks on each measured curve, including saved manual fit/EL overrides. They default to off and retain their setting while switching groups or axes. These are not Instron or reconstructed markers. Excluded properties remain available diagnostically as hollow markers with an explicit exclusion label on hover; they still do not contribute to analysis. Missing values or coordinates produce no marker. The fully-excluded display filter applies to markers as well as curves. Toggling markers keeps the current zoom and never changes analysis settings.

Group-review lines use vector strokes with fixed pixel dash lengths, matching the legend swatches even when a specimen is highlighted. Dense lines use the display-only subset described above, in original acquisition order with missing-reading gaps retained. Calculations and the specimen inspector keep all readings.

**Group curve review → Landmark-aligned** shows the actual transformed contributions to the current analysis's full tensile landmark average. It uses the same stage grid, manual fit/EL overrides, data-use policies and group gauge-reconstruction settings as the publication curve. Only the selected group is calculated; no exports or pointwise averages are generated. Coloured contributions have equal weight and average pointwise to the thick mean line. The view reports shape n and separate YS/UTS/EL counts. Group-mean markers default to on; their toggles are separate from the measured-view preferences. Time is not a meaningful aligned coordinate, so the time-axis selector is disabled here.

Each specimen's three sections are mapped to the group's landmark strains. The same **mean-derived stress transformation** is then applied to every specimen's corresponding section—not an independent stress normalization to identical specimen endpoints. This preserves the group average exactly and shows residual specimen-to-specimen shape variation. Different transformations on adjacent stages can introduce jumps in an individual contribution; sections are separated rather than joined by invented segments. These aligned lines are synthetic contributions, not measured specimen curves. Shape-excluded, partial-AVE and fully excluded specimens stay listed without fabricated curves. If eligible curves cannot produce a valid mean, the view explains why and the measured view remains available.

The [synthetic landmark-averaging schematic](docs/figures/landmark_averaging_schematic.svg) illustrates specimen stages, equal-progress averaging and anchoring to eligible group means; it contains no research measurements.

**Landmark averaging with mixed eligibility:** trusted full curves supply the three stage shapes; each stage's mean shape is remapped between the eligible group mean landmark coordinates. YS/UTS can use more specimens than failure EL. Each coordinate has its own valid n and sample SD, retained in the curve export. Landmark WH uses eligible pre-peak shapes (including after-UTS AVE failures). Pointwise averages and representative curves use only full eligible curves. Without a trusted shape or ordered mean landmarks, no landmark curve is fabricated. Strength–EL individual dots require paired eligible values; the group means can use paired specimens or all eligible values per property, selected separately in each plot's Settings. An on-screen warning lists partial exclusions and explains the selected averaging basis. Publication plots do not receive these warnings.

Research exclusions use file paths relative to the data folder, not absolute machine paths or B-number names. Bundled samples use a separate `sample-data://` identity so they cannot collide with real specimens having the same names. Both survive moving their source folder to another computer. Renaming/moving individual CSVs **or their sample-group folders** changes their path; [content-based move protection](#moving-data-and-retaining-settings) reconnects verified renames automatically and requests review for group transfers or ambiguity. Missing-file exclusions remain saved in case those files return. Unticking Include does not rename or modify any source file.

**Landmark plot counts:** the tensile legend uses `(n=8)` only when shape and all landmark-coordinate counts agree. Otherwise it distinguishes the populations, for example `(shape n=6; YS/UTS/EL n=8/8/7)`. The YS and UTS counts refer to strength; EL refers to failure elongation. Hover over a tensile landmark in Plotly (including the aligned group-review view) for its separate **Strain n** and **Stress n**; these govern the corresponding means and SD bars. The curve workbook already retains these counts in **Curve checks**. Landmark-derived WH legends show only `(shape n=6)`: the number of specimens contributing to the pre-peak shape. YS/UTS/UE supply input anchors; their counts remain in the calculation log and curve export. WH triangles show calculated UTS stress in true coordinates, with optional specimen UTS SD bars; no yield markers are added. Pointwise-only plot counts are unchanged.

**Plot gallery:** results follow the picker from Tensile response through Work
hardening to Properties & trends. Each category and plot card folds independently.
The gallery uses the window width independently of Page width. Choose Left or
Centre, and Same size or Fill space. Folded sections skip plot updates and show
a placeholder until reopened and calculated. Export uses the ready results
without calculating any deferred plots.
Considère metrics are included in the calculation log and CSV on plot export;
the preview’s calculation details show only a short status note.

**Representative work hardening** and **Considère → Representative** use one
specimen per group, matching **Representative tensile curves**. Change the
selection in **Representative tensile curves → Settings**. Both reuse the same fitted engineering-stress curve as that specimen’s Calc UTS.
Work hardening uses its derivative with respect to true plastic strain; Considère
uses its derivative with respect to total true strain. Neither refits a truncated curve.
The curve workbook identifies the selected specimens on separate sheets.

Use **Specimen properties → Group UTS fits** to review the shared stress fit. The processing order is: original engineering-stress readings → supported loading sections above 0.2% true plastic strain → optional Hampel despiking → optional rolling median → selected stress smoother and its slope estimates. Both optional filters act on engineering stress, with full window widths measured in engineering-strain percentage points (pp). Elastic modulus and offset yield retain their raw-data calculation.

**Savitzky–Golay** is the default: a **0.75 pp** engineering-strain window and polynomial order **2**. Each supported section is sampled on a uniform strain grid. At each grid point, one local polynomial supplies both its central fitted stress and its own slope. Windows advance one grid point, sharing N−1 of their N points. Full windows shift inward at the section ends. Off-grid stress and slope queries interpolate those two sampled estimates linearly; the display line is never differentiated and no extra cubic is fitted. These overlapping estimates are not a single globally differentiable polynomial. SG does not use a noise estimate or integration anchor.

The earlier 0.40 pp default retained unacceptable derivative fluctuations on real specimens. The default is now **0.75 pp**. Existing explicitly saved windows remain user choices; groups can override the analysis setting. Wider windows can overshoot sharp stress drops, so inspect both stress and derivative and retain overshoot/end-window review flags. A small stress-fit RMS does not certify derivative quality. The spline remains available with its own sharp-peak protection.

**Smoothing spline** remains available. It fits measured strain locations, including nonuniform spacing, and supplies its analytic derivative. **Spline scale (pp)** defaults to **0.50 engineering-strain pp**. This is an approximate interior half-amplitude wavelength, not an SG window width; larger scales suppress longer fluctuations. Strain-cell weights reduce dependence on acquisition density. No neighbouring-point noise estimate or strength multiplier controls this fit. **Protect sharp peaks** automatically reduces the scale when smoothing creates a near-peak maximum above nearby measured stress. Requested/effective scales and stress residual RMS are available in **Inspect / adjust** and Audit. It preserves broad secondary maxima rather than forcing one crossing. With smoothing off, the curve joins prepared stress readings linearly. With all filters off, it retains those readings without an integration anchor.

**Preview fits** changes only the review cards. Saving defaults or a group override updates UTS, uniform elongation, work hardening and Considère together. The method, its controls and conversion modulus travel together to background plot workers. Earlier plastic-domain polynomial window/order settings are retired rather than reinterpreted as engineering-strain SG settings. The former spline strength is preserved as an inactive legacy value; it is not converted into the new scale. Existing analyses without a scale use 0.50 pp with sharp-peak protection; explicit new scale settings are retained. Personal files are not rewritten just by loading the new defaults. Fracture detection and its strain endpoint are unchanged.

The two work-hardening averages retain different definitions: **Mean specimen work hardening** averages individual rates at common plastic strain. **Landmark-derived work hardening** aligns existing specimen stress and slope estimates by their yield and UTS landmarks and averages both fields. Stage strain mappings and stress rescaling are included in the slopes. With SG, its local slopes are carried through directly; they are not replaced by slopes of a joined stress line. There is no second smoothing fit or noise estimate on the mean. Group WH and Considère share this composed pair. Every contributing specimen must have fitted support at a location; missing support leaves a gap instead of changing the population. Alignment can shift the response outside the unaligned individuals' pointwise envelope.

**Considère criterion:** tick any combination of **Group average**, **Specimens by group**, **Representative**, and **All specimens overlaid** under **Work hardening**, then
**Update plots**. **Specimens by group** creates one panel per group; **All specimens overlaid** overlays eligible specimens with one colour and specimen count per group, without averaging. Under **Plot layouts**, choose any combination: full
pre-UTS response, the necking region on its own, and full range with that
region enlarged in a framed inset. The window follows the Calc UTS
points by default. In **Axis limits**, untick **Automatic necking window**
to set both bounds.
The **Axis limits** tab puts Overview and Necking region side by side. Each section
has X and Y Min/Max fields. The overview X minimum and maximum can be set
independently. Axis limits crop the display only. Modulus and the minimum plastic
strain control where the dashed line starts, not the fit or intersection.
Solid is true stress: the measured elastic prefix (the aligned mean for a group) followed by the shared fitted plastic response. The elastic stress remains plotted, without extrapolated fitting or assigned hardening there. Dashed is the method's slope estimate transformed to unit total true strain. At the selected supported descending slope crossing, the two meet by the coordinate conversion. A raw corner has no unique derivative and does not acquire a manufactured zero slope.

The group view aligns the selected specimen crossings at the mean UTS strain. Their actual shared slopes establish the crossing; it is not imposed on a separately fitted mean. Individual fits retain measured post-peak support, while the composed material-response curve stops at aligned UTS. Stage corners remain discontinuities. **Slope vs display finite difference** compares the method's slope with finite differences of sampled stress. For SG these are different estimators, so a difference is expected; it is neither an uncertainty estimate nor a failed consistency check.

Export plots to save the selected layouts and metrics CSV; include tables for the plotted curves. Specimen layouts reuse each specimen’s own fitted curve and retain its identity.
**WH UTS markers:** triangles come from the calculated UTS values used in the tables, converted to true stress and true plastic strain for this plot. The group marker uses its UTS and uniform-elongation property means. Marker heights are never read from the hardening curve; optional SD bars describe specimen UTS stress and strain, not derivative values. The table continues to report engineering UTS. Because WH is a derivative with respect to plastic strain, equality of marker height and hardening rate is not the total-strain Considère condition.

### Calculations

Imports use explicit engineering units from the column heading or units row;
conflicting declarations and true-only channels require correction. No percent
conversion is inferred from specimen ductility. `Time (s)` and other recognised
time units retain acquisition timestamps. Original unit declarations and
conversion factors are recorded in Audit. Decimal-comma numbers are supported
in semicolon/tab-delimited files; thousands separators are not inferred.

Finite strain-reversal readings are retained in both prepared views. Initial
invalid readings are trimmed consistently; fracture selection still uses the
original acquisition sequence. A reversal larger than the greater of 0.01
percentage point or 0.1% of recorded strain span is recorded as an informational
note in inspector details and Audit; it does not itself trigger review. These are
application reporting thresholds; no smoothing or clipping repairs tracking data.

Per-specimen properties are calculated independently of landmark alignment. A specimen may have valid YS/UTS/elongation/toughness even when its post-UTS segment is insufficient for a landmark curve. Each property keeps its own availability/valid count.

Automatic elastic fitting uses **Context-supported elastic-window search (v5)**. It starts with the pre-UTS 20–50% UTS window (or saved fit fractions), tries six translations towards higher loads ending by 80% UTS, then tries progressively lower windows scaled by 0.7 up to fourteen times. It also checks half-width windows and intermediate steps between the lower windows. Additional windows on a 5%-of-UTS grid span at least 20% of UTS, with upper bounds from 30% to 80% UTS. This checks the wider loading trend as well as short regions between seating and yielding. **Automatic fits exclude all readings below 10% UTS**, clipping candidate lower bounds at that threshold. Recorded curves and manual fits retain those points.

Every candidate needs at least twelve points, a positive resolved slope and R² ≥ 0.98. The usual half-slope agreement limit is 5% of the whole-window slope, or 2.5% in the stricter R² ≥ 0.995 tier. For broad windows spanning at least 40% UTS with R² ≥ 0.995, each limit can increase to `10 × RMS residual / measured stress span`. This accommodates correlated tracking variation across a broad interval; short windows retain the original limits. Selection then considers the surrounding data:

- Set a local candidate aside if a supported window at least 1.5 times its stress range also explains their shared readings. The wider window must contain the local interval or overlap at least half its stress range; partial overlaps need at least twelve common readings. A stricter local candidate requires a stricter wider candidate. Compare both lines on those same shared readings. The wider line's RMS error there must be no greater than the largest of twice the local line's RMS error there, twice the wider window's own RMS residual, and 5% of the shared stress span. This stops a narrow tracking fluctuation winning merely because its local slope is steeper, including patches that straddle the edge of a broader supported region.
- Prefer the widest remaining candidate in the stricter tier, otherwise the widest in the measurement-noise tier. A remaining candidate more than 10% steeper can still supersede it: a smooth plastic or seating segment must not hide a distinct, supported elastic region that its line cannot explain.
- Allow one boundary refinement if it retains at least 75% of the chosen stress span, changes slope by no more than 10%, and at least halves the RMS residual. This removes a small amount of seating or yielding at an edge without repeatedly shrinking into another local patch.
- Early windows entirely below 10% UTS are used only to detect a cutoff conflict, never to calculate automatic E/YS. If a supported early window spanning at least 1% UTS is more than twice as stiff as the chosen later window, automatic E/YS remain unavailable and require a manual fit. This prevents substituting a plastic slope when the elastic region may lie below the cutoff.

These numerical thresholds are application heuristics, not a standards-defined modulus procedure. The user-set R² threshold still controls the separate review warning. No data is smoothed or altered, and Instron values are not used to choose the fit.

**Fit sensitive to selected range** is a separate review check; it does not
change the selected fit, E, YS or inclusion. After resolving offset YS, compare
the selected modulus with other intervals surviving the contextual selection
checks. An alternative must be in the stricter support tier, span at least 30%
UTS and 75% of the selected interval's stress range, overlap at least 25% of that
range with twelve common readings, and end below the calculated yield stress.
This avoids treating tiny tracking patches or a separate post-yield region as
competing elastic fits. Flag the largest difference when
`|E_alternative / E_selected − 1| > 0.10`, using unrounded values.

The warning appears in specimen **Checks**, the review filter, **Group yield
fits**, and above the inspector plot. Inspector details and Excel **Audit**
retain the alternative interval, E, R² and percentage difference. A valid manual
fit clears this automatic sensitivity warning from active checks while keeping
the automatic comparison in Audit; its ordinary fit-quality checks still apply.
The comparison is a sensitivity check, not a confidence interval or proof that
either slope is physically correct. When no alternative qualifies, comparison
fields remain blank.

The chosen line supplies the modulus; shifting it by 0.2% strain gives the first eligible crossing before UTS. If no window is supported, automatic E and YS remain unavailable and flagged; the starting range above the cutoff is retained for inspection/manual adjustment. The inspector reports the actual chosen bounds separately from the starting fractions. Bounds, point count, selection tier and half-window slope difference are exported in Audit. This remains a heuristic, not independent calibration or proof that a region is elastic. This fitted modulus is not the fixed/group-specific modulus used in work-hardening calculations. Landmark plots consume the same specimen-property calculation.

Calc UTS uses the **highest-stress supported descending slope crossing**. Only exactly equal stresses use a latest-crossing tie-break. The former allowance for a slightly lower later peak is removed, including its control and audit fields; old saved allowance values are ignored for both analyses and group overrides. Stress and uniform engineering elongation come from the highest crossing together. Multiple crossings remain flagged. SG crossings interpolate adjacent local-polynomial slope estimates; spline crossings use its analytic derivative. Both feed WH and Considère through the same coordinate conversion. No derivative is integrated to recover stress. Elastic modulus and offset yield remain independent raw-data calculations.

The smoothing spline uses SciPy’s public [`make_smoothing_spline`](https://docs.scipy.org/doc/scipy/reference/generated/scipy.interpolate.make_smoothing_spline.html): a natural cubic spline with a squared-curvature penalty and strain-cell residual weights. Sharp-peak protection checks maxima within 1% of the highest fitted maximum against measured maxima within ±0.05 strain pp (wider for sparse readings). If excess exceeds 0.02% of measured peak stress, it reduces the scale by 20% and refits, stopping at 0.05 pp. An unmet check at that floor requires review. This local overshoot guard is distinct from the 0.1% UTS selection allowance. It does not certify sufficient smoothing, physical necking or uncertainty. The [strain-scale validation note](docs/validation/strain-scale-spline.md) describes the implementation and real-data checks. The earlier noise-budget implementation is historical; its diagnostic note does not describe the current application spline.

When no supported crossing can be selected, Calc UTS uses the maximum of the retained fitted stress curve on the measured-peak branch. If no fit supports that peak, it uses the recorded maximum with a valid strain coordinate. This is labelled **Maximum-stress fallback** and remains review-flagged. Its strain is an elongation estimate, not confirmed necking. WH and Considère keep the actual slope: no crossing is fabricated or derivative adjusted to meet the marker. Invalid or missing peak coordinates remain unavailable. There is no nearest-crossing substitution. Zero/multiple crossings, confirmed strain recoil, substantial fitted-stress overshoot and selected SG crossings in shifted end windows require review. No automatic exclusion is applied. Brittle specimens can have a small SG crossing that disappears at another window or with the spline: mathematical support does not establish physical necking. The recorded peak remains in Audit and Instron values are unchanged. Analysis EL, toughness and reconstruction retain their original selected acquisition endpoint.

EL provenance is explicit:

- **Instron:** the imported Strain 1 at break result.
- **Calc:** strain at the selected CSV endpoint. Audit identifies the sudden-drop criterion, 10% crossing, unconfirmed estimate or manual selection.
- **Reconstruct:** the gauge model applied to that same endpoint, only when enabled and available.
- **Last valid CSV strain:** the final finite strain reading in original acquisition order. Retained only in the inspector and Audit, along with its row/time.
- **Max retained CSV strain:** preserved in the inspector and Audit only. It is not a substitute for fracture EL.

#### Automatic failure-elongation selection

The inspector has a collapsible **How failure elongation is selected** explanation. Per-specimen **Fracture detection details** below the plot records which criterion was met, the selected original row and unloading evidence. The method is **Acquisition-order endpoint selection (v12)**. An export that ends above 10% or 2% of peak is not automatically unusable or an endpoint-review failure. Calc EL is total engineering strain (elastic + plastic) at the selected endpoint, not permanent elongation measured after rejoining the broken specimen.

Detection uses original force readings, with engineering stress as an explicit proportional proxy if force is absent. It does not smooth, resample, sort by strain, merge duplicate strain readings or use work-hardening filters. The first maximum load defines the start of the post-peak search. No brittle/ductile selector is required.

1. **Substantial sudden drop:** for consecutive readings, let `D = F[n] − F[n+1]` and `P = |F[n−1] − F[n]|`. Require `D > 5 max(P, noise)`, `D ≥ 0.05 Fmax`, and `D ≥ 12 noise`. Select the measured strain at `n`, before the drop. A later recorded load below `0.02 Fmax` supplies additional unloading evidence; it never waives the minimum drop. This prevents a near-zero preceding change from making a noise-sized fluctuation qualify. These numerical safeguards are application policy.
2. **Sudden drop without recorded 2% confirmation:** retain its pre-drop reading as **Detected** if the decrement is at least 5% of peak and above twelve noise units, in addition to satisfying the >5× and non-recovery checks. Lack of confirmation is retained in the audit; it is not a review failure by itself or called ISO-confirmed. These extra evidence requirements are application safeguards. A tiny decrement following a near-zero change does not suffice.
3. **Rapid collapse spread across multiple readings:** a separate heuristic identifies sustained event-level loss of at least 5% of peak, even when every individual decrement is much smaller. It requires a local increase in unloading rate relative to recent background and persistent subsequent load loss. A load/strain shape check distinguishes sharp collapse from faster continued extension during progressive failure: acceleration in time alone is insufficient. Select the leading edge of a supported rapid fall, with **Detected** status. This is algorithmic detection, separate from the adjacent-reading check and not confirmation of standards compliance. It prevents highly sampled sudden failures from automatically falling through to the terminal point.
4. **No supported sudden event:** use the measurement immediately before the first post-peak load below `0.10 Fmax`. This is 10% of peak **remaining**, not a 10% loss. An unresolved supported sudden-drop candidate makes this selection review-flagged.
5. **Progressive unloading but export ends above 10%:** a terminal estimate is permitted when load ends at or below 50% of the original test peak, the preceding eight increments show continuing loss above noise within the final uninterrupted section, and no increment in that terminal window recovers more than the greater of 2% of peak or twelve noise units. Use the final recorded measurement, with **Estimated** status and a review warning. Earlier gaps do not automatically disqualify an otherwise supported final section. This does not establish actual separation or standards confirmation. Ordinary rising curves, plateaux and sections ending at a gap do not qualify.
6. **No supported evidence:** automatic EL remains **Not detected**. There is no unconditional final-reading fallback. A missing strain/stress value at the selected row is not replaced by a neighbouring reading. Review the full curve or apply a manual EL override.

**Application safeguards (not additional standards clauses):**

- Split at missing load rows and time intervals exceeding ten times the median interval when a complete increasing time channel exists. Continue searching subsequent uninterrupted sections chronologically, retaining the original test maximum for every load threshold. Restart rate and strain baselines in each section; never compare drop increments, event windows or confirmation across a gap. A gap before a clearly recorded fracture does not itself trigger review. Load loss across a gap of at least the greater of 5% of the test peak or twelve noise units flags a later endpoint for review, not as evidence of a detected drop. If readings resume already below 10% of peak, the missing crossing remains unresolved rather than selecting a point in the unloaded tail. An endpoint at the first reading after a gap lacks a preceding local baseline and requires review. Only the final section can supply a terminal estimate. Original row numbers and the selected section are preserved in Audit. Without a complete increasing time channel, use original row order and record that limitation.
- Estimate normalized load noise from contiguous three-reading contrasts. Each contrast removes a linear trend in acquisition time and is divided by the square root of the squared coefficient sum, following the arbitrary-sampling formulation of [Czesla, Molle and Schmitt (2018)](https://doi.org/10.1051/0004-6361/201730618). With equal time spacing this reduces to `1.482602 × MAD(second differences) / sqrt(6)`: the first factor calibrates MAD for Gaussian noise, and the second removes variance amplification by coefficients `(1, -2, 1)`. Without a complete increasing time channel, the same calculation uses original row spacing. It assumes locally linear signal and independent, constant-variance errors; correlated, quantized or curved signals can bias the scale. At least five usable contrasts are required as an availability guard, not a precision guarantee. With fewer, the exported estimate is unavailable and any selected automatic endpoint requires review; absolute loss safeguards remain active. Failure detail and Audit record the estimate, basis and contrast count. The single-reading sudden decrement must meet all minimums in rule 1, including twelve noise units when available. No force values are changed by this check.
- Search sudden-drop candidates only through the first below-10% crossing, excluding fluctuations in the unloaded tail. Reject a candidate if the signal recovers more than half its decrement before the first below-2% reading (allowing three noise units). Without confirmation, check recovery through the end of the continuous segment.
- Among qualifying confirmed candidates, select the **largest consecutive loss**, preferring the later candidate on an exact tie. There is no backward onset refinement or strain setback. A preceding change of zero still requires the 5%-of-peak and noise minimums; its ratio is undefined and noted in Audit.
- The multi-reading heuristic compares load/time rates (or rates per original row when time is unavailable). A leading edge must exceed six times the median absolute rate of the preceding eight increments, plus a noise allowance. Consecutive qualifying increments count as one edge. Geometrically growing windows (bounded by 512 readings and approximately 2% of the continuous record, with a four-reading minimum when available) establish sustained event loss and contrast with preceding unloading. Three recovered readings reject a transient excursion. The largest supported persistent event wins. The leading edge is **not** required to reach a percentage of the later maximum rate: an accelerating collapse can start much more slowly. Within an accelerating lead-in, a further rate jump exceeding six times the immediately preceding rate magnitude (plus noise allowance and the rolling-background check) identifies a sharper transition. Select the first increment of the final consecutive jump cluster before the maximum unloading rate; otherwise retain the initial edge. There is no arbitrary backwards strain setback. The window, event-level loss, rate basis and selected-edge/background rates are recorded in Audit. These are heuristic safeguards, not ISO thresholds or a guarantee of sampling independence.
- Recovery above 10% of peak after the crossing is flagged. A selected strain below peak-load strain or unusable strain/stress makes the endpoint unavailable.
- For the multi-reading heuristic, compare force loss per additional strain across the candidate event with the preceding eight-increment baseline. The event uses original strain at the onset and the largest subsequent strain through the event window; the baseline uses net advancing strain and the magnitude of net load change, floored by six noise units. Require an event-to-background ratio greater than six. A force fall with negligible or negative additional strain passes this shape check. A finite advancing baseline is required for corroboration; absent one, retain the load-based candidate with a review warning. This safeguard rejects rapid load/time changes caused by continued ductile extension alongside the separate adjacent-reading rule. It uses no fitted elastic modulus, strain smoothing, or user-assigned brittle/ductile category. The shape-check result and contrast are retained in Audit and inspector details.

These documented numerical rules are workbench policy, **not a declaration of ASTM or ISO compliance**. The current licensed ASTM clause wording and ISO attribution of the five-times rule have not been verified. The legacy Audit field named ISO-style confirmation means only that a below-2% reading was observed; it is not certification. Sampling, quantisation, tracking errors and machine unloading can affect the result. Audit preserves criterion, ISO-style confirmation flag, review reason, original row/time, 10% and 2% rows, decrement evidence, noise floor and thresholds. Clear detected collapses are not review-flagged solely for lacking a recorded 2% confirmation. **Estimated** terminal endpoints remain available for EL, toughness, tensile curves and reconstruction, while their review flags persist; they are not automatically excluded. Selection is independent of Instron EL and precedes gauge reconstruction. The legacy `fracture_slope_fraction` setting is retained but unused.

References: [ASTM E8/E8M-25](https://store.astm.org/e0008_e0008m-25.html) and [ISO 6892-1:2019](https://www.iso.org/standard/78322.html).

In the landmark calculation, the post-UTS shape uses the selected curve prefix through its endpoint, without an additional fixed strain setback. The final shape stress is taken at that same endpoint; any later unloading readings are outside the selected prefix. The existing Audit fields **Pre-break source strain** and **Pre-break stress** now report that endpoint's strain and stress. When gauge reconstruction is enabled, the selected endpoint and post-peak strains use the reconstructed gauge. With no supported endpoint, **Not detected** leaves EL/toughness and reconstruction unavailable. Specimens are not automatically excluded. YS, UTS, uniform elongation and both WH methods remain available when their own pre-peak requirements are satisfied; landmark WH needs no fracture endpoint.

### Calculation inspector

Expand **Specimen properties**, open **Specimens**, and click a specimen name. The **Calculation inspector** tab shows the exact prepared curve and elastic-fit points used by the shared property calculation. You can also choose a specimen directly in that tab, or use **Previous / Next** to follow the current table's filtered/sorted order. Excluded specimens can be inspected without re-including them; hard-ignored files cannot.

#### Manual failure elongation

Open **Adjust failure elongation · preview before applying**, then tick **Edit failure EL**. The inspector switches to **Failure detail**. Enter **Failure EL (%)**, click the measured curve, or select the original **Measurement row**. The numeric entry snaps to a finite recorded post-peak point; it does not extrapolate or invent a stress value. Repeated/reversing strain can have several matching rows, so check the displayed row and stress and use the row selector or curve click to distinguish them. Editing fit and EL are separate previews; only one is active at a time.

**Failure detail** sits beside **Yield detail** and **Full curve**. It zooms to the measured tail and the available Calc, automatic and Instron EL positions, with nearby necking context and local stress limits. With reconstruction overlaid, its endpoint is included too. **Reset zoom** returns to the chosen view. These view controls do not change endpoint selection or calculations.

The purple × previews the manual endpoint, and a grey open circle retains the automatic endpoint when available. Enter a reason and click **Apply EL override · all analyses**. **Cancel EL preview** discards unsaved edits. **Restore automatic EL** removes the override. Input is measured engineering strain, not reconstructed strain. The saved endpoint trims the raw acquisition prefix; Calc EL, specimen toughness, representative/average tensile curves, strength–EL plots and gauge reconstruction all use it. Pre-peak YS, UTS, uniform elongation and WH are unchanged. Click **Update plots** after saving; existing previews are invalidated rather than silently exported with old settings.

Overrides are specimen-wide and persist in the personal project JSON, independently of analysis selection. **EL selection** in Specimens (and Excel) shows Manual, Automatic or an override problem. Audit retains automatic EL, selected row, reason and timestamp; exported policy/history retains the original automatic snapshot and source fingerprint. Changing the source file makes its override stale: it is not applied, automatic selection resumes, and the specimen is flagged for review. Original CSV and Instron results are never overwritten. Manual selection resolves the automatic endpoint warning but does not suppress unrelated checks.

**Yield detail** zooms to the elastic fit and 0.2% offset crossing. **Full curve** shows the original measurement in acquisition order, UTS/uniform elongation and a purple cross at the selected endpoint. Its selected criterion appears in **Fracture detection details**, not publication legends. Missing selection is stated explicitly. Fit markers remain the points actually used by the yield calculation; the reconstruction overlay ends at the corresponding transformed endpoint. Drag to zoom; **Reset zoom** returns to the chosen view. The elastic and offset lines use the specimen-specific fit, not the WH modulus. An unresolved yield shows its reason instead of inventing a marker.

**Show on plot** is a grouped checkbox legend below the plot, outside the axis-label area: **Curves**, **Yield & fit**, **Peak**, **Fracture** and **Diagnostics**. Fit lines/points default to visible in Yield detail and hidden in Full curve. Maximum retained strain, the fracture vertical guide and the Instron YS reference line are optional diagnostic layers. **Reset shown items** restores the current view's defaults. Visibility choices are remembered separately for each view during the session and never change calculations. Manual-fit edit handles remain visible while editing.

Calculated and available matched Instron properties are listed side by side. EL has a separate **Elongation sources** table rather than a calculated-minus-Instron comparison of different endpoint definitions. **Instron EL** is a magenta hollow diamond: its strain is imported from the summary and its stress is interpolated from the measured CSV curve, not an Instron fracture-stress result. If its strain lies just outside the CSV range within printed-digit rounding tolerance, the marker is snapped to that boundary. The original imported value remains in tables and hover, with the display adjustment explained. Tolerance is half the last printed summary unit, plus half the original CSV maximum-strain unit when applicable, and a tiny floating-point allowance; unavailable precision is not guessed. Larger discrepancies remain flagged without extrapolation. This changes neither calculations nor matching. UTS and maximum force share one marker when their coordinates agree; otherwise the original maximum-force point is a separate red open triangle under Diagnostics. It marks the reconstruction breakpoint, not fracture. Compare the Instron diamond against the purple Calc EL marker: the latter is selected independently of the reported Instron result. **Instron YS** has a magenta hollow diamond at the first ascending pre-UTS CSV crossing of the reported stress. Its strain is CSV-interpolated, not an Instron yield-strain result. Its horizontal stress reference is available under Diagnostics and shown by default if no crossing is available. Fit fractions, selected-point count, R², intercept, crossing bracket, source identity and preparation details are available below the plot. The inspector does not use WH filters or the WH modulus.

**EL source for plots** uses **Calc** or **Reconstruct** in the specimen table and Excel export. Detailed endpoint provenance remains in the audit data.

**Labels and colours** opens a popup from the illustrated button beside **Group order** below the sample selector, or the compact shortcut beside the plot layout controls. Both open the same settings. Labels and group colours appear throughout the data views as well as the plots; original group IDs remain visible below custom labels.

Changing the selected specimen or zoom does not change calculations. No specimen plot is generated until selected, and inspecting or adjusting a preview writes nothing to the output folder.

### Fit warnings and specimen overrides

Acquisition-order strain reversals and the expected decrease in reconstructed EL when the target gauge exceeds AVE spacing are **notes**, not review warnings. They do not add entries to Checks or increase the review count. Find them under the inspector's **Source and preparation details** and **Gauge reconstruction**, respectively; they remain in the Audit export. Failed reconstruction, missing endpoints and other calculation/import failures still require review.

The **R² warning threshold** box beside the review warnings, above the collapsible **Specimen properties** section, is editable and saved for all analyses (default **0.98**). Enter a value and press Enter or leave the field to save. Fits below this threshold are flagged; it does not change the fit or specimen inclusion. The banner includes all specimens with **Checks** messages or fit warnings in the selected groups, including excluded specimens: low-R²/unresolved fits, stale overrides, missing fracture EL, gauge-reconstruction issues and Instron checks. **Review specimens** opens the inspector filtered to these specimens. Turn off **Only specimens needing review** to return to the full table. These are review flags, not automatic exclusions; a high R² or a detected endpoint does not by itself confirm a correct result.

In the inspector, expand **Adjust elastic fit · preview before applying**:

- **Manual range:** choose **Set start** or **Set end**, then click a measured point to fill that strain field. You can also type bounds or drag the purple range borders. Bounds snap to measured points; a least-squares line is fitted to all prepared points between them. At least five points are required, strictly before UTS.
- **Manual line:** choose **Set start** or **Set end**, then click a measured point to fill both its strain and stress coordinates. You can also type coordinates or drag the purple line endpoints. This sets slope and intercept directly. R² describes residual agreement with measured points between the endpoints, not a least-squares fit; it can be negative. A positive slope and a resolved 0.2% offset yield intersection are required.
- Inspect the resulting yield, modulus, R² and offset-line intersection against the measured curve and automatic baseline. Enter a reason, then select **Apply override · all analyses**. Until then, these are unsaved previews. **Cancel preview** discards edits; **Restore automatic fit** removes the saved override.

Entering either YS manual mode opens **Yield detail** and arms **Set start**. After choosing a start point the picker advances to **Set end**; after choosing the end it returns to **Not picking**. Re-arm either button to change that endpoint. Plot clicks outside manual editing never change a fit, and no click saves an override.

Overrides belong to specimens, not analyses. Tables show **Fit method**; stale overrides and low-R²/unresolved fits appear in the single **Checks** column. The inspector/export retain full override status and provenance. Applying/restoring an override updates tables and invalidates cached plots; select **Update plots** before exporting. The shared yield calculation is used by summary/scatter plots and landmark curves, including landmark-derived work hardening. Measured UTS, elongation, toughness and the separately configured WH modulus are not changed by an elastic-fit override.

The ignored personal project JSON stores the specimen identity, raw-file fingerprint, bounds/endpoints, reason, timestamp, original automatic results and apply/restore history. Exported checks include the active definition and original automatic snapshot; export settings include relevant history. If a CSV's contents change, its override is flagged as stale and not applied: the automatic calculation is used until reviewed. Moving the data directory preserves relative identities; renaming a specimen transfers its override only after a verified move is explicitly approved. Nothing edits the source CSVs.

### Instron summaries: CSV, PDF fallback and missing summaries

**Unverified assignments are inspection-only.** Both the name/export-row match
and original-CSV UTS agreement must pass before summary values can supply
reference statistics, gauge reconstruction or automatic Location. Candidate
values and comparison evidence remain in Audit. Correct the source identity and
reload; UTS-compatible suggestions never reassign a specimen automatically.
Raw CSV calculations remain available when a reference is unverified.

Identical file contents, repeated export row names (including `_N_1` copies), or
multiple curves claiming the same summary row are marked as duplicate candidates.
While more than one candidate is included, none contributes to statistics or
plots. Keep the intended copy with the existing **Data use** controls by excluding
the others. No files are removed. Duplicate review follows global inclusion and
any explicit analysis exceptions; leaving one candidate resolves it.

The tables distinguish **tests found**, **curves loaded**, duplicate candidates
and **imports needing attention**. Tests found counts recognised raw records,
deduplicating explicit export-row identities; it is not a count of successful
fits or a certification of how many physical tests occurred. A failed import
remains listed with its filename and reason, even if every file in a group fails.
Exported **Import counts** and **Import issues** preserve this information.

**Specimens** exports all available values in one sheet. Amber cells contain
measurements excluded from **Summary**; missing values stay blank. **Data use**
and **Excluded properties** also explain the policy without relying on colour.
**Exclude from shape** does not shade eligible measurements. Use **Summary**
for eligible means, sample SDs and counts: Excel averages ignore cell colour.

Automatic Location records its operator label and trailing numeric token in
Audit. Suspected treatment/date/repeat tokens and locations above the declared
specimen count generate soft notices. Build-wide numbering is allowed; no
location is rejected for exceeding the count. An explicit Location overrides the
inference. Unloaded/unverified labels do not supply automatic plotting locations.

Place group summaries in the corresponding `<chosen data folder>/<group>/` folder. Embedded summary tables in specimen CSVs are supported too. CSV summaries take priority; where no relevant CSV summary exists, the workbench reads numbered text tables from PDF reports. A present CSV with missing/conflicting values or an unmatched row remains flagged rather than being silently replaced with PDF data. Summary rows are never treated as raw curve points.

PDF reports normally retain names such as `dataset.is_tens.pdf`, `dataset.id_tens.pdf` or `dataset.pdf`. Keep the raw exports in their original export folder. The reader joins split column panels and pages by their printed specimen row number, imports only recognised headings and units, and preserves printed precision for UTS verification. It does not read values from graph images or scanned pages. Unsupported, unreadable and conflicting reports are flagged while raw curves and Calc values remain available. The inspector and Audit identify the PDF source, pages and file hash. PDF parsing is cached until **Reload data**.

If no summary CSV or PDF exists, the tables show **No Instron summary CSV or PDF**. Calc properties and plots use the raw stress–strain CSVs as usual; Instron columns stay unavailable. Specimen filenames provide display names, but their export-row suffix is not assumed to be the physical specimen location. No name/UTS mismatch is invented merely because the summary is absent. Actual curve/fit/EL issues remain flagged. Gauge reconstruction still requires a valid measured gauge length from a matched summary; disable reconstruction when that metadata is unavailable. Use **Reload data** after adding a summary. A summary PDF on its own cannot supply the measured curve.

Candidate matching uses an embedded specimen summary, the Instron export dataset and row number, or an exact specimen label. It then independently verifies the name/row association and original recorded data. Numeric similarity never selects or reassigns a specimen. Dataset summaries normally retain their original filename (`dataset.csv`, `dataset_1.csv` or `dataset_1_1.csv`) and raw exports remain inside `dataset.is_tens_Exports/`. Unknown identities are flagged even if data values happen to agree.

**“Dataset + Instron row number”** uses the dataset name from the immediate export
folder (`<dataset>.is_tens_Exports` or `<dataset>.id_tens_Exports`) and the specimen
number from `<dataset>_<number>.csv` or `<dataset>_<number>_1.csv`. It searches the
same sample-group folder for summaries named after that dataset, optionally with
one or two numeric suffixes, and selects the row whose first column contains
that specimen number. This is the printed Instron specimen ID, not a physical
CSV/Excel line number, the specimen’s text label or a raw time-series row.
For example, `B11.is_tens_Exports/B11_3.csv` matches specimen `3` in a summary
such as `B11.csv`, `B11_1.csv` or `B11_1_1.csv`. Preserve these export names and
the immediate export folder if relying on this matching method.

An embedded summary in the raw CSV takes priority: a single summary row is used
directly, or a multi-row summary is selected using the export specimen number.
Without an embedded summary, if dataset/number matching finds no candidates,
the fallback is an exact, case-insensitive match between the raw filename stem
and the summary’s **Specimen text input**. It does not use fuzzy names, list
order or test-property similarity. PDF fallback uses these same identity rules.
Multiple candidate summaries are
compared field by field; conflicting fields remain blank rather than choosing
the newest file or the closest result. Renamed or mixed datasets can break this
name-based identity convention; numerical agreement does not prove identity.

**Verification** compares the summary UTS with the maximum finite engineering stress in the untouched CSV acquisition, including rows removed from the plotting grid. No elastic fit, smoothing, average curve or gauge reconstruction is used. **EL is not used for matching or numerical identity verification.** Instron's strain-at-break and a CSV endpoint need not be the same quantity; an EL difference does not trigger a matching failure.

UTS allows half the least significant printed digit from the raw CSV and the chosen summary, after unit conversion, plus `1e-9 × max(1, |raw|, |summary|)` for floating-point arithmetic. Trailing zeros and scientific notation are preserved when reading precision. Missing/conflicting source values, unverified/ambiguous names, conflicting labels, UTS mismatches and Instron X flags remain in the single **Checks** column. No pass messages or separate pass/fail columns are shown. Exact UTS comparison values and tolerance are available under **Original CSV ↔ Instron verification values** in the inspector and in Audit. The former EL tolerance is no longer used.

Flagging does not automatically exclude a specimen, replace its data, select a different summary or suppress available candidate values. Review flagged rows before relying on their Instron comparisons or dimensions; use the inclusion controls if you decide to exclude them. Calculated YS differences are not used to establish identity.

Each specimen now shows its actual **CSV filename** and **Assigned Instron row** beneath the displayed operator label. Click the filename to reveal/copy its full path. For a UTS mismatch, **Checks** also lists any UTS-compatible summary rows from the same named export dataset, including their operator labels, UTS and summary filenames. Every candidate must meet the existing printed-precision tolerance; conflicting summary revisions are not suggested. Multiple candidates stay visible rather than choosing one. These are file-review hints, not proof of identity: no file is renamed, no summary is reassigned, and EL is not used. CSV filename and assigned row are also included in the specimen Excel sheet. After correcting filenames yourself, use **Reload data** and review any saved overrides/exclusions affected by changed file identities.

Conflicting values across summary revisions are left unavailable and flagged. An X-marked Instron row is identified but does not automatically exclude that specimen from this workbench. **Any `!` in a CSV/PDF filename or folder name inside the data tree is a hard ignore**, including nested folders and Instron summaries. Such files are not loaded, shown in the selector, or exported, and Include cannot override that rule. Remove the marker and reload data if you want to manage that specimen through checkboxes instead.

## Gauge-length reconstruction

Expand **Gauge reconstruction · per sample group**. Each selected group has a
row with a **Target (mm)** field and **Reconstruct** checkbox. Enter a positive
target, then tick the checkbox to apply it. Changes save automatically; press
Enter or leave a target field to commit its value. Each group can have a different target
or remain measured within the same analysis. These settings are saved with that
analysis; each specimen still uses its own initial AVE dot spacing from **Strain 1
gauge length** in the matched Instron summary, never a group-average spacing.
New groups default to off with an unset target (0). Existing analysis-wide choices
are migrated to that analysis's existing groups. Tables, the calculation log and
exports identify each group's active basis and target. Plot legends keep only
the configured group names and sample counts, without gauge-estimation suffixes.

To inspect before applying, save a target with reconstruction switched off.
Open a specimen's **Calculation inspector** and enable **Overlay measured /
reconstructed**. The measured curve is solid and the reconstructed curve dashed;
Full curve/Reset zoom includes both. The comparison shows measured and reconstructed
elongation/toughness, both lengths, the ratio and model notes. The original
force-peak row/time is retained under the collapsed **Source and preparation details**.
This toggle changes the display only, not the group's
calculation basis or any elastic-fit override.

Immediately below the derived-model notice, **Gauge reconstruction:
formula and assumptions** is open by default. It contains the pre-/post-peak equations,
variable definitions, a worked example and the localisation, endpoint and toughness
limitations. The same help is available beside the group reconstruction controls.
It is not printed on plots. With all strains expressed in percent,
`ΔL_post = L_dots × (EL_measured − EL_at_peak) / 100` in mm, and
`EL_estimated = EL_at_peak + (L_dots / L_target) × (EL_measured − EL_at_peak)`.

At/before maximum force, engineering strain is unchanged. After maximum force,
the derived strain is `strain_at_peak + (AVE_spacing / target) *
(measured_strain - strain_at_peak)`. Stress is unchanged. Reconstruction is
performed per specimen before representative selection or averaging. Tensile
plots, failure-elongation statistics/scatter plots and integrated areas then
use the reconstructed curves. YS, UTS, modulus, uniform elongation and pre-peak
work-hardening plots remain measured and unchanged. Source CSVs are never edited.

Missing/conflicting gauge lengths or invalid endpoints require specimen review
before reconstructed plots can proceed. No specimen is automatically excluded
or silently replaced with its measured curve; inclusion checkboxes remain under
user control. Measured WH is unaffected. Tables retain measured and estimated values
separately; unavailable estimates are blank, never replaced with measured values.
Any finite positive target is permitted. A target longer than the measured dot
spacing applies the model as-is (a ratio below one reduces the post-peak
increment), with an explicit warning rather than exclusion. It assumes both
gauges capture the relevant localisation and cannot recover additional
post-peak extension outside the measured interval. Inspect gauge status,
ratio, original measurement row/time and strain at peak in Specimens. When no
force channel is supplied, maximum engineering stress is an explicitly recorded
proxy. The endpoint is the selected pre-drop, pre-10%-crossing, supported terminal estimate or manual measurement;
the landmark tensile shape uses that same endpoint.
Peak strain is read from the original acquisition, even if the plotting cleanup
dropped that row. Local ordering changes after reconstruction are handled by
re-sorting intact strain/stress pairs for interpolation, without clipping strain
or inventing a replacement peak. Counts and notes remain in the specimen audit.

These are derived gauge-length estimates, not standards-compliant measured
elongations. They assign the measured post-peak extension to a neck-centred
target gauge, without resolving continued deformation or unloading elsewhere.
Derived toughness is the area of that reconstructed engineering
curve, not a newly measured gauge-independent property. Instron agreement checks
continue to compare measured calculations with measured Instron results.

### Publication plot annotations

Static figures, PNG exports and Plotly views omit explanatory footers and gauge
reconstruction notices. Landmark tensile plots retain only **○ Mean YS △ Mean
UTS × Mean failure elongation**; comparison plots show this key only when all
three marker types are displayed. Normal titles, axis labels, group legends and
sample counts are retained. Method descriptions, error-bar meanings and gauge
warnings remain in the calculation log, inspector and/or export metadata for
use in publication captions and methods sections.

## Consolidated Excel exports

**Export tables only** writes `{graph_name}_results.xlsx` with **Summary**, **Specimens**,
**Audit** and **Export info** sheets. Properties are available without selecting any plot.
The first two sheets use the same property definitions, ordering and analysis basis as
the on-screen tables. Summary mean, SD and n remain separate numeric columns; grouped
screen headers are flattened into unique Excel headers for filtering and plotting.
Specimens uses the same operator labels and inclusion scope, with a stable Specimen ID
at the end to join audit records. The four source-specific EL columns match the UI;
Reconstructed EL cells stay blank for disabled groups or unavailable results.
Source paths/hashes, original CSV–Instron differences, fit overrides, dimensions and gauge
endpoint metadata are retained on Audit rather than mixed into the main property sheets.
The old duplicate Instron comparison sheet is no longer exported. Export info records
the endpoint-source definitions, UTS-only identity check and reconstruction assumptions.

**Export plot set**, with Excel tables enabled, additionally writes
`{graph_name}_curves.xlsx` when curve plots are present. Only the exported plot
methods are included. Each group/specimen has adjacent strain/stress (or plastic
strain/WH-rate) columns with its own coordinates; shorter curves end in blanks.
Pointwise projected stress is separate from measured mean stress. With/without
individuals views share one copy of each average. Comparison plots include both
methods; scatter plots reuse the results workbook. Curve checks retain coverage,
area comparisons and landmark error-bar values. Different numerical curve
variants are distinguished, with their view settings in Export info.

Workbooks are written in one pass with shared formatting. All curve datapoints
are retained; empty padding is left blank rather than stored as formatted cells.

Numeric cells retain full precision and display two decimals, except elastic-fit R², its threshold and fit/yield strain details, which display five. Counts are
integers. Historical exports are not rewritten. Restart the running app to load
code changes before creating a new export.

## Strength versus elongation plots

Select **0.2% YS vs elongation** and/or **UTS vs elongation** under Plot views for any analysis definition. Both use the current analysis EL on the x-axis and strength in MPa on the y-axis. EL uses the selected CSV endpoint, or its gauge reconstruction—not Instron's break result, uniform elongation or a post-fracture gauge-length measurement.

Diamonds show group means of calculated per-specimen properties. **Show individual specimens** adds faint circles for the individual specimens; the paired with/without-individuals option works too. Optional horizontal and vertical **±1 sample SD** bars show scatter in EL and strength, not confidence intervals. Each axis requires at least two eligible values for its SD bar; one eligible value still supplies that coordinate of the mean point. Groups are not joined by lines or fitted to a trend.

Under each plot's **Settings → Group means**, choose:

- **All eligible values per property** (default): strength uses all eligible strength values and EL uses all eligible EL values, matching the summary means. Each axis uses its own sample SD. The legend shows one n when the counts match, or separate strength and EL counts when they differ. Equal counts do not necessarily mean the same specimens supply both properties. The group marker need not be the centre of the individual dots. It can exist without any paired dots if each property has eligible data; if either property is entirely unavailable, no group marker is drawn.
- **Paired specimens only**: both means and SDs use the same specimens with valid strength and EL. The legend's n is the paired count. This places the group mean at the centre of the eligible individual dots; it can differ from summary means when values are excluded or unavailable.

Individual dots always require both properties. An unresolved YS therefore prevents that specimen's YS–EL dot, but independent averaging can still use its valid EL; UTS–EL remains eligible when both values exist. These views use the same specimen-property calculations and Include/data-use selections as the tables, independently of landmark fitting, WH filters and the WH elastic modulus. They show **Calc** (or **Reconstruct** for EL), not Instron summary values. YS–EL and UTS–EL save their choices independently within each analysis definition. New analyses and older analyses without a saved choice use all eligible values per property; explicit saved choices are preserved. Changing this setting does not change summary tables, landmark anchors or specimen exclusions.

Each view has its own title and independent x/y limits under Settings. The with/without-individuals versions of a given scatter plot always share automatic limits based on the included paired dots, selected group means and any displayed SD bars; manual limits override these for both versions. Colours and group legend labels follow the analysis's overrides. Static and Plotly views show the same values. Individual hover labels use matched operator names, or CSV stems when unavailable, not long folder paths or arbitrary curve numbers. Full source identity remains in the tables. Exports are numbered `08_ys_vs_el` and `09_uts_vs_el`, with adjacent `with_individuals` / `without_individuals` filenames. Export settings and calculation logs retain the averaging choice and its counts. Existing saved analyses gain these options without changing their current selected plots.

## YS, UTS and elongation by sample & by custom variable

Select **YS, UTS and elongation by sample & by custom variable** under Plot views. Choose sample names or a saved numeric variable for the x-axis in Settings. **0.2% YS** and **UTS** use the left strength axis, and failure **EL** uses the right percentage axis when strength is also shown. The connecting lines are visual guides, not fitted trends. Each property uses its own available included specimens, so an unresolved YS does not discard a valid UTS or EL. Missing values leave a gap. EL follows each group's Calc/Reconstruct setting, including manual endpoint overrides.

Set the left-to-right sample order using the shared **Sample group order** panel directly below the sample selector. This is the same order used by tables and group legends; there is no separate ordering control for this plot. Open the plot's **Settings** for **Connecting lines**: **Straight / solid**, **Dash**, **Dot** or **None · markers only**, applied equally to YS, UTS and EL. Selecting None retains the mean markers and any enabled SD bars. Settings also provide independent left/right axis limits, a title, property colours, and optional ±1 sample SD bars. A single specimen has no SD bar.

Under **X-axis labels · this plot only**, enter a short label beside each selected group (for example, `0% CO₂`). A blank entry uses the usual group display name. Explicit line breaks are supported, and labels are wrapped to fit the available category spacing without truncation. Static exports use measured text widths; Plotly rewraps labels when resized or enlarged and reserves space above the legend. These labels are saved per analysis, survive deselection/reselection, and do not rename groups, files, tables or other plots. Plotly hover retains full group identification.

**Show individual specimens** adds faint, unconnected points; Plotly hover identifies specimens and reports the mean's n. Both display modes and with/without-individuals variants use the same values and axis limits. Colours identify properties here, not sample groups. Exported plots use `10_properties_by_group_with_individuals` / `without_individuals`. The existing results workbook supplies the underlying properties and mean/SD/n; no average tensile curves are fitted or exported for this view.

## Group order

Directly below the sample group selector, expand **Sample group order · tables and plots**:
select a group and click **Move up / Move down**. Top to bottom is the order
used in group legends, the Summary and Specimens tables when **Sort: Group**
is selected, the Calc–Instron comparison plots/SD tables and Excel table rows.
It also sets the left-to-right x-axis order on the YS/UTS/EL-by-sample plot.
For example, move a baseline from another folder above the concentration series.
The list shows folder identities so similarly named groups remain distinguishable;
plot labels and colour assignments are unchanged.

The order saves automatically per analysis, survives deselection/reselection and
approved folder moves, and appends newly selected groups. There is only one
order: the shared order. With none saved, groups start in alphabetical folder
order. The old triple-plot setting is ignored and removed on saving; it is not
used as a fallback. Other table sorts take precedence;
**Descending** reverses the saved group order. Table filters/sorts do not change
the export order. Click **Update plots** to apply changes when live preview is off.
Both static and Plotly plots, with and without individuals, follow this order.
The **YS, UTS and elongation by sample & by custom variable** legend still identifies properties
(YS, UTS, EL), not groups, so its property order does not change.

## Per-analysis colours

Click **Labels and colours** beside **Group order** or in the plot layout toolbar, then choose a **Palette**.
The swatches update immediately. All 16 palettes have at least ten colours, including:

- **Retro Pop · reference colours**: the original pink, grey, olive-lime
  and cyan combination; **Retro Pop · vivid** adds stronger, contrasting accents.
- **Citrus & Ink**, **Orchid & Teal**, **Jewel**, **Candy** and **Mineral** for more
  unconventional, saturated combinations.
- **Pastel · Coastal**, **Pastel · Orchard** and **Pastel · Berry**: stronger
  saturation and broader hue separation than the original soft pastel versions.
- **Muted**, **Vivid**, **Earth**, **Ocean**, **Greyscale**, and unchanged **Classic**.

The choice saves automatically per analysis and updates the data views immediately. Coloured markers identify groups in the selector, Summary, selectable Summary, Specimens, curve review, yield review and calculation inspector. Numerical values and copied/exported group IDs are unchanged. All selected groups appear in one scrollable list, in **Group order**. Edit labels and colours directly and click **Apply changes** once to save the edited rows together. Editing a colour creates a custom override; the undo button beside it restores the palette colour. Clear a label to restore its default. **Discard edits** restores the saved values. Pending edits survive closing the popup, reordering groups and switching analyses during this session; they are not saved until applied. Close with **Done**, Escape or the backdrop. Click **Update plots** to apply changes to plots when
live preview is off. Existing analyses start with Classic. The custom themes have
been strengthened in place, retaining their saved palette IDs; individual colour
overrides and the Classic palette are unchanged.

Palette colours apply consistently to group-coloured tensile, work-hardening and
strength–EL plots, static and Plotly views, exports, and the summary comparison
plots. Only groups selected in this analysis use a colour. Removing a group frees
its automatic colour for the next group, while retained groups keep their colours
where possible. New groups use free colours in palette order; reordering the
table or legend does not recolour them. Assignments are saved with the analysis.
Unselected groups elsewhere in the data folder do not consume colours.

Colours repeat only when the selected groups outnumber the palette. If you then
remove groups, avoidable repeats are reassigned to free colours. Existing palette
colours remain first in each expanded palette. Analyses saved before automatic
assignments were stored receive colours from their own selected groups on first
use; manual colour overrides are preserved.

To fix a particular group's colour, select the group, tick **Override colour for
this analysis**, choose a colour and click **Apply group overrides**. Overrides take
priority over any palette. Untick it and apply to restore that palette's automatic
colour. Different analysis definitions can use different colours for the same group.
The dual-axis property plot keeps its own YS/UTS/EL colours under Settings, and the
calculation inspector retains its fixed diagnostic colours. Pastel and greyscale
themes may need additional markers or line styles to distinguish similar colours
in print; no palette is a guarantee of accessibility.

## Advanced notebook mode

The normal web app uses the **Tensile Workbench** browser-tab title and its own
tensile-curve favicon, served locally from the bundled `web/` assets. Restart
the launcher after an update; refresh the browser tab if it retains an old icon.

The normal Launch files open the web app. For the original JupyterLab editor, run `launch_workbench.py --notebook` with the workbench environment's Python, then use **Run > Run All Cells**. This remains optional; both interfaces share calculations and saved definitions. Avoid simultaneous editing sessions for the same project.

## History and the original installation

The original OneDrive installation was copied, not moved or edited. The `v18-baseline` Git tag preserves the imported software. No research plots or existing output tables are regenerated during installation or upgrade.
