# Microscope reduction in area

Open **Reduction in area** beside **Gauge reconstruction**. Measurements and
calibration live in the Workbench project; no separate spreadsheet is needed.

1. **Import folder** opens the browser's native directory picker. Supported
   images in its subfolders are imported as well. **Upload image** imports a
   single image; **Or import from a folder path** supports a local server path.
   Workbench keeps an original copy of every image, including its metadata.
2. Check the suggested specimen and image role. Filename matches are accepted
   only when unique. For example, `AB-1.jpg` matches AB specimen 1, and
   `AB-1-c.jpg` / `AB-1-c2.jpg` suggest its calibration image. Ambiguous names
   remain unassigned. You can change the association at any time.
3. On the calibration image, click three corners in perimeter order. The first
   side defines width and angle; the third sets perpendicular thickness.
   Three clicks save a rectangle. An optional fourth click converts the outline
   to the four clicked corners. Use **New outline** to start again.
4. Enter the known reference width and the independently known thickness check.
   The initial defaults are 7.5 mm and 4 mm, respectively; change them to the
   actual dimensions for the specimens being measured. Scale comes from width
   alone. The thickness check reports its discrepancy without rescaling either
   axis. Reuse calibration only with the same optical setup and image scale.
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

## Saved files and moving projects

The personal project JSON holds image identities, specimen links, calibration,
outline geometry, Undo history and selected specimen results. Original image
bytes are stored next to it in `<project-name>.images/reduction-area/`, named
by SHA-256 content hash. Reimporting the same image does not duplicate it.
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
