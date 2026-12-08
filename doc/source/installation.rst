.. _installation:

SimStack II Setup
=================

You need an activated account on a SimStack Server and a machine on which you
can run the Runner installer. Server owns MongoDB and object storage
credentials. The browser, Runner and workflow code use the SimStack API and
signed object URLs.

Connect a Runner
----------------

1. Open **Profile → Resources**, add or open a Runner and set its writable work
   directory. The resource name identifies this Runner when you launch a job.
2. Save the Runner and use the connection command displayed in its dialog.
   For an existing Runner, select **Show connect command**. Run the command
   on the machine that will execute the workflow.
3. Check that the Runner reports online in **Resources**. For scheduling and
   diagnostics, see **Latest Runner events** and **Slurm job status** on **Health**.

The command contains a one-use HTTPS enrollment token for this account and
resource. It expires after 10 minutes by default. The installer exchanges it
for a resource-scoped Runner token and installs the workspace Git SSH key on
the target machine. The Runner token lasts 365 days by default
(``RUNNER_TOKEN_EXPIRE_MINUTES`` on Server). The installer prints the path to
``runner.log``. The same directory contains ``credentials.json`` and the
``git/`` directory with the key and known host entries.

To rotate or revoke the Runner token, let active jobs finish and stop the
Runner on its host first. Rotation or revocation invalidates the existing
token immediately. Generate a fresh connection command to enroll again.

Publish and prepare a workflow
------------------------------

Open **Workflow repos** in the sidebar, then **Connect repository**. Check the Git
repository and tracked branch. To connect a private repository, register the
workspace's public SSH key with the Git host and verify the host key. Select
any Python groups needed for Server discovery and publish the checked commit.

**Workflow repos** shows preparation status for each Runner. The Runner fetches the
pinned Git source, selects the requested groups from the repository's
``pyproject.toml``, and prepares the environment with ``uv sync --locked``.
The cache is specific to the source, selected groups and installed Core.
Readiness confirms the Python environment. Install external scientific
programs on the Runner host and configure their commands as described in
:ref:`program-execution`.

In **Submit**, choose a workflow, configure its inputs, and select the Runner
and queue in **Launch**. The optional **Python packages** section starts with
the saved defaults for the selected version and Runner. Changes apply when
the job is launched. **Save as Runner default** also makes the selection the
starting point for future jobs. Existing jobs keep their recorded version and
package selection.

.. _configuration-file:

Manual Runner configuration
---------------------------

Use **Resources** to restart the managed Runner. To run it in the foreground
for maintenance, first stop that instance. Replace ``<slug>`` with the
directory name shown in the installer's log path:

.. code-block:: bash

   runner_dir="$HOME/.local/share/simstack/runners/<slug>"
   "$runner_dir/bin/simstack_write_sample_config"
   "$runner_dir/bin/simstack_runner" --credentials "$runner_dir/credentials.json" \
       --project-root "$runner_dir/runtime" --config "$PWD/simstack.toml"

The generated program section is a machine-local override. Use the enrolled
resource name for that section and configure scientific programs as needed.
Server supplies the resource's work directory and Python paths.
``SIMSTACK_RUNNER_WORKDIR`` overrides the work directory on this machine.

Python development sessions
---------------------------

Initialize ``context`` with ``server_url``, ``user_token`` and the selected
resource, or pass ``ServerAPI.for_user(server_url, user_token, resource=...)``
as ``server``. Use a user access token for this session. The
``create_model_table`` and ``create_node_table`` commands are local catalogue
inspection tools. Use repository publication in **Workflow repos** to install models and
nodes on Server.
