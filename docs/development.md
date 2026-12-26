# Source layout and compatibility

The application runs directly from its checkout or extracted release. No editable
package install, build step or new dependency is required.

| Directory | Responsibility |
|---|---|
| `tensile/app` | Workbench orchestration and startup |
| `tensile/analysis` | Fits, properties, fracture, hardening and scientific calculations |
| `tensile/data` | Import, specimen discovery, sources and identity moves |
| `tensile/storage` | Settings, variables, overrides, ordering and backups |
| `tensile/plotting` | Figure construction, colours, conversion and exports |
| `tensile/ui` | Controls, tables, review pages and inspectors |
| `tensile/runtime` | Background work, scheduling, caches and widget lifecycle |
| `web`, `macos`, `tools` | Existing web resources, native launcher and maintenance tools |

Edit the implementation files under `tensile/`. The old top-level `tensile_*.py`,
`workbench_project.py` and `workbench_backups.py` files are compatibility imports.
They alias the real modules, so legacy scripts, monkey patches and worker class
identities use the same objects. The mapping lives in `tensile/_module_map.py`.
Internal application imports use the package paths. The package namespace itself
does not import the scientific stack or construct a UI.

The standalone core is loaded into a separate module per workspace because its
plotting settings are mutable. A copied legacy core entry point keeps this
behaviour; it must never turn into a shared singleton. New installations load
`tensile/analysis/core.py` directly and verify that source when restoring a
background session.

`tensile.paths.APP_ROOT` locates existing resources and default settings relative
to the application folder, regardless of the current working directory. User
settings, source/output directories, notebook names, launcher entry points and
Python environment pointers keep their existing locations. Bootstrap and updater
scripts stay at their established root paths.

This reorganization can arrive through the normal updater or a Git fast-forward.
Dependencies and the environment tag are unchanged; an already compatible
installation does not need reinstalling or repairing for this source move.
Restart after updating so a running process does not mix revisions. Release ZIPs
include the package files through the existing tracked-file manifest builder.

Run the full synthetic checks with the supported Python environment:

```sh
python -W error::DeprecationWarning:traitlets.traitlets -m unittest discover -s tests -v
```

Test-owned workbenches, widgets and figures are released by `tests/widget_fixture.py`.
Keep scientific edge cases in the regular suite; share expensive render fixtures
where the same outputs can verify multiple independent requirements. Native
launcher integration remains in the desktop workflow.

The [implementation plan](../IMPLEMENTATION_PLAN.md) owns status and priorities.
