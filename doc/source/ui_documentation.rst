.. _using-gui-section:

Graphical User Interface
========================

Use the web interface to publish workflows, launch jobs and inspect their
results. Pick the current project in the sidebar before launching or looking
for a job in **Tasks**. On a narrow screen, use the menu button to open the
sidebar.

Main navigation
---------------

* **Submit** opens the workflow launch wizard.
* **Workflow repos** opens **Workflow repositories**, where you connect Git
  repositories and publish versions.
* **Tasks** lists runs in the selected project. Open a row to inspect the job.
* **Datasets** opens the Dataset Manager for structured data, pandas datasets
  and NumPy arrays.
* **Models** opens the Model Inspector.
* **Docs** opens this guide.
* **Profile** contains **Account**, **Projects** and **Resources**.
* **Health** opens the Health Dashboard.

Workflow repositories
---------------------

From **Workflow repos**, select **Connect repository**. **Add new workflow** in
**Submit** opens the same flow. Enter the Git clone URL and tracked branch.
For a private repository, grant the workspace SSH public key read access on
the Git host, including any private submodules and Git dependencies needed
by the workflow.

For the first publication, verify the Git source, choose **Manual** or
**Automatic** updates for the tracked branch and review any optional **Server
discovery groups** used to load model and node definitions. **Publish version**
registers that commit. In **Manage**, use **Recheck** to refresh the Git result
and **Save tracking** to persist a different branch or update mode.

Each repository has one published version per full Git commit SHA. A new SHA
gets a new version and a fresh catalogue even if only a helper or dependency
changed. The version number and full commit SHA appear separately. The
**Active** version supplies the current catalogue and **Version history**
lists the other published versions. The **Last run** column describes
execution recorded for that version. Use the Runner readiness indicators
to see whether a Runner has prepared the Python environment.

Open **Python packages** for a version to view the Server discovery groups
and edit the defaults for each Runner. The published discovery choices stay
read-only. Saving Runner defaults changes neither the published version nor
the number of model and node definitions. The same choices are available in
**Submit** for the selected version and Runner. See :ref:`registering` and
:doc:`installation` for the authoring and installation steps.

.. _submitting-workflows:

.. include:: submit.rst

Tasks and node details
----------------------

Use **Tasks** to search and filter runs, sort the table and expand a parent to
see its child tasks. **Custom name** and **Category** help identify related
jobs. Open a row to see **Node Data**, including the node, project, status,
and the repository version and SHA recorded for that run when available.
Opening or rerunning a historical job uses its saved repository revision
and recorded execution settings.

* **Inputs** shows values saved for this node.
* **Results** shows its saved outputs, including result charts where present.
* **Artifacts** shows generated tables and charts. Use **Open Artifact
  Editor** to inspect or run artifact mappings for this node. This can add
  tables or visualizations from existing results without rerunning the
  scientific workflow.
* **Info** lists files the workflow attached for viewing or download.
* **Logs** contains **Task** messages recorded during this task and
  **Account** entries from the last hour, including other tasks in the
  account. **Lifecycle** shows this task's registration, start and status
  events for ordinary accounts. Administrators instead see **Server**,
  which contains the last 100 lines from the Server process log.

To replot a line or scatter chart in Grace, choose **Export** →
**Download data (.xvg)**. See :ref:`chart_artifacts` for an example.

Datasets
--------

Open **Datasets** and choose **Datasets**, **Pandas Datasets** or **Numpy
Arrays**. In the first tab, select a dataset to inspect metadata, sections,
rows and row details. Use **Merge Selected** for compatible datasets with
the same structure and choose a download format where available. The pandas
tab can import CSV. The array tab can import NumPy or CSV files and preview
stored values. See :ref:`datasets` and :ref:`persisting_data`.

Model Inspector
---------------

Open **Models** to search by model name, full Python mapping, fields or node
usage. Filters help find models used by nodes or models with JSON or UI
schemas. A model appears once for its full Python path in each repository's
active catalogue. The catalogue opens with **Repository models** when
available. Choose **Built-in models** or **All models** to change the source.
Select the version and count in a model row to open **Version history**.
The history lists published definitions for the same model with the version
number and full Git SHA. Historical definitions stay available for saved runs.

Resources and Runner access
---------------------------

Open **Profile → Resources**. **Runner connection** is at the top. Select
**Connect Runner**, enter the **Resource string (Runner name)**, hostname,
queue and working directory, then save the Runner. Copy the one-time command
to the Runner host. In the row's **Manage** dialog, use **Show connect
command** when connecting an existing Runner. See :doc:`installation` for
the setup and manual Runner launch.

The command expires at the time shown alongside it and can be used once.
It exchanges an enrollment token, which lasts 10 minutes by default, for
Runner API credentials. In **Manage → Additional settings → Runner access
token**, the issued and expiry times and last four characters identify the
Runner token. A new Runner token lasts 365 days by default. Allow active
jobs to finish and stop the Runner before rotating or revoking its token.
The old credential loses API access as soon as the change takes effect.

The **Runners** table shows five rows per page, the default resource and a
summary of each Runner's connection status. **Manage** shows heartbeat
details and scheduling status. Use **Pause new tasks** to keep running jobs
active while blocking new ones, **Resume tasks** to accept jobs again or
**Restart Runner** to request a restart. **Upload JSON** and **Export JSON**
are below the table. The **Download TOML template** action at the bottom of
the dialog provides a manual config with the API URL and a token placeholder.

Resource assignments
~~~~~~~~~~~~~~~~~~~~

The **Resource assignments** table is below the Runner list. Add or edit a
rule in its dialog, or use the add-rule action on a Runner's row to
preselect that Runner. Each rule has one target Runner or ``self`` to keep
the child in its current execution context. For a named Runner, rules can
also override the queue and Slurm settings. Several rules can target the
same Runner.

Use a known node from the suggested paths or type your own pattern with
``*``. More specific patterns take precedence, so ``master.*.gaussian``
matches ahead of ``*.gaussian``. Use the switch in each row to enable or
disable that rule. The change is saved immediately. Filter the list with
**All**, **Enabled** or **Disabled**. In **Submit → Launch**, the
workflow's call tree and rule table show which rules apply to the selected
workflow. See :doc:`resource_config` for program-level configuration.

Health Dashboard
----------------

* **Latest Runner events** shows recent heartbeats and lifecycle reports.
  Any displayed Runner Git status describes the Runner's own local project
  checkout. To verify the workflow commit prepared or used for a run, check
  **Workflow repos** or that task's details.
* **Slurm job status** shows scheduler information reported by Runners.
* **Operational logs → Latest run lifecycle** shows Server-recorded
  registration, start and status events for your most recent run. For
  administrators, **Server process log** shows the latest 200 Server log
  lines instead.
* **Operational logs → Recent account logs** shows entries for your account
  from the last hour, including other tasks.

For a stopped or unreachable Runner, inspect its local ``runner.log`` on the
Runner host. The installer prints its path. For a specific task, start with
the **Logs** section of **Node Data**.

Account
-------

Use **Profile → Account** to view the account status, change your password
or see whether your workspace is provisioned. An administrator provisions
workspace storage. The browser and Runners use the SimStack API.

.. _writing-gui-section:

Exposing Workflows in the GUI
-----------------------------

Concept
~~~~~~~

SimStack generates the workflow form from its model schemas. The workflow
author controls fields, tables and plots in Python. See :ref:`model-appearance`
for schema customization and :doc:`architecture` for the deployment.

The workflow developer customizes the appearance of workflows for submission,
data analysis and data visualization using three main mechanisms:

* `React JSON Schema Form <https://rjsf-team.github.io/react-jsonschema-form/>`_
* `AG-Grid <https://www.ag-grid.com/>`_ is used to generate interactive tables (via Artifacts)
* `AG-Charts <https://charts.ag-grid.com/>`_ is used to generate interactive graphs (via Artifacts)

Customizing SimStack Models
~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. note:: General information about Simstack models

The JSON Schema and UI Schema are used to define the structure and appearance of forms in the GUI. The JSON Schema defines the data structure, while the UI Schema controls how the form is rendered.

**JSON Schema Example:**

.. code-block:: json

    {
      "type": "object",
      "required": ["name", "resource"],
      "properties": {
        "name": {
          "type": "string",
          "title": "Workflow Name"
        },
        "resource": {
          "type": "string",
          "title": "Computational Resource",
          "enum": ["local", "cluster", "cloud"]
        },
        "parameters": {
          "type": "object",
          "properties": {
            "iterations": {
              "type": "integer",
              "minimum": 1,
              "maximum": 1000,
              "default": 100,
              "title": "Number of Iterations"
            }
          }
        }
      }
    }

**UI Schema Example:**

.. code-block:: json

    {
      "resource": {
        "ui:widget": "select"
      },
      "parameters": {
        "iterations": {
          "ui:widget": "range"
        }
      }
    }

These schemas are used to generate dynamic forms for workflow submission and editing.