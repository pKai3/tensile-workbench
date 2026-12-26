# Tensile Workbench

Analyse tensile-test CSV exports in a local browser app. Compare sample groups, review individual specimens, produce publication plots and export results to Excel. **No Jupyter or programming knowledge is needed for normal use.**

The workbench includes stress–strain curves, work-hardening plots, strength–elongation comparisons, specimen statistics and comparisons with available Instron summaries. Three small synthetic datasets let you try it before adding your own data.

Use **Analysis** for plots and specimen review. Each saved analysis contains its selected sample groups, settings, plots and tables. **Saved specimen overrides** lists manual fits, failure endpoints and data-use/exclusion settings across all your specimens and saved analyses. Tick rows to disable, re-enable or remove settings; you do not need to select those groups in the current analysis.

The [implementation plan](IMPLEMENTATION_PLAN.md) records agreed development decisions, current work and completed changes.

## 1. Install and launch

You need **standard Python 3.14, 64-bit**, a browser, and internet access during setup. Setup scripts support Windows x86-64 and macOS (Apple Silicon or Intel). **If Python is missing, setup offers to download and open the official installer**, then continues after you finish its screens. Manual installation is also supported; see [SETUP.md](SETUP.md#first-use).

1. Download the **Tensile-Workbench-x.y.z.zip** asset from the [latest release](https://github.com/pKai3/tensile-workbench/releases/latest) and **extract it completely**, or clone the repository. Put the application in a writable folder.
2. Double-click the installation file for your system below and wait for it to finish.
3. Open **Tensile Workbench** to start the app in your browser.

| System | First installation | Open the app afterwards |
|---|---|---|
| Windows | [Install Tensile Workbench - Windows.bat](<Install Tensile Workbench - Windows.bat>) | **Tensile Workbench** on the desktop or Start menu |
| macOS | [Install Tensile Workbench - macOS.command](<Install Tensile Workbench - macOS.command>) | **Tensile Workbench.app** in your user Applications folder; or [Launch Tensile Workbench - macOS.command](<Launch Tensile Workbench - macOS.command>) |

Setup creates or reuses a separate local Python environment outside the code and data folders. It installs dependencies but does not analyse data. Launch reuses that environment and does not install packages.

**Upgrading from Python 3.13:** rerun the installation file above and accept the Python 3.14 installer if offered. Setup creates a separate `py314/venv` environment and preserves the old one. Saved analyses, overrides and folder preferences stay in the code folder. Restart the app after setup; Windows shortcuts must be refreshed by the app installer. See [upgrade instructions](SETUP.md#existing-installations-and-updates).

**Windows desktop app:** the installer sets up the environment and adds shortcuts for your user account. The app stays open with **Start/Stop**, **Open Workbench** and **View log** (live updates and copying). Keep it open or minimised while working; closing the control window asks to stop its server and calculations. Daily use opens no terminal. Python must include **Tcl/Tk**, as provided by the full Python.org installer. You can also use [Launch Tensile Workbench - Windows.bat](<Launch Tensile Workbench - Windows.bat>). The app uses the code folder in place; rerun the installer if you move it.

**Mac Dock app:** on macOS 13 or newer, the installer prepares Python and its packages and builds the native launcher in **~/Applications/Tensile Workbench.app**. This requires Apple's Command Line Tools (or Xcode); the installer explains how to add them if needed. Drag the app to your Dock. It stays open, runs the server without Terminal, and offers **Open Workbench**, **Start/Stop** and **View log** (live updates and copying). Closing its window leaves the server running; **Quit** stops the server it started. The source-folder **Launch Tensile Workbench - macOS.command** opens this same app.

There is one installer and one app-launch file per system. Install once, open the app for daily work, and use **Check for updates** in its control window for updates. The console workflow is under `tools` for troubleshooting; see [advanced console use](SETUP.md#advanced-console-use). If the browser does not open, use **Open Workbench** in the desktop app.

See [SETUP.md](SETUP.md) for detailed installation, environment locations and troubleshooting.

### Update from the app

New updater releases are published automatically after the release checks pass.
The Windows control window and Mac Dock app check for published updates in the
background. Click **Check for updates** to read the release notes, then
**Install update and restart**. Save pending edits first. The update downloads
and checks the new version before stopping the server and restarting the app.
Windows users do not need Git or a GitHub account.

Saved analyses, specimen overrides, custom variables, folder preferences, data
and output remain in place. Updates retain the previous code and a settings
snapshot. Dependency changes use a separate Python environment, so the working
one remains available. An installation failure restores the previous version;
an interrupted update offers recovery. A failed/offline update check does not
prevent using the app.

Use **Repair dependencies…** in the launcher or its update window if packages
are missing or incompatible. It prepares a fresh environment for the current
code, checks it, then restarts the app. No newer release is needed; your code,
saved analyses and data stay in place. Package downloads need internet access.

**Installing this feature for the first time:** close Workbench, copy the release
ZIP's contents into your existing application folder and rerun the app installer
above. Keep your personal settings, data and output. Git users can pull and rerun
the app installer. After this one-time upgrade, use the launcher for subsequent
numbered releases. Local Git code edits are protected: commit/set them aside
before updating, or continue managing that checkout yourself. See
[update and recovery details](SETUP.md#built-in-updates-and-recovery).

## 2. Choose folders—or try the examples

On first launch, confirm the source folder for **My data** and the **Main output folder**, then click **Save folders and open**.

- Defaults are **./data** and **./output**, relative to the application folder.
- Either folder can be elsewhere on your computer or on an accessible external/network drive.
- Changing these settings never moves or copies existing data.
- Change them later under **Projects · source and output folders**. **Browse** opens a folder picker with Up, Home and a path box.
- **Add project** attaches another independent source folder, such as a colleague's datasets. Each project has a name and an optional output folder. Analyses can combine groups from several projects; their results go to the main output. An analysis using only one project uses that project's output when configured.
- Project source folders must not overlap. Removing a project detaches its folder; it does not delete data or saved analyses/overrides. An unavailable source can be reconnected by editing its folder path.
- The **Project** filter and group search narrow the selector without deselecting hidden groups. The original source retains its existing group/specimen identities. Additional projects prefix group names to distinguish identical folder names.

To explore first, leave **Show sample data** enabled and select **Demo comparison**. The examples appear alongside your own groups without changing your data folder. They are invented curves, not experimental results. See [examples/README.md](examples/README.md).

### Add your own data

Use one folder per sample group, with one raw curve CSV per specimen. Groups can sit directly in the data folder or inside **any number of organisational folders** (colleague, project, material, etc.). Use descriptive names that suit your experiments.

    data/
    ├── As built/
    │   ├── specimen_1.csv
    │   ├── specimen_2.csv
    │   └── summary.csv
    ├── Heat treated/
    │   └── instrument_exports/
    │       ├── specimen_1.csv
    │       └── specimen_2.csv
    └── Guofang/
        └── Project A/
            └── Batch 1/
                ├── Sample X/
                │   ├── specimen_A.csv
                │   └── specimen_B.csv
                └── Sample Y/
                    └── specimen_A.csv

In **Sample groups**, tick a folder to select all groups below it. Expand it with the arrow to select individual groups or subfolders; a mixed checkbox shows partial selection. Selecting a folder does **not** pool its groups into one average. Analysis definitions save the selected groups, so newly added groups are not silently added to existing analyses.

Keep organisational folders as containers of separate sample groups, with each summary beside its own raw export folder. A stray parent CSV, report or empty export folder cannot pool nested groups. Ambiguous boundaries produce an Import review notice. If nested runs deliberately form one group, add an empty `.tensile-group` file in their common group folder to confirm that boundary.

Keep original CSV headings and units. Engineering stress is converted from Pa, kPa, MPa, GPa, N/mm², psi or ksi; strain from percent, explicit fractional units or microstrain. Units may be in headings or a separate units row. Missing, unknown or contradictory units and true-only channels require correction; values are never guessed from their magnitude. Time headings such as `Time (s)` are supported. The table reports tests found, curves loaded and import issues separately, including files that cannot supply a specimen row.

**The summary CSV is optional.** Keep any available Instron summary CSV with its sample group. If it is absent, the workbench can use numbered, text-based tables from an Instron PDF report such as `dataset.is_tens.pdf` in that same group. CSV summaries take priority. PDF-derived Instron values are identified in the tables area, inspector and exported Audit; units and printed precision are preserved. Scanned reports and chart images are not imported.

With neither summary, raw specimen CSVs containing stress and strain still load and provide Calc properties and plots. A notice explains that Instron comparisons and operator labels are unavailable; specimen filenames are shown instead. Gauge reconstruction needs a measured gauge length from a matched summary. A PDF alone cannot replace the raw specimen curves. After adding a summary, use **Reload data** to read it.

Keep original export filenames where possible: names and export row numbers help associate curves with summary rows. A **!** anywhere in a file or nested folder name makes the workbench ignore it entirely. For routine exclusions, use the **Data use** dropdown instead.

While the page is visible and idle, the workbench checks project folders every 15 seconds. Changes refresh the group list after two matching observations (usually 15–30 seconds); it waits while files are still changing. Editing and open popups pause this check. Existing selections stay selected. Affected tables/plots are cleared with an update prompt; background watching does not run expensive fits or regenerate plots. **Reload data** remains available for an immediate refresh. Cloud-hosted files must be downloaded and accessible locally.

Group identities include their relative folder path, so different colleagues can use the same sample names without their data being merged. Existing flat layouts still work.

**Renaming and moving data:** open this version once before reorganising existing files so it can fingerprint the raw specimen CSVs. Unique unchanged-file renames within a group, including export-subfolder renames and filename swaps, reconnect saved fits/exclusions/RA automatically. Complete unambiguous group renames also carry group settings automatically. Transfers into an existing group and partial evidence require review; unresolved identities are withheld from calculations. Conflicts and ambiguous copies are not overwritten. Every reconnection keeps a protected backup and records its old/new paths. Summary labels remain separate from raw-file identity. See [move protection](WORKBENCH_GUIDE.md#moving-data-and-retaining-settings).

## 3. Everyday workflow

Use **Theme → Dark** beside **Page width** for the navy-and-teal interface.
Light remains the default. Your choice is remembered
in this browser. Interactive plots, the calculation inspector, group curves,
yield-fit panels and comparison charts follow it. Static publication previews
and exports retain their original colours and white backgrounds.

1. **Choose an analysis.** Select an existing analysis, duplicate one, or choose **＋ Create new analysis…**. Give it a useful name and tick the exact sample groups. Changes save automatically.
2. **Review the data.** **Specimen properties · tables and calculation inspector** opens expanded. Summary shows group statistics; Specimens shows individual results and check messages. Click a specimen name to inspect its curve, elastic fit and fracture endpoint. Collapse the section when you want more room for plots.
3. **Resolve questionable results.** Use **Group curve review** to overlay one group's raw specimen curves, or **Group yield fits** for an array of yield-detail plots with each specimen's fitted line and R². Preview and save manual yield-fit or failure-elongation overrides in the inspector when needed. Use **Data use** to exclude an entire specimen or only properties affected by AVE failure. Exclusions are global unless you explicitly select an analysis-only exception. Original data files are not altered.
4. **Choose plots.** Use the illustrated **Static / Interactive** and **Groups only / With specimens / Both versions** selectors. Click an illustrated card to select or deselect that plot type. Its separate **⚙ Settings** button opens a popup for axes and plot-specific options. Changes save automatically; **Done**, Escape or clicking outside closes it. Hover over **ⓘ** help labels or focus them with the keyboard for a floating explanation; help never expands the page.
5. **Review the plots.** Plots update automatically in every analysis. Updates run in the background with progress on affected plots, and controls remain available. **Redraw plots** is an optional manual redraw or retry. Removing a plot is immediate. Set layout and size in the plot-view area. Static plots can be enlarged; Plotly supports zoom, pan and hover. Interactive zoom-out is bounded by the initial view. Reset zoom restores the selected view.
6. **Export.** Use **Export plot set** for generated views, optionally with Excel tables. Use **Export tables only** when you do not need plots. Outputs go into analysis-specific subfolders of your chosen output folder.

Opening or restoring an analysis loads its initial specimen tables in the background,
including when auto-update is paused. Controls remain available while the tables load.
If a plot update is blocked by changed saved definitions, the plot area shows the reason.
**Reload analyses** restores the saved settings and replaces unsaved control edits;
it does not reload the raw data.

### Which view should I choose?

The inspector has illustrated **Yield detail**, **Failure detail** and **Full curve** selectors. Group curve review has illustrated **Measured** and **Landmark-aligned** selectors, with YS, UTS and EL markers initially enabled.

After inspecting a flagged specimen, use **Mark checks reviewed** above its inspector plot to clear its current notifications. Its checks remain available under **Reviewed checks** and in the exported Audit sheet. **Reopen checks** restores them to the review list. Acknowledgements save with the project and stop applying when data, calculated results or check messages change. They do not change calculations or specimen inclusion.

| View | Use it for |
|---|---|
| Landmark / pointwise tensile averages | Comparing group stress–strain responses; the methods combine specimens differently |
| Representative tensile curves | Showing one measured specimen per group, with an optional selection override |
| Work-hardening views | Comparing the pre-necking hardening response |
| YS or UTS vs elongation | Comparing strength and ductility, with optional individual points |
| YS/UTS/EL/RA by sample group & custom variable | Comparing group means by name or against a numeric variable, with multiple plot variants |
| YS/UTS/EL/RA by specimen | One plot per group, comparing individual properties against Location or another specimen variable |

In either YS/UTS/EL/RA section, **Settings → Add plot variant** creates another independently configured plot within the saved analysis. Select **Edit plot** to configure its title, X-axis, property switches, colours and axis limits. Group plots also offer connecting lines (**Straight / solid**, **Dash**, **Dot**, **None**) and SD bars. Specimen plots use grouped bars with trendlines and create one figure per chosen group. All variants render and export together. EL and measured reduction in area (RA) share the percentage axis; with strength enabled they use the right axis. RA is an optional property switch and uses only specimens with saved microscope results. Adding a variant copies its settings; removing it leaves the others untouched.

To plot against a numeric variable, such as shielding-gas CO₂ concentration:

1. Select sample groups, then expand **Custom variables → Sample groups** below the sample selector/order controls.
2. Edit variables directly in the table: names in row 1, units in row 2, then sample-group data. **Add variable (column)** creates another column. Leave unknown values blank; `0` is a real value. **Show all sample groups** lets you edit groups outside the current selection. The permanent **Specimen count** variable is described below.
3. Click **Save all variables** to apply the complete table. Variables are shared across saved analyses.
4. In the property plot's **Settings**, choose the variable under **X-axis**, switch the desired properties on/off, and the plots update automatically. Add more plot variants to compare other variables or property combinations.

Numeric X values use their actual spacing in ascending order. Groups with missing values are flagged and omitted from that plot only; groups sharing an X value remain separate, not pooled. Lines connect means, not fitted trends. Statistics, eligibility and ±1 sample SD bars follow the existing property calculations. With **Sample names** as the X-axis, the shared **Sample group order** applies; **X-axis labels · this plot only** provides short labels without renaming groups elsewhere.

Paste a rectangular block from Excel, CSV or TSV into its starting cell. Paste variable cells only, without sample-group labels; rows follow the visible group order. Extra variable columns are added automatically, but pastes cannot extend beyond the visible groups. Blank cells clear values, while `0` remains a value. Invalid blocks are rejected without partial changes. **Copy variable cells (TSV)** copies names, units and visible values back to a spreadsheet. The grey tested-count prefix is display-only: copy/paste and exports contain just the numeric total. Unsaved drafts survive analysis changes, reloads and selected/all-group switches in the current session. Save all variables commits only edited cells; conflicting saved edits are reported rather than overwritten. Use **Discard draft edits** to reload current saved values without writing them; conflict messages show both saved and draft values. Closing/restarting the app still discards unsaved drafts.

To delete a custom variable, click **×** beside its name in the table. Review the confirmation and affected plot list, then **Confirm delete**. This removes the variable and all its values globally, without saving or discarding edits to other variables. Plots that used it need a new X-axis selection; they are not silently changed to sample names. Removing an unsaved column only discards its draft. **Specimen count** and **Location** are permanent: their names/units cannot be edited and they cannot be deleted.

For variable-based plots, leave **Title** empty to use the grey automatic title, e.g. **YS/UTS/EL vs. Shielding CO₂ (%)**. It follows the selected variable, units and enabled properties; a typed title overrides it. Numeric subscript/superscript shorthand is formatted in these plot titles and variable-axis labels: `CO_2` → CO₂, `mm^2` → mm², `m^{-3}` → m⁻³. Saved variable text is unchanged; Unicode characters can also be entered directly.

Variables and plot variants are stored in the ignored personal project file, not deployed to colleagues. Values follow an approved sample-folder move. Exports include the plot settings and variable values; table exports add a numeric **Group variables** sheet when variables exist.

To check properties against **specimen extraction location**, enable the separate **YS/UTS/EL/RA by specimen** section:

- Each chosen group gets its own grouped bar plot with a simple YS/UTS/EL legend: strength on the left axis and EL on the right. It does not create duplicate with/without-individuals versions. In **Settings**, use **All sample groups** to select/clear the workspace groups, or tick groups individually. This choice is saved per plot variant and only controls which location plots appear; it does not change the workspace selection, property tables or specimen exclusions.
- **Location** is the default X-axis and a permanent specimen variable. It uses the operator's specimen number, not the CSV export row: `Wall_04`, `Wall-04`, `Wall 4`, `Wall#4` and `705_AB_#4` all plot at 4; a number by itself is also accepted. In **Custom variables → Individual specimens**, enter a whole-number override or clear a cell to restore its default. Missing or ambiguous numbers remain blank until you supply a location. Numbers display without decimals. You can also create separate custom variables such as extraction height (mm).
- **Specimen count**, under **Custom variables → Sample groups** near the top, shows **X tested of [Y]**. The grey X is read-only and counts specimens found in imported data, including excluded specimens. Edit only Y: the whole-number total tested + untested. Startup and **Reload data** update X and raise a missing or too-small Y to at least X; larger totals are preserved. A manual entry below X is rejected with an error instead of silently raised. Import status separately reports loaded curves and failures; X is the inventory count, not a count of successful fits. An unavailable group's tested count shows **—**, not zero. For example, enter 10 when seven of ten coupons have been tested: Location plots retain positions 1–10. Only tested, eligible values receive bars; missing positions are not renumbered, replaced with zero or included in statistics. Custom physical-unit axes use their own values and limits, not the specimen-count range.
- **Quadratic · order 2** trendlines are the default; choose **Linear** or **None** if preferred. A quadratic needs at least three distinct measured locations. Fits use actual locations, not the small offsets used to place bars beside each other. Dashed segments cover the measured range; dotted segments extend to the full count range (or manual X-axis limits). These are descriptive fits, not validated predictions. Each property fits its own eligible observations; insufficient distinct locations leave that trend undrawn.
- YS/UTS/EL switches, manual overrides and partial exclusions still apply. There are no group means or SD bars. Equal locations remain separate observations; no lines connect different groups.

Specimen variables use stable identities, so display-label changes do not reassign them. Approved moves migrate overrides and counts; forgetting a group clears its values. Excel results include effective Location values in **Specimen variables** and totals in **Group variables**, with no fake specimen rows. Existing trial specimen plots migrate to their separate section; saved Location values are retained. Legacy fractional/unit-based locations stay available as a custom variable instead of being rounded away.

The variable editor reads a cached name/header catalogue, not every full curve. **Show all individual specimens** includes unselected groups without recalculating their tests. The scrollable table supports all rows, editing and CSV/TSV paste. Reload data refreshes the catalogue and automatic locations.

Under **Summary**, the collapsible **Calc–Instron comparison** shows paired percentage differences and separate SD comparisons where both sources are available. UTS discrepancies are reported as specimen checks instead of comparison plots.

### Control property and curve contributions

The **Data use** dropdown is available in Specimens and Group curve review:

| Mode | Properties retained | Curve contributions |
|---|---|---|
| Use all data | All available properties | All eligible curves |
| Exclude from shape | All available properties, including EL and toughness | None; measured curve remains reviewable |
| AVE failed after UTS / Broke outside dots | YS, UTS, fitted E and uniform EL | Pre-peak work hardening only |
| AVE failed after yield, before UTS | YS, UTS and fitted E | None |
| AVE unreliable throughout | UTS only, if the stress record is sound | None |
| Exclude specimen entirely | None | None |

Retaining YS requires reliable strain through the **0.2% offset intersection**, not just through the elastic fit. All partial AVE-failure modes exclude failure EL, reconstructed EL, full-test toughness and full tensile shape. They also exclude the corresponding imported Instron properties from statistics. Original values remain visible (crossed out) and auditable in exports.

Elastic fits, yield crossings and work-hardening calculations use measurements
recorded up to the first measured maximum engineering stress. This elastic-fit loading phase is
selected before sorting by strain, so later unloading or recoil cannot enter
the fit when strain reverses. The full recorded curve remains visible in the
inspector and group curve review. Landmark averages use the loading phase up to
UTS and the selected fracture prefix for the remaining stage.

Landmark curves use trusted curves for **shape**, then pass through each property's **eligible group mean**. Strength and elongation can therefore use different specimen counts. Pointwise averages use only eligible full curves. Strength–EL scatter plots default to **All eligible values per property** for group means and SDs, matching the summary. Individual dots still require valid pairs. Each scatter plot's **Settings → Group means** also offers **Paired specimens only**; this can give different means from the summary. An on-screen warning lists partial exclusions; warnings are not added to publication plots.

In Group curve review, click a curve or specimen name to highlight it, then use **Inspect highlighted specimen** for detailed checks. Clicking a name never hides or excludes it: change **Data use** in the table below for exclusions. Exclusions have distinct line styles and short labels beside each specimen above the plot.

- **Measured** shows untrimmed measured data even if fracture detection or reconstruction fails. Toggle **YS**, **UTS** and **EL** markers independently; these are measured Calc values, including manual overrides. Excluded properties have hollow markers; unavailable values are omitted. A time-axis option helps when recorded strain itself is unreliable.
- **Landmark-aligned** shows the transformed shape contributions in colour and their landmark average in black, using the current analysis's settings. Group-mean YS/UTS/EL markers start enabled. The display reports shape and property counts; property-only specimens stay listed without an invented curve. These are diagnostic synthetic curves, not additional measurements.

Use **Exclude from shape** when the curve shape is unsuitable but its property values are sound. It removes the specimen from tensile/work-hardening curve contributions and representative selection, while retaining its valid properties in group means, comparisons and strength–EL scatter plots. It is global by default, with the same analysis-only override as other data-use modes. Use an AVE-failure mode instead when strain-derived properties are unreliable; **Broke outside dots** assumes reliable strain through UTS.

## 4. Understand the results

- **Instron** is an imported summary result; **Calc** is the workbench calculation. Different methods or endpoint definitions can produce different results.
- **Reconstruct** is an optional gauge-length reconstruction, not a directly measured or standards-compliant elongation. Review its formula and assumptions before enabling it.
- Yield strength uses a 0.2% offset fit. Automatic fit and fracture detection can need manual review; check messages and the inspector expose the selections.
- SD bars show specimen scatter, not confidence intervals. Summary comparison error bars specifically show scatter in paired percentage differences.
- Excel retains full numerical precision; ordinary displayed results use two decimals. Fit diagnostics use additional precision.

Use **Reduction in area** beside **Gauge reconstruction** to measure microscope images, calibrate pixel areas and save RA per specimen. It supports folder-to-group assignments within the current analysis, selectable filename matching (operator specimen numbers by default), four-click free outlines by default, rectangle/auto modes and unlimited polygons, a fixed corner magnifier, saved crops (C), automatic RA results, and recoverable image removal. Calibration uses two independent axes that may share a corner; long/short are inferred, and the chosen axis sets scale while the other checks it. Image choices show annotation status and calibrated RA. Measurement edits save immediately; other tables and plots refresh once when the RA popup closes. Double-click a saved polygon corner or handle to remove it; Undo restores it. RA appears directly after elongation in Summary and Specimens when the selected groups have measurements, including numeric table exports. In **Properties & trends**, open the group or specimen chart settings and enable **RA**. See the [microscope measurement guide](docs/reduction-in-area.md).

The Specimens table freezes Data use, Group and Specimen while scrolling horizontally.
**Show fully excluded specimens** filters that list only; it does not change
statistics or exports. Editing an exclusion reason saves the note without redrawing plots.

Interactive plot hovers use sample-group short names when provided, while exported plot labels retain their full names. Combined-property titles and axes use `&` between properties.

See the [Workbench Guide](WORKBENCH_GUIDE.md) for methods, overrides, endpoint selection, gauge reconstruction and export definitions.

## 5. Save, back up and update

Your settings are local to the application folder:

| File | Contents |
|---|---|
| tensile_workbench.project.json | Personal analyses, selections, labels and specimen overrides |
| .tensile-paths.json | Data/output locations and sample-data visibility |
| tensile_workbench_defaults.json | Shared starter definitions—not personal settings |

The first two files are ignored by Git. They are saved automatically, with backup history **outside the application folder**. A fresh download does not include your personal settings, research data or results. To share a project, provide the personal project file and corresponding data deliberately; choose data/output paths again on the other computer.

**Cloud-synced settings:** use one active editing computer at a time and let synchronisation finish before switching. Atomic writes, local locks and conflict checks protect against local concurrent edits and changes already visible on disk; they cannot coordinate simultaneous offline edits on different computers. Backups are local to each user/computer. A local installation with shared data is the safer arrangement.

### Automatic backups and recovery

Open **Backups & restore**, just below Projects. It lists dated snapshots, with analysis counts and revision numbers for project settings. **Back up now** makes a protected copy of both saved settings files, including project-source pointers and the content-matching index. Project-source changes and approved moves also preserve a protected pre-migration snapshot. Unsaved editor drafts, research CSVs and exported results are not part of these backups.

- Automatic history retains the latest **20 changed versions**, hourly checkpoints within the latest **48 hours** of saved history, and **30 daily checkpoints**, per settings file. Manual copies and safety copies made before a settings upgrade or restore are retained without automatic expiry.
- Choose **Project** or **Folders**, select a snapshot, then **Restore selected… → Confirm restore**. Only that settings file is restored. The current file is preserved first, even if damaged, and the workbench reopens. Cancel changes nothing.
- A missing or damaged project opens recovery controls instead of silently replacing your analyses with starter definitions. The older `.project.previous.json` copy is also offered when usable. Restored folder paths that are unavailable require you to confirm new locations.
- If backup storage is unavailable, ordinary settings saves continue with a visible warning. Upgrades and restores stop if their required safety copy cannot be made. Another open session must reload before editing restored project settings.

Default backup locations:

| Platform | Location |
|---|---|
| macOS | `~/Library/Application Support/Tensile Workbench/backups/` |
| Windows | `%LOCALAPPDATA%/Tensile Workbench/backups/` |

The panel shows the exact folder for this installation. History is separated by the application folder's path; updating in place keeps it available. Moving the application folder leaves its old history in the old installation's backup subfolder. For an advanced/custom location, set `TENSILE_WORKBENCH_BACKUP_DIR` before launching.

History begins when this version is first launched; it cannot recover older changes that were never backed up. These are local backups, not protection against loss of the computer. Include your settings, backup folder, research data and outputs in your usual off-device backup.

Use **Check for updates → Install update and restart** in the desktop launcher
for numbered releases. For the one-time upgrade that adds this feature, or when
manually updating a development checkout:

1. Use **Back up now**, then close the app and stop its launcher. Keep an additional off-device copy of important settings.
2. Pull the new code, or copy the extracted ZIP contents over the existing application folder. **Do not delete the old folder first**; preserve local settings, data and outputs.
3. Open the launcher normally. Code-only changes, including the package-folder reorganization, reuse the existing environment. If the app reports missing or incompatible packages, choose **Repair dependencies…** in the launcher or **Check for updates** window. Use the app installer if the launcher/update window cannot open, or Python itself needs upgrading. Routine numbered updates handle dependencies automatically.

The Mac app points to the checkout/downloaded folder it was built from; it does not contain another copy of the workbench or Python. If you move that folder, rerun **Install Tensile Workbench - macOS.command** from its new location. The launcher source and icon are shared in Git, but installed app bundles, logs, environments and machine-specific paths are not.

For very old installations where personal definitions were tracked by Git, back up **tensile_workbench.project.json** outside the checkout before pulling. That one-time transition can remove the tracked copy; restore your own copy afterwards if necessary.

## Common problems

| Problem | What to try |
|---|---|
| Missing or incompatible packages | Choose **Repair dependencies…** in the launcher or its **Check for updates** window |
| Missing Python, or launcher cannot open | Rerun the **Install Tensile Workbench** file labelled **Windows** or **macOS** for your computer |
| Mac will not execute a .command file | See [Mac permission troubleshooting](SETUP.md#troubleshooting) |
| No groups appear | Check the Data folder, group subfolders and local file availability; click Reload data |
| Plots did not change after editing settings | Check the local progress/error message; use Redraw plots to retry if needed |
| Startup or updates are slow | Select fewer plots or fold unneeded plot sections; wait for local progress indicators rather than refreshing the page |
| Browser requests a token | Use the full current URL printed by Launch |
| Settings report a save conflict | Close other sessions editing the same project; retain your settings backup |

The service runs locally on **127.0.0.1**. Keep one editing session per project and do not expose the local server directly to the internet. Advanced setup and optional notebook access are covered in [SETUP.md](SETUP.md) and the [Workbench Guide](WORKBENCH_GUIDE.md#advanced-notebook-mode).

## Development

Application implementations are grouped under `tensile/`. See the [source-layout and compatibility guide](docs/development.md); the [implementation plan](IMPLEMENTATION_PLAN.md) remains the record of agreed work.

## Licence and copyright

Copyright © 2026 Brogan Csinger, University of Queensland.

Tensile Workbench is licensed under the [MIT License](LICENSE). You may use,
modify and redistribute the software, including commercially, provided the
copyright and permission notice is retained. The software is supplied without
warranty; see the full licence for its terms.

Third-party dependencies retain their own licences. This software licence does
not change the rights applying to datasets you import or results you generate.
