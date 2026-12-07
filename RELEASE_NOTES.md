# Tensile Workbench 1.0.24

- The **Considère criterion** card under Work hardening offers group-average
  and individual-specimen plots. Compare true stress with the hardening rate,
  see the measured UTS landmarks, and export the curves and necking metrics.
- Choose the full range, the necking region, the full range with an inset, or
  any combination. The **Axis limits** tab brings overview and necking controls
  together, with automatic bounds and manual overrides.
- Plot settings apply in one refresh when the dialog closes.

- In **Group curve review**, selecting a curve highlights its specimen row, and selecting a row highlights the curve. The **Calculation inspector** view buttons have more space below the specimen picker.

- **Group UTS fits** shares the yield-review colours and shows matched Instron UTS with a hollow red triangle around the solid orange Calc marker when they coincide.

- **Group UTS fits** and the **Calculation inspector** show matched Instron uniform elongation
  when reported. If using the CSV peak strain to place the marker, the review labels it as a proxy.
- Set one shared smoothing and filter policy for Calc UTS, Work Hardening and Considère in
  **Group UTS fits**, with optional overrides by sample group. Separate chart filter controls
  no longer apply; the saved Calc UTS settings are the starting defaults.

- **Group UTS fits** defaults to **UTS zoom** and can show the whole recorded trace in
  **Full curve** shows the full recorded stress curve. The derivative ends shortly after UTS in
  either fit method. Both display modes support **Log Y**, manual X/Y limits and **Reset to auto**. The engineering fit excludes elastic
  data before differentiation. Calc UTS is a solid orange triangle in both inspector views.

Use **Check for updates → Install update and restart** in the desktop app.
Saved analyses, specimen overrides, data and output folders are preserved.
