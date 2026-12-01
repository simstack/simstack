# Optional Python packages for workflow repositories

Declare optional groups under `[project.optional-dependencies]` in the workflow
repository's `pyproject.toml` and include them in `uv.lock`. This example
declares a group named `analysis`.

```toml
[project.optional-dependencies]
analysis = ["pandas"]
```

In **Profile > Workflow repositories**, review the verified Git commit. SimStack
offers the groups declared in that commit. Select the groups for Server
registration and for each Runner resource separately, then publish the version.
An empty selection installs only the required packages.

Server records the choices with the published revision and remembers the last
successful choices for that repository and branch. A branch without saved choices
starts with required packages only. Publishing the same commit with the same
effective choices reuses the version and saves the choices for that branch.

Automatic updates reuse the tracked branch's last successful choices. If a new
commit drops a selected group, SimStack blocks publication and keeps the active
version available. The update error names the group and identifies Server
registration or the affected Runner resource. Review the new commit and publish
with the groups it still declares.

Runner prepares the pinned revision using `uv sync --locked` with its saved
groups. Each runtime uses its revision's package choices, and new preparation
preserves environments still used by tasks. New API/S3 runtimes take their
selections from the published revision. The legacy `user_extra_config.toml` file
is no longer read for these runtimes.
