# Upcoming changes

- Application code is organized into focused packages while retaining existing import and launcher entry points. Compatible installations use their current Python environment; the reorganization does not require a reinstall.
- Removed 65 obsolete root compatibility wrappers. Existing notebook/workbench/core entry points remain; internal code lives under `tensile/` and launch checks validate the package layout.
- Folder disclosure arrows are centred. Filter controls follow the calculation order: plastic support, Hampel, rolling median, then SG/spline. Explanations are available through help controls.
- UTS zoom retains available curve data through the window edges and changes axes only. The derivative-range option is now labelled **Show extreme values**.

- Plots update automatically in every analysis, including on opening. The auto-update toggle is removed and old saved pause preferences are ignored. **Redraw plots** is labelled as an optional manual redraw or retry.
- Group UTS/yield fit cards show compact warning badges with full details on hover, keyboard focus or tap. Headings no longer clip warning text into small scrolling regions.
- Loading popups and page-wide control lockout are removed. Pending specimen values, summary rows and review plots show local spinners; fit reviews and inspector loading run in the background. Unrelated group selection changes preserve the current group’s UTS plots.
- Brittle/no-crossing curves retain a labelled maximum-stress fallback, with an elongation estimate and review warning. WH/Considère keep the actual fitted slope; no crossing is invented. Missing peak coordinates remain unavailable.
- Review and plot replacement release their layout/style widgets. Derived caches now have size budgets as well as entry limits, and background jobs release duplicate serialized payloads and completed-job references.

- Choose Savitzky–Golay or the retained smoothing spline in Group UTS fits. SG defaults to a 0.75 engineering-strain pp window and order 2. Its local polynomials supply both stress and slope directly; no extra cubic or integration anchor is used. UTS, work hardening and Considère reuse the same estimates, including through landmark averaging.
- The spline now uses a 0.50 engineering-strain pp smoothing scale instead of the adjacent-point noise estimate and strength multiplier. Optional sharp-peak protection reduces the scale when a fitted peak exceeds nearby measurements; effective scales and stress residual RMS are inspectable. Broad secondary peaks remain visible, and an unmet protection check requires review. SG remains the default method.
- Calc UTS selects the highest-stress supported descending crossing. The allowance for a lower later peak has been removed from calculations, controls and audit exports; previously saved allowances are ignored. Exact stress ties use the latest crossing. Stress and strain remain paired, and UTS, WH and Considère use that same choice. Multiple crossings, SG end-window influence and substantial stress overshoot remain review flags.
- Group UTS fits keep useful automatic axes when a derivative spikes near fracture. Out-of-range derivatives are identified visibly; **Show extreme values** includes every derivative value within the displayed strain range, and manual axis limits remain available. Fitted curves and calculated properties are unchanged.
- Considère axes explicitly identify true stress. UTS marker hovers show both true stress at Calc UTS and the engineering Calc UTS used in the tables.
- Work-hardening UTS triangles now show calculated UTS stress and strain in the plot's true coordinates. Markers and error bars no longer use derivative heights, leaving disagreements visible. The attempted Plotly simplification change was reverted after user review.
- Landmark work hardening and group Considère now derive their response directly from the aligned specimen fits, removing the second smoothing step that could distort the group derivative. Considère stress traces again include the measured elastic region; hardening remains restricted to fitted plastic support.
- Opening, switching or reloading an analysis shows the controls before specimen calculations finish. Initial tables load in the background even with auto-update paused, and completed fits are reused when opening specimen reviews.
- Plot updates explain save conflicts beside the plots instead of leaving a misleading empty-selection message. An identical autosave from a refreshed session no longer blocks editing; changed settings and restored files remain protected from stale overwrites.
- Both desktop launchers and the update window offer **Repair dependencies…**. Repair installs the current version's packages into a fresh, checked environment and restarts with rollback protection, without reinstalling the app or changing code, settings or data. It works without a newer release or a successful GitHub update check. Normal updates also rebuild environments whose installed packages no longer satisfy requirements.
- UTS, uniform elongation, work hardening and Considère share the selected engineering-stress fit above 0.2% true plastic strain. The spline supplies its analytic derivative. Elastic fitting and offset yield retain their original raw-data calculation; full measured elastic stress remains displayed in Considère.
- Shared-fit controls show the selected method's settings and optional filters on engineering stress. Smoothing off preserves the prepared stress curve. Confirmed strain recoil trims the returning branch from its actual turning point; resampling cannot invent adequate measured post-peak support. Fracture EL retains its original acquisition endpoint.
- Mean specimen work hardening and landmark-derived hardening reuse the same specimen fits while retaining their different averaging definitions. Group Considère uses the same composed landmark mean as group work hardening.
- Deselecting a plot type removes it immediately without recalculating tables or the remaining plots. Interactive zoom and open previews for retained plots are preserved, and exports omit removed plots.
- Plot updates run in a separate local background worker, keeping controls usable. Each affected plot shows updating, stale or failed status; results from superseded settings cannot overwrite the latest request.
- Unchanged plots retain their interactive view, and stale results cannot be exported.
- Fracture noise estimation now respects unequal acquisition-time spacing, so changing sample intervals do not turn a linear load trend into apparent noise. Equal-spacing behavior retains the same statistical basis.
- Failure details and audit exports distinguish an unavailable noise estimate from zero and show its sampling basis and supporting count. Automatic endpoints with insufficient noise support require review.

# Tensile Workbench 1.0.30

- Unchanged tensile files now retain fits, exclusions, notes, variables and RA assignments through filename and export-subfolder renames, including filename swaps at existing paths.
- Complete, unique sample-group renames reconnect automatically with a protected backup and migration history. Transfers into existing groups require review and retain the destination group’s settings.
- Pending or conflicting file identities are withheld from calculations until resolved, without changing saved inclusion choices. Offline sources retain their identities.
- Summary CSV labels are verified separately from raw-file identity, so correcting a summary does not break recognition of unchanged specimen data.
