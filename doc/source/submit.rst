Submitting New Workflows
------------------------

Open **Submit** to launch a node from the selected project. The wizard has
three steps: **Choose workflow**, **Configure** and **Launch**.

Choose workflow
~~~~~~~~~~~~~~~

Browse the tree under **Select a workflow node**. The tree groups nodes by
their full Python function path. Use **Filter node models** to find a
package, module or function. Star an entry to add it to **Favorites**.

Select an entry under **Available Models** to continue. The picker shows
the active repository version, with the version number and Git SHA shown
separately where available. To publish a workflow that is missing from the
catalogue, use **Add new workflow** to open the repository connection flow.

Configure
~~~~~~~~~

Fill in the inputs required by the selected workflow. The form controls and
validation come from its model schemas. Use a configured input or workflow
template where available. An input template fills a single input. A workflow
template can restore the inputs and launch settings saved with it.

Use **Continue to Launch Review** after configuring the inputs. You can
return to **Configure** to review them before creating the job.

Launch
~~~~~~

Enter **Custom Name** and **Category** for this job. Those fields are sent
when you launch. Review **Execution parameters** and the **Execution
summary** before selecting **Launch workflow**.

* **Resource** selects the Runner. **Queue** selects how that Runner schedules
  the job. A Slurm queue exposes allocation fields and **Advanced Slurm
  options**.
* **Force rerun** requests execution even when results can be reused.
  **Recompute artifacts** requests a fresh computation of the artifacts.
* For a repository-backed workflow, expand **Python packages for
  <Runner>** to review the pinned version's optional dependency groups.
  Select **Required packages only** or **Select optional dependency groups**.
  The choices come from ``[project.optional-dependencies]`` in the
  repository's ``pyproject.toml``. An empty selection uses required packages
  only. The starting selection is the saved default for this version and
  Runner. Edits apply when this job is created. Use **Save as Runner
  default** only if you also want future launches to start from this
  selection. Package changes do not publish a new version.
* **Resource assignment rules** shows which rules apply to calls in the
  selected workflow. Review the call tree, edit rules in their dialogs, or
  import and export rule selections as ``node_rules.toml``. Launch saves
  pending rule edits before submitting. Resolve any launch warnings or
  confirm the displayed risk when prompted.

Follow the run in **Tasks**. SimStack records the pinned repository revision
and the effective Runner package settings with the run. Historical jobs
use their recorded definitions and settings even if the active version or
the Runner defaults have changed. Cached results are reused only when the
execution context is compatible.
