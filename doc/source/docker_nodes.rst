.. _docker_nodes:

Run Nodes in Docker or Apptainer
================================

A Runner can execute a workflow node in a container when its effective
execution settings enable Docker. Select the backend and image for that node
in the machine's program configuration. See :ref:`program-execution`.

Prepare the image
-----------------

- Install the external scientific executables and libraries required by the
  node. Match the platform and architecture of the execution machine.
- Provide the Python/Core environment expected by your Runner and workflow.
  If Runner selects a Python executable, it launches
  ``python -m simstack.core.run_node`` with task-specific arguments. For a
  Docker image that supplies its own entrypoint, accept those same arguments.
- Store image references in the resource's ``config.toml``, under the
  corresponding ``[<resource>.program.<node>]`` section. Set ``docker_image``
  and, if required, ``docker_cmd = "apptainer"``. Apptainer accepts SIF images
  and ``docker://`` references where supported by the cluster.

Connect and publish
-------------------

Enroll the Runner and publish the workflow's Git revision. Runner prepares
the pinned source and dependency selection, then makes the required source and
work directory available during execution. Credentials are supplied at runtime.
Keep MongoDB credentials, SSH keys and Runner tokens out of image layers and
repository files.

Enable Docker in Submit or in the matching path assignment. For a Slurm
allocation, choose the queue and set the scheduling parameters separately.
Check the task's logs in **Tasks** for missing images, incompatible Python
environments or missing scientific executables. Test the image with the same
backend, queue and resource that will run production jobs.
