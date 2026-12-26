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

Edit the implementation files under `tensile/`. Only three historical Python
entry points remain: `tensile_workbench.py`, `tensile_startup.py` and
`tensile_core.py`. Existing notebooks and copied analysis projects use these.
The other 65 root wrappers have been removed.

Application code and tests import package paths directly. For older code loaded
through an entry point, importing `tensile` registers a small, lazy compatibility
resolver for historical internal names. It aliases real modules, preserving
monkey patches and historical worker class identities. The mapping lives in
`tensile/_module_map.py`; no environment install, `.pth` file or Python startup
hook is needed. Standalone scripts should import the canonical package paths,
or import `tensile` before using historical internal names. The namespace itself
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
