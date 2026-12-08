.. _program-execution:

Program Execution
=================

Configure Runner registration, its work directory and queue defaults in
**Profile → Resources**. These options control where SimStack runs a task.
The Python dependency groups selected for repository preparation determine
what is installed in its Python environment.

Use the repository's ``config.toml`` for scientific programs such as ORCA. It
provides commands, setup scripts and scratch paths for each resource. Managed
repository runs read the file from the pinned checkout. A machine-local
configuration supplied with ``--config`` can provide site-specific program
settings. Use the enrolled resource name for the TOML section so it matches
the resource selected for the run.

An active workflow can call the current resource configuration through
``context.resource_config``:

.. code-block:: python

   from simstack.core.context import context

   success = context.resource_config.run("orca", input_files, output_files)


ResourceConfig Class
--------------------

The ``ResourceConfig`` class is located in ``simstack.util.resource_config``.

.. autoclass:: simstack.util.resource_config.ResourceConfig
   :members:
   :undoc-members:
   :show-inheritance:

Initialization
~~~~~~~~~~~~~~

``ResourceConfig`` takes a configuration file or an existing directory
containing ``config.toml``, together with the resource name.

.. code-block:: python

   from pathlib import Path
   from simstack.util.resource_config import ResourceConfig

   config = ResourceConfig(Path("/path/to/project"), "local")
   config.program = "orca"
   

Methods
~~~~~~~

*   ``os``: Property that returns the operating system of the resource (defaults to "linux").
*   ``program``: Property to get or set the current program name.
*   ``setup(node_runner=None)``: Executes the setup scripts defined for the resource.
*   ``run(program_name, input_files=None, output_files=None, node_runner=None)``: Executes the configured command and stages files in temporary directories when requested.
*   ``get_program()``: Retrieves configuration for the current program.
*   ``get_setup_params()``: Retrieves setup configuration for the current resource.
*   ``get_postprocessing_params()``: Retrieves post-processing configuration.

Integration with NodeRunner
~~~~~~~~~~~~~~~~~~~~~~~~~~~

If a ``node_runner`` instance is passed to ``setup()`` or ``run()``, it will use ``node_runner.subprocess()`` to execute commands, which provides better logging and integration with SimStack's task management.

Config.toml Structure
---------------------

The ``config.toml`` file is organized by resource name. Each resource can have several sections:

General Resource Settings
~~~~~~~~~~~~~~~~~~~~~~~~~

.. code-block:: toml

   [resource_name]
   os = "linux"  # optional, defaults to "linux"

Setup Section
~~~~~~~~~~~~~

Contains scripts to be executed before any program run and configuration for temporary directories.

.. code-block:: toml

   [resource_name.setup]
   scripts = [
       "module load orca",
       "export MY_VAR=value"
   ]
   tmp_base_dir = "/path/to/scratch"

Set ``tmp_base_dir`` to a writable path on the execution host. Path
expressions can use environment variables, for example
``${TMPDIR:-/tmp/${USER}}``. The Slurm batch wrapper can supply per-task scratch
for each array member.

Post-processing Section
~~~~~~~~~~~~~~~~~~~~~~~

Contains settings for cleanup after execution.

.. code-block:: toml

   [resource_name.post-processing] # or [resource_name.postprocessing]
   scratch_cleanup = true

Program Section
~~~~~~~~~~~~~~~

Defines configuration for specific applications on the resource.

.. code-block:: toml

   [resource_name.program.orca]
   use_tmp = true
   run_command = "orca orca.inp > orca.out"
 

Example config.toml
~~~~~~~~~~~~~~~~~~~

.. code-block:: toml

   [local]
   os = "windows"

   [local.setup]
   scripts = ["set USER=%USERNAME%"]
   tmp_base_dir = "C:\\Temp"

   [local.program.orca]
   use_tmp = true
   run_command = "orca orca.inp > orca.out"
