# Optional Python packages for workflow repositories

Declare optional groups under `[project.optional-dependencies]` in the workflow
repository's `pyproject.toml` and include them in `uv.lock`. This example
declares a group named `analysis`.

```toml
[project.optional-dependencies]
analysis = ["pandas"]
```

In **Workflow repos**, review the verified Git SHA. Choose the
groups Server needs to discover models and nodes and publish the version.
Server stores the effective groups on the version and each definition.
Discovery groups are read-only after publication. A helper-only change still
gets a new version and a fresh catalogue when you publish its commit.

Set Runner defaults in the published version's package dialog. Each version
and Runner has its own selection. In Submit, choose the Runner and expand the
Python packages section to see the same defaults. Your selection goes with
the job when you launch it. Select **Save as Runner default** to persist the
selection for that version and Runner. Clearing the selection
installs the required packages only. Either action keeps the repository
version and its definitions intact.

Each attempt uses its pinned commit and effective groups. Runner prepares
the environment before executing the job, and Server records the resolved
environment for result reuse. Rerunning a historical job uses its saved
settings even after the default changes.
