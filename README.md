# SimStack II

SimStack II runs Python workflows on local machines, remote Runners and Slurm clusters. This repository provides the Core package and Runner. The web application is split across the [Server](https://github.com/simstack/simstack-server) and [UI](https://github.com/simstack/simstack-ui) repositories.

## Run a workflow

1. Open **Profile → Resources → Connect Runner**. Save the resource and run the generated command on the machine that will execute jobs. The command exchanges a one-use enrollment token for a resource-scoped API token over HTTPS.
2. Open **Workflow repos → Connect repository**. Enter the Git clone URL and tracked branch. For a private SSH repository, grant the workspace public key read access and confirm the Git host's fingerprints. Select the Server discovery groups, then publish the verified commit.
3. Wait until the target Runner is ready for that version. Open **Submit**, choose a workflow, configure its inputs, then select the Runner and queue in **Launch**. For Slurm, set the requested runtime within the cluster's limits.
4. Open **Tasks** to inspect outcomes, logs and artifacts.

Server records one published version per repository and full Git SHA. A new SHA gets fresh model and node definitions, including when a helper or dependency changed. Submit lists the active versions. Historical tasks keep their pinned definitions and execution package selection.

## Author workflows and operate a deployment

- [Workflow authoring](doc/source/workflows.rst) explains node functions, data types, and publication. [Optional Python packages](doc/source/user_specified_optional_dependencies.md) covers discovery groups and Runner defaults.
- [Runner setup](doc/source/installation.rst) covers enrollment and the manual API-only template. Private Git dependencies and submodules need their own repository permissions and trusted host keys.
- [Runner and workflow SDK guide](doc/api_s3_runner.md) covers the API/S3 task boundary, typed values, artifacts and recovery. Server manages workspace databases and object storage. Runner uses the API and signed file transfers.
- [Server deployment](https://github.com/simstack/simstack-server) covers the Server configuration and workspace provisioning. [UI development](https://github.com/simstack/simstack-ui) covers the browser application.
- [Documentation build](doc/source/ci_pipeline.rst) describes the Sphinx sources, CI check and HTML shipped inside the Core wheel.

## Development workflow and versioning

This repository uses [Gitflow](https://nvie.com/posts/a-successful-git-branching-model/):

- `main` contains production releases.
- `develop` integrates changes for the next release.
- `feature-*`|`fix-*` branches start from and merge back into `develop`.
- `release-*` branches start from `develop`, then merge into both `develop` and `main`.
- `hotfix-*` branches start from `main`, then merge into both `main` and `develop`.
-  each `main` merge commit must have a version tag.

Releases follow [Semantic Versioning 2.0.0](https://semver.org/) using
`MAJOR.MINOR.PATCH`: increment `MAJOR` for incompatible API changes, `MINOR` for
backward-compatible functionality, and `PATCH` for backward-compatible bug fixes.

### Setting the version

The package version is derived from Git tags by `setuptools-scm`, as configured in
`pyproject.toml`; it is not maintained in a source file. Do not edit the generated
`src/simstack/_version.py`.

After the release branch has been merged into `main`, create and push an annotated
semantic-version tag. Pushing it triggers the PyPI release workflow.

```bash
git switch main
git tag -a vX.Y.Z -m "Release vX.Y.Z"
git push origin vX.Y.Z
```
