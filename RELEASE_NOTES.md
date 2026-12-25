# Next update

- Fracture noise estimation now respects unequal acquisition-time spacing, so changing sample intervals do not turn a linear load trend into apparent noise. Equal-spacing behavior retains the same statistical basis.
- Failure details and audit exports distinguish an unavailable noise estimate from zero and show its sampling basis and supporting count. Automatic endpoints with insufficient noise support require review.

# Tensile Workbench 1.0.30

- Unchanged tensile files now retain fits, exclusions, notes, variables and RA assignments through filename and export-subfolder renames, including filename swaps at existing paths.
- Complete, unique sample-group renames reconnect automatically with a protected backup and migration history. Transfers into existing groups require review and retain the destination group’s settings.
- Pending or conflicting file identities are withheld from calculations until resolved, without changing saved inclusion choices. Offline sources retain their identities.
- Summary CSV labels are verified separately from raw-file identity, so correcting a summary does not break recognition of unchanged specimen data.
