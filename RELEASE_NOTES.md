# Upcoming changes

- Deselecting a plot type removes it immediately without recalculating tables or the remaining plots. Interactive zoom and open previews for retained plots are preserved, and exports omit removed plots.
- Plot updates run in a separate local background worker, keeping controls usable. Each affected plot shows updating, stale or failed status; results from superseded settings cannot overwrite the latest request.
- Auto-update plots is enabled for new analyses and can be paused. Existing analyses retain their saved preference. Unchanged plots retain their interactive view, and stale results cannot be exported.

# Tensile Workbench 1.0.30

- Unchanged tensile files now retain fits, exclusions, notes, variables and RA assignments through filename and export-subfolder renames, including filename swaps at existing paths.
- Complete, unique sample-group renames reconnect automatically with a protected backup and migration history. Transfers into existing groups require review and retain the destination group’s settings.
- Pending or conflicting file identities are withheld from calculations until resolved, without changing saved inclusion choices. Offline sources retain their identities.
- Summary CSV labels are verified separately from raw-file identity, so correcting a summary does not break recognition of unchanged specimen data.
