# Microscope reduction in area

Open **Reduction in area** beside **Gauge reconstruction**. Measurements and
calibration live in the Workbench project; no separate spreadsheet is needed.

The popup has **Measure**, **Import & assign**, and **Saved measurements** tabs.
The measurement view fits the window without popup scrolling. Its magnifier stays
in a fixed column beside the image; the specimen controls have their own column.
Long folder and measurement lists have page controls so every entry stays accessible.

1. In **Import & assign**, **Import folder** opens the browser's native directory picker. Supported
   images in its subfolders are imported as well. **Upload image** imports a
   single image; **Or import from a folder path** supports a local server path.
   Workbench keeps an original copy of every image, including its metadata.
2. Expand **Assign image folders to sample groups**. Folder names automatically
   match a unique sample group using complete name tokens: `SR` matches
   `B09-SR`, while `ST` does not match `STA`. Automatically assigned rows show
   **Matched folder name**. Ambiguous names stay unassigned. You can choose or
   change the group in its dropdown; reopening the popup preserves saved choices.
   A parent import gives each immediate subfolder its own assignment; deeper
   images stay with that subfolder.
   Images directly inside the selected parent have their own assignment row.
   Only groups in the current analysis are offered.

   Each folder has a **Match filenames by** dropdown. Its default is **Operator
   specimen number**: `AB-1.jpg` matches operator specimen 1 within the assigned
   group, even when its CSV export row has a different number. Other choices
   are **CSV/export row number**, **Specimen label** (ignoring punctuation and
   case), or **Manual assignment**. Export numbering uses the known Instron
   export identity; it does not guess a row number from an arbitrary filename.
   Filename suffixes never set image roles. Matches must be unique; ambiguous
   and missing specimen identities remain unassigned.

   Check the suggested specimen. New images start as **Fracture**; select
   **Calibration** explicitly for a reference image. The specimen dropdown contains only
   specimens in the current analysis and narrows to the image's assigned group.
   Changing a folder's matching method recalculates its automatic matches but
   preserves explicit manual selections that still belong to that group.
   Single-image uploads suggest a unique operator-number match; use **Sample
   group** and **Specimen** to adjust it. Existing saved links outside the current
   analysis remain stored without appearing as available specimen choices.
3. On an image explicitly marked **Calibration**, click two endpoints for each
   of two independent axes (four clicks total). Choose the clearest spans; the
   axes may share a corner or be placed separately and need not be perpendicular.
   Either axis can be drawn first. Drag the offset handles to refine endpoints;
   **New axes** starts again.
4. Enter the two known reference dimensions (defaults: 7.5 mm and 4 mm).
   Long/short are inferred from the entered dimensions and measured line lengths,
   regardless of click order. **Use for scale** defaults to the long axis; choose
   the short axis if it is better measured. The other axis checks the resulting
   scale and reports its discrepancy. The two scales are not averaged.
   Existing outline calibrations retain their previous width-derived scale until
   replaced with two axes; **Undo** can restore that outline and its scale.
   Calibration images are available across sample groups. Reuse calibration
   only with the same optical setup and image scale. When exactly one explicitly
   declared calibration is available, unassigned fracture images default to it.
   Manual choices, including deliberately choosing no calibration, are preserved.
5. On the fracture image, select a measured calibration and enter the initial
   gauge width and thickness (defaults: 4 mm and 4.5 mm). Choose **4-click free**
   (default), **3-click rectangle**, **Auto 3/4-click**, or **Polygon (unlimited
   clicks)** and trace the projected fracture perimeter. Rectangle mode constrains
   the third corner to perpendicular thickness; auto mode saves that rectangle
   and permits a fourth click to convert it to a free quadrilateral. Polygon mode
   accepts three or more corners; **double-click or Escape** closes it.
   **New outline** starts again. Width/thickness use opposite-edge averages for
   a free outline; its enclosed polygon area is used for RA, rather than
   multiplying those averages. Unlimited polygons report bounding spans parallel
   and perpendicular to their first edge and use the actual enclosed area for RA.
   No perspective or obliquity correction is applied.
6. Valid measurements apply **automatically** to the assigned specimen as
   **Reduction in area (%)**. No extra confirmation button is required. One image
   supplies each specimen result. A specimen can be assigned to only one active
   fracture image; occupied specimens are unavailable for another image. To replace
   an image, unassign or remove the old one first. Duplicate automatic matches stay
   unassigned, with an explanation. Calibration references remain reusable and have
   no specimen assignment. Opening or cropping an image alone does not replace it.
   Outline/calibration edits update the result; incomplete or invalid measurements
   withdraw their value until valid again. Existing ready measurements are also
   applied when the popup opens. Measurement edits save immediately and update RA inside the popup. Summary, specimen tables, statistics and plots refresh once when you click Done or otherwise close the popup.

Results also appear in the main **Summary** and **Specimens** tables, directly after
elongation, when the selected groups have RA measurements. Summary gives the mean,
sample SD and actual measured specimen count (always shown as n); missing measurements remain blank.
The selectable summary and Excel export include the same measured RA column.

Under **Properties & trends**, open **Settings → Edit plot** for **YS/UTS/EL/RA by
sample group & custom variable** or **YS/UTS/EL/RA by specimen**, then enable **RA**.
Group plots show mean ± sample SD; specimen plots show individual RA with the
selected trendline. RA and EL share the percentage axis, using the right axis
when strength is also shown. The RA switch starts off for existing plots.
In **Group significance**, choose **Reduction in area → Measured** for Welch
comparisons with Holm adjustment, using the same eligible specimen means, SDs
and counts as Summary. At least two measured specimens per group are needed.
RA is also available in **Exclusion impact** and the Group significance export.
Partial strain-data exclusions do not exclude independent microscope RA; excluding
a whole specimen removes its RA from group statistics and charts.

The image dropdown shows **Annotated / Not annotated** and a two-decimal **RA**
value whenever calibration and geometry produce a valid result.

The calculation is `RA (%) = 100 × (1 − Af/A0)`, where
`Af = outline area in px² × (chosen known dimension / chosen axis length in px)²` and
`A0 = initial width × initial thickness`.

The thin dashed purple boundary leaves the specimen visible. Handles sit away
outside the boundary, including concave polygon corners; the magnifier tracks the actual corner, not the handle.
Preview defaults to **4×** and works while hovering before each click. Drag a
handle to refine or drag inside to move. **Undo** / **Ctrl+Z** / **⌘Z** steps
back through up to 50 saved outline edits per image, including clear operations;
during construction it removes the most recent corner. Double-click a saved polygon corner or its offset handle to remove that point; at least three corners and a valid, non-crossing polygon must remain. Undo restores a removed point. **Copy pixels** copies
just the two dimensions, separated by a tab, to two decimal places.

**Crop** or **C** enters crop mode; drag around the useful area. **Reset crop**
restores the complete image. Crops are saved per image and affect only the displayed
region: original files, original-pixel outline coordinates, calibration and measured
areas are unchanged. Escape cancels a crop in progress. The C shortcut is inactive
while typing in an input, dropdown or text field.

To remove an imported image, select it and click **Remove image**. **Undo remove**
restores the most recently removed image, including its outline and assignment;
this also works after reopening the project. The source and stored copy are kept.
Removing a selected fracture image withdraws its published RA. Removing a
calibration withdraws dependent RA values until it is restored or replaced.
Restoring an image does not overwrite a replacement calibration/result selected
in the meantime.

Older project records did not distinguish filename guesses from explicit role choices.
Previously marked calibration images therefore show **calibration (unconfirmed)**
until you click **Confirm calibration image**. Their outlines and links are
retained; dependent RA values are unavailable until confirmation. New explicit
choices remain confirmed across reimports and project reloads.

## Saved files and moving projects

The personal project JSON holds image identities, specimen links, calibration,
outline geometry, saved crops, folder/group assignments, matching methods, Undo histories
and selected specimen results. Original image
bytes are stored next to it in `<project-name>.images/reduction-area/`, named
by SHA-256 content hash. Reimporting the same image does not duplicate it.
A folder reimport updates its folder path/membership to the current import,
including when a previously imported folder is now inside a selected parent.
Saved outlines, calibration links and explicit specimen selections are retained.
Automatic specimen matches are recalculated within the new folder assignment;
a valid result follows its new specimen association automatically.
Different images with the same filename remain separate records. Original
images are never overwritten by drawing or calibration.

Keep the JSON and its `.images` folder together when transferring or backing
up the project. The automatic project-history backups contain the JSON, not
another copy of every image. Asset checksums are verified when opening images;
missing/corrupt originals are reported instead of replaced silently. Workbench
updates preserve the personal project and its image folder.

Approved specimen-folder moves also migrate image associations. Forgetting a
removed group clears its associations/results but retains image copies and
outlines. This tool does not rename treatment conditions or apply historical
sample-label swaps.

## Developer checks

Run `python -m unittest tests.test_reduction_area tests.test_webapp_ui` and
`node tests/test_reduction_area_geometry.mjs`. Use only synthetic fixtures.
The backend validates geometry and recalculates area independently of the
browser. `tensile/analysis/reduction_area.py` owns durable records/calculation;
`tensile/ui/reduction_area_view.py` connects the popup to the project;
`web/static/tensile-ra-measure.js` owns drawing and the magnifier;
`web/static/tensile-ra-import.js` handles the native directory picker and sends
original files sequentially with an acknowledgement for each saved image.
