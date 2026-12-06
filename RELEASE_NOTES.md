# Tensile Workbench 1.0.23

- The results workbook now keeps all specimen measurements on one **Specimens**
  sheet. Amber cells mark values excluded from **Summary**; the **Data use**
  column explains exclusions, including those that affect curve shape only.
  Use **Summary** for eligible averages because Excel ignores cell colour.
- The curves workbook now exports each loaded specimen in the selected groups,
  even if its individual trace is hidden or excluded from group calculations.
  **Curve checks** records why a specimen was excluded and which strain basis
  its export uses. Group averages and plot counts still respect exclusions.

Use **Check for updates → Install update and restart** in the desktop app.
Saved analyses, specimen overrides, data and output folders are preserved.
