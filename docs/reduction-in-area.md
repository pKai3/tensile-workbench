# Microscope reduction in area

Open **Reduction in area** beside **Gauge reconstruction**. Measurements and
calibration live in the Workbench project; no separate spreadsheet is needed.

1. **Import folder** opens the browser's native directory picker. Supported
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
3. On an image explicitly marked **Calibration**, click three corners in perimeter order. The first
   side defines width and angle; the third sets perpendicular thickness.
   Three clicks save a rectangle. An optional fourth click converts the outline
   to the four clicked corners. Use **New outline** to start again.
4. Enter the known reference width and the independently known thickness check.
   The initial defaults are 7.5 mm and 4 mm, respectively; change them to the
   actual dimensions for the specimens being measured. Scale comes from width
   alone. The thickness check reports its discrepancy without rescaling either
   axis. Calibration images are available across sample groups; assigning an
   image folder to a group does not restrict calibration choices. Reuse calibration
   only with the same optical setup and image scale.
5. On the fracture image, select a measured calibration and enter the initial
   gauge width and thickness (defaults: 4 mm and 4.5 mm). Trace the projected
   fracture outline in the same way. Width/thickness use opposite-edge averages
   for a free outline; its enclosed polygon area is used for RA, rather than
   multiplying those averages. No perspective or obliquity correction is applied.
6. **Use this result for specimen** publishes one reviewed measurement as the
   specimen variable **Reduction in area (%)**. Choosing a different image for
   that specimen replaces the published result. Later outline/calibration edits
   update that value; an invalid or incomplete measurement removes the value
   until it is valid again. Measurement changes do not recalculate tensile curves.

The calculation is `RA (%) = 100 × (1 − Af/A0)`, where
`Af = outline area in px² × (known width / reference width in px)²` and
`A0 = initial width × initial thickness`.

The thin dashed purple boundary leaves the specimen visible. Handles sit away
from the boundary; the magnifier tracks the actual corner, not the handle.
Preview defaults to **4×** and works while hovering before each click. Drag a
handle to refine or drag inside to move. **Undo** / **Ctrl+Z** / **⌘Z** steps
back through up to 50 saved outline edits per image, including clear operations;
during construction it removes the most recent corner. **Copy pixels** copies
just the two dimensions, separated by a tab, to two decimal places.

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
outline geometry, folder/group assignments, matching methods, Undo histories
and selected specimen results. Original image
bytes are stored next to it in `<project-name>.images/reduction-area/`, named
by SHA-256 content hash. Reimporting the same image does not duplicate it.
A folder reimport updates its folder path/membership to the current import,
including when a previously imported folder is now inside a selected parent.
Saved outlines, calibration links and explicit specimen selections are retained.
Automatic specimen matches are recalculated within the new folder assignment;
a published result whose specimen association changes must be selected again.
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
browser. `tensile_reduction_area.py` owns durable records/calculation;
`tensile_reduction_area_view.py` connects the popup to the project;
`web/static/tensile-ra-measure.js` owns drawing and the magnifier;
`web/static/tensile-ra-import.js` handles the native directory picker and sends
original files sequentially with an acknowledgement for each saved image.
