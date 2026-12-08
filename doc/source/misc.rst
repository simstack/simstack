Miscellaneous
=============

Customizing SimStack models
---------------------------

SimStack models use Pydantic for validation. Server owns their persistence.
The ``@simstack_model`` decorator enables additional UI features. A model can
provide ``json_schema`` and ``ui_schema`` to customize its form. See
:ref:`persisting_data` for model registration and storage.

The UI renders model forms with
`React JSON Schema Form <https://rjsf-team.github.io/react-jsonschema-form/>`_.
Artifact models can describe tables rendered by
`AG Grid <https://www.ag-grid.com/>`_ and charts rendered by
`AG Charts <https://charts.ag-grid.com/>`_.

Scientific publication and resolution
-------------------------------------

Use the execution context's scientific values API to publish and read
scientific records over HTTP:

* ``await context.server.values.publish_value(value)`` publishes a SimStack model.
* ``await context.server.values.get_value(ModelType, record_id)`` resolves a
  saved record and its references.
* ``await context.server.values.query_records(ModelType, ...)`` retrieves saved
  records by their declared model fields before resolving them.

For example, query up to 20 records with negative energy, lowest first:

.. code-block:: python

   records = await context.server.values.query_records(
       ModelType,
       filters=[{"field": "energy", "operator": "lt", "value": 0}],
       order_by=[{"field": "energy", "direction": "asc"}],
       limit=20,
   )

Filters combine with AND. Comparisons include ``eq``, ``ne``, ``lt``, ``lte``,
``gt``, ``gte``, ``in`` and ``not_in``. Server resolves declared field names
to their storage names. Use ``skip`` and ``limit`` for pagination.

Custom models can define ``async def prepare_publication(self)`` to normalize
scientific fields before publication and
``async def after_resolution(self)`` to rebuild local derived state after
references are resolved. Hooks run in the calling workflow or Python session
and should be safe to repeat. Set ``Field(exclude=True)`` on derived runtime
fields to keep them local.
