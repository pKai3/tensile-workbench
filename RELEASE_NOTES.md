# Upcoming changes

- Group UTS fits keep useful automatic axes when a derivative spikes near fracture. Out-of-range derivatives are identified visibly; **All values** restores their full range instantly, and manual axis limits remain available. Fitted curves and calculated properties are unchanged.
- Considère axes explicitly identify true stress. UTS marker hovers show both true stress at Calc UTS and the engineering Calc UTS used in the tables.
- Work-hardening UTS triangles now show calculated UTS stress and strain in the plot's true coordinates. Markers and error bars no longer use derivative heights, leaving disagreements visible. The attempted Plotly simplification change was reverted after user review.
- Landmark work hardening and group Considère now derive their response directly from the aligned specimen fits, removing the second smoothing step that could distort the group derivative. Considère stress traces again include the measured elastic region; hardening remains restricted to fitted plastic support.
- Opening, switching or reloading an analysis shows the controls before specimen calculations finish. Initial tables load in the background even with auto-update paused, and completed fits are reused when opening specimen reviews.
- Plot updates explain save conflicts beside the plots instead of leaving a misleading empty-selection message. An identical autosave from a refreshed session no longer blocks editing; changed settings and restored files remain protected from stale overwrites.
- Both desktop launchers and the update window offer **Repair dependencies…**. Repair installs the current version's packages into a fresh, checked environment and restarts with rollback protection, without reinstalling the app or changing code, settings or data. It works without a newer release or a successful GitHub update check. Normal updates also rebuild environments whose installed packages no longer satisfy requirements.
- UTS, uniform elongation, work hardening and Considère share one engineering-stress spline fitted only above 0.2% true plastic strain, with default strength 20. Elastic fitting and offset yield retain the original raw-data calculation. A cubic smoothing spline supplies its analytic derivative; the two UTS domain choices and derivative-integration anchor are removed.
- Shared-fit controls show smoothing strength and optional filters on engineering stress. Smoothing off preserves the prepared stress curve. The elastic reference still uses measured elastic data, and fracture EL still uses the original acquisition endpoint.
- Mean specimen work hardening and landmark-derived hardening reuse the same specimen fits while retaining their different averaging definitions. Group Considère uses the same composed landmark mean as group work hardening.
- Deselecting a plot type removes it immediately without recalculating tables or the remaining plots. Interactive zoom and open previews for retained plots are preserved, and exports omit removed plots.
- Plot updates run in a separate local background worker, keeping controls usable. Each affected plot shows updating, stale or failed status; results from superseded settings cannot overwrite the latest request.
- Auto-update plots is enabled for new analyses and can be paused. Existing analyses retain their saved preference. Unchanged plots retain their interactive view, and stale results cannot be exported.
- Fracture noise estimation now respects unequal acquisition-time spacing, so changing sample intervals do not turn a linear load trend into apparent noise. Equal-spacing behavior retains the same statistical basis.
- Failure details and audit exports distinguish an unavailable noise estimate from zero and show its sampling basis and supporting count. Automatic endpoints with insufficient noise support require review.

# Tensile Workbench 1.0.30

- Unchanged tensile files now retain fits, exclusions, notes, variables and RA assignments through filename and export-subfolder renames, including filename swaps at existing paths.
- Complete, unique sample-group renames reconnect automatically with a protected backup and migration history. Transfers into existing groups require review and retain the destination group’s settings.
- Pending or conflicting file identities are withheld from calculations until resolved, without changing saved inclusion choices. Offline sources retain their identities.
- Summary CSV labels are verified separately from raw-file identity, so correcting a summary does not break recognition of unchanged specimen data.
