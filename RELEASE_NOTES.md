# Tensile Workbench 1.0.27

- **Two-axis microscope calibration:** click two endpoints per axis, with an optional shared corner. Long/short follow the entered dimensions and measured line lengths. Choose the better-measured axis for scale; the other reports a check. Existing outline calibrations keep their previous results until redrawn, with Undo available.

- **RA in Properties & trends:** choose Reduction in area alongside YS, UTS and EL in group and specimen chart settings. RA uses its own available specimen measurements and shares the percentage axis with EL. Group means use sample SD; specimen trendlines fit measured values only.
- **RA in Group significance:** choose Reduction in area → Measured for the same Welch/Holm comparisons, matrix, difference plot and workbook export as other properties. Exclusion impact also supports measured RA.
- **RA in Summary and Specimens:** measured reduction in area appears immediately after elongation when available, including selectable/copyable tables and Excel exports. Measurement edits refresh the tables automatically. Missing values stay blank, and independent microscope RA remains eligible when strain data is partially excluded.

- **Reduction in area** adds a large microscope measurement popup beside Gauge reconstruction. Import a folder or one image, retain original copies, match specimen names and save calibrated RA in the project. Choose four-click free outlines (default), three-click rectangles, automatic three/four-click outlines, or unlimited polygons closed with double-click or Escape. Includes a 4× corner magnifier, offset handles and Undo.

- Microscope folder imports now let you assign each folder/subfolder to a group in the current analysis. Choose operator specimen numbers (default), CSV/export row numbers, specimen labels or manual assignment from a dropdown. Specimen choices stay within the current analysis. **Remove image** and **Undo remove** preserve saved outlines and original copies.

- Image-folder names now match sample groups automatically using unique whole-name tokens, so ST cannot match STA. Reimported images adopt the current parent/subfolder layout while preserving measurements. Calibration remains available across sample groups.

- Calibration is now explicitly declared: filename suffixes never set an image role. Older calibration records require one confirmation because earlier versions did not track whether their role was chosen or guessed. Saved outlines and calibration links are retained.

- The measurement popup now fits the viewport with separate Measure, Import & assign, and Saved measurements tabs. The corner preview stays fixed beside the image, and polygon handles sit outside the outline. **Crop** / **C** saves a useful viewing region without altering originals or measured pixel coordinates; **Reset crop** restores the full image.

- A specimen can have only one active fracture image. Duplicate automatic matches remain unassigned, and occupied specimens are omitted from other images’ specimen dropdowns. Older duplicates retain the currently applied image; other images and their saved outlines are kept unassigned. Calibration references remain reusable across specimens. RA summary cells always display their measured n.

- Valid RA results apply to the assigned specimen automatically. A single explicitly declared calibration defaults to unassigned fracture images across groups while preserving manual choices. The image dropdown shows annotation status and valid RA to two decimal places.

- **Group significance** now shows the Holm p-value matrix and mean-difference
  plot below the results table. They sit side by side when there is room
  and stack on narrower pages. The matrix has adjustable square cells, and
  p-values display in consistent scientific notation.
- Change the significance threshold to see the corresponding confidence level.
  Mean-difference whiskers show unadjusted Welch intervals at that level;
  significance still uses Holm-adjusted p-values.
- Both Excel export paths include a **Group significance** sheet with all
  property/source comparisons, numeric p-values, Welch confidence bounds,
  and the selected significance threshold.
- **Labels and colours** adds optional short group names for workspace views
  without changing publication labels. Closing the panel saves pending edits;
  **Discard edits** restores the last saved values.
- The failure-elongation source is labelled **Calculated (selected fracture
  endpoint)**, since it need not be the last row of the CSV.

- **Exclusion impact** compares before/after means, sample standard deviations
  and specimen counts by group, with a chart of the percentage changes.
- Excel filenames now include the export date, time and short run ID.
  Results and curves from the same run use the same ID.

Use **Check for updates → Install update and restart** in the desktop app.
Saved analyses, specimen overrides, data and output folders are preserved.
