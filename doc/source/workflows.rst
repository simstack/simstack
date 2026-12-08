.. _workflows:

Workflows
=========

.. note::

    This section is intended for workflow developers but also helpful to users. A more detailed how-to for nodes is given in :ref:`developer_guide`

From Python to Workflows
------------------------

The following section is intended to guide developers who are familiar with python to transform their code
into Simstack II. We will introduce the concepts step by step, starting with a simple python "workflow".
Workflows are comprised of nodes, which are implemented as python functions.  


.. code-block:: python

    def adder(arg1: float, arg2: float) -> float:
        return arg1 + arg2

    def multiplier(arg1: float, arg2: float) -> float:
        return arg1 * arg2

    def add_multiply_python(arg1: float, arg2: float, arg3: float) -> float:
        add_result = adder(arg1, arg2) 
        multiply_result = multiplier(add_result, arg3)
        return multiply_result


In this code we have three nodes, `adder`, `multiplier`, and `add_multiply_python`. The first two nodes are simple
functions, the last function nests the 2 simple functions, making this function a template for a workflow.

To transform this code into a Simstack II workflow, we want to introduce minimal changes to the code above to accomplish
the following:

* One or more of the functions should be visible and startable in the GUI
* The results of the nodes should be persisted in the database and visible in the GUI
* The nodes should be executable on remote resources

To achieve this, we need to make the following changes in the code:

* decorate the functions that should be visible in the GUI with the `@node` decorator
* ensure that all input and output types of the nodes are registered SimStack domain Models
* specify where the nodes should be executed

For the specific example above the code looks as follows:

.. code-block:: python

    @node(parameters=Parameters(resource="my-remote-host", queue="slurm-queue"))
    def adder(arg1: FloatData, arg2: FloatData, **kwargs) -> FloatData:
        return FloatData(field_name="adder_result", value=arg1.value + arg2.value)

    @node(parameters=Parameters(resource="my-remote-host", queue="default"))
    def multiplier(arg1: FloatData, arg2: FloatData, **kwargs) -> FloatData:
        return FloatData(field_name="multiplier_result", value=arg1.value * arg2.value)

    @node
    def add_multiply_python(arg1: FloatData, arg2: FloatData, arg3: FloatData, **kwargs) -> FloatData:
        add_result = adder(arg1, arg2, **kwargs)  # note passing the kwargs!!!!
        multiply_result = multiplier(add_result, arg3, **kwargs)
        return multiply_result

The first thing you notice is that the datatypes have changed. Since int, floats etc appear a lot, Simstack provides 
models for these types (see: :mod:`simstack.models.base_types`).

The @node decorator embeds the simple python functions into a complex workflow class
(see: :func:`simstack.core.node.node` in module: :mod:`simstack.core.node`).

Publish the workflow repository under **Workflow repos** so **Submit** can
find the node functions and their model schemas. See :ref:`registering` and
:ref:`submitting-workflows`.

In this example, a Runner named ``my-remote-host`` runs ``adder`` through
Slurm and ``multiplier`` directly. The top-level workflow uses the resource
selected at launch. Resource assignment rules can route individual child calls.

.. important::

   - Define node functions at stable, importable Python paths.
   - Accept ``**kwargs`` and pass it to any nested node calls so that parent
     execution and workflow context are preserved.
   - Use SimStack domain models for inputs and structured outputs. Declare the
     types in the function signature so discovery can publish their schemas.
   - Publish the Git revision before looking for a node or model in the UI.

Beyond that nodes functions are normal python functions which can use the full flexibility of python.
The can call other functions or other nodes, but should **avoid "closures"**, such as global variables.
For this reason, node function should **not be class members** unless they are class members of a SimStack domain model.

You can consult the documentation of this class to understand how this works but this is not required to write
workflows.

The choice, whether a function is a "normal" function or a node is influenced
by the following considerations:

- Only nodes are visible in the GUI
- only nodes can be executed automatically on remote resources
- in principle nodes can call normal functions which can call nodes, as long as the \*\*kwargs
  are passed correctly

Return Types
~~~~~~~~~~~~

Return typed SimStack domain models for scientific values other nodes need
to consume. Use file references for binary or native program outputs that
downstream nodes need to retrieve. Server persists the result metadata and
stores published file bytes in object storage. See :ref:`persisting_data`.

A node can return a domain model, a ``SimstackResult`` such as ``NodeRunner``,
or a boolean that signals success or failure.

NodeRunner results, files and logs
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

SimStack passes a :class:`~simstack.core.node_runner.NodeRunner` in
``kwargs["node_runner"]``. Assign result models as named attributes.
Append output files to ``files`` and diagnostic files to ``info_files``.
The runtime publishes those values for the execution.

.. code-block:: python

    from simstack.core.node import node
    from simstack.core.simstack_result import SimstackResult
    from simstack.models.files import FileStack

    @node
    async def collect_program_output(**kwargs) -> SimstackResult:
        runner = kwargs["node_runner"]
        runner.files.append(FileStack.from_local_file("result.dat"))
        await runner.make_info_files("program.log", "*.out")
        return runner.succeed("Collected program output")

The example assumes the files were produced in the task's working directory.
Call ``runner.info(...)`` or the corresponding log level to associate a message
with the task. Runner sends logs through the Server API and **Tasks** displays
entries for the selected run. The same helper offers
:meth:`~simstack.core.node_runner.NodeRunner.subprocess` for executing external
programs and collecting their output.

Pass ``**kwargs`` when invoking child nodes so their task and parent context
are carried along.

Node Decorator Arguments
~~~~~~~~~~~~~~~~~~~~~~~~
The node decorator may have arguments.

- Parameters: :class:`simstack.models.Parameters` where and how shall the node
  be executed
- force_rerun: force execution of the node, but not the children
- recompute artifacts: without executing the node or its children recompute
  all artifacts.

Use :class:`~simstack.models.parameters.Parameters` to set the resource,
queue and Slurm options. A resource name refers to a Runner in the workspace.
Use ``self`` to keep a child in the calling node's execution context.
Queue ``default`` runs directly on the selected resource. Queue
``slurm-queue`` submits through Slurm and uses the
:class:`~simstack.models.parameters.SlurmParameters` value provided in
``slurm_parameters``.

Set ``SlurmParameters(array="0-9%2")`` to submit ten native array elements
and run up to two at once. The node can read its index from
``SLURM_ARRAY_TASK_ID``. Each element has a child task with its own results,
logs and scratch directory. After every element succeeds, the workflow receives
the lowest-index element's result with the node's usual return type.
An element failure makes the group fail once the other elements finish.

When specifying parameters in the @node decoration, the developer should
specify sensible default parameters for node execution. These can be overwritten
on-the-fly when calling the node:

.. code-block:: python

    @node(parameters=Parameters(resource="standard-resource",
    queue="slurm-queue"))
    def some_node(*args,**kwargs):
        .....


    def calling_function():
        # we are already in a slurm job, we dont want to start another
        # this node will run on the same resource
        some_node(*args,parameters=Parameters(resource="self"))


Node Execution
--------------

The ``@node`` decorator sends calls through SimStack's execution layer. The
Server resolves execution routing and looks for compatible prior results using
the node, inputs, code and environment identity. Selecting **Force rerun**
bypasses result reuse. Compatible in-progress work can be shared when its
execution route matches.

The Runner executes the admitted task and records progress and results through
the Server API. Scientific outputs can include structured models and file
references. See :ref:`persisting_data` and :ref:`workflow-recovery`.

Remote Execution
~~~~~~~~~~~~~~~~

Connect a Runner on each execution machine using **Profile → Resources**.
Publish code updates through **Workflow repos**. Server requests preparation
of the pinned Git revision and selected dependency groups. Runner reports
readiness for the resolved environment, and running tasks retain their original
revision and environment.

For a Slurm job, select ``slurm-queue`` and set **Maximum Runtime** for the required
walltime within the partition or QoS limits. That setting is passed to the
scheduler as ``--time``.

.. _registering:

Registering Models and Nodes
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Server owns database access and publishes a model/node catalogue for each
approved repository revision. Runner loads scientific values through
``context.server.values`` and changes task state through
``context.server.tasks``. Models, references, properties and serialization
perform no implicit I/O; there is no Runner database facade or model ``save``
hook.

Workflow classes can be resolved dynamically from the approved catalogue with
``await import_class(mapping, context.server.values)``. Use
``publish_value``/``publish_values`` to publish scientific graphs and
``get_value``/``resolve_values`` to load typed references. Named operations
such as dataset queries and artifact replacement keep storage decisions on
Server.

The local recursive builders in ``simstack.tables.model_table`` and
``simstack.tables.node_table`` collect descriptors from the configured paths.
Server registers the resulting catalogue; running a builder locally does not
write a database.


Troubleshooting
~~~~~~~~~~~~~~~

- **A workflow is missing in Submit.** Check that the selected commit is
  published and active. Check the Server discovery groups if the package
  could not be imported. Confirm that the node and model paths are importable.
- **A Runner is waiting or preparation failed.** Check the resource's readiness
  in **Workflow repos** and its heartbeat in **Resources**. Check read access
  to private repositories, submodules and dependencies, host trust, and the
  committed ``uv.lock`` for packaged workflows.
- **A child executes on an unexpected resource.** Check the matching path
  rules and the node's routing settings. A more specific path pattern wins.
- **A node fails before running scientific code.** Check that nested calls
  pass ``**kwargs`` and modules can be imported from the pinned environment.
