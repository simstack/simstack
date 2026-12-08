.. _database_migrations:

Database Migrations
===================

Database migrations are maintenance tasks for SimStack Server operators.
Use them for stored MongoDB changes such as field backfills, key renames,
embedded-model rewrites and index updates. Runner and workflow code use the
API. Keep the migration connection on the operator host.

Migration scope
---------------

Run ``server.migrations.run_workspace_migrations`` from a Server checkout or
the Server migration container. The tool reads ``CONNECTION_STRING`` from the
environment or the current directory's ``.env``. It checks that this connection
has the MongoDB ``root`` role on the ``admin`` database. A connection without
that role skips migration even when the command exits successfully. Verify
the selected database and migration state in the command output.

.. list-table::
   :header-rows: 1

   * - Scope
     - Target
   * - ``DATABASES``
     - One or more existing workspace databases named in ``--databases``.
   * - ``ALL``
     - Every non-reserved workspace database, excluding the central
       ``simstack`` database and MongoDB system databases.
   * - ``SERVER``
     - The central ``simstack`` database only.

Start with a test workspace. Review its migration state, apply pending
workspace migrations, and verify data using the API afterward.

.. code-block:: bash

   uv run python -m server.migrations.run_workspace_migrations \
     --scope DATABASES --databases my_test_user_db show

   uv run python -m server.migrations.run_workspace_migrations \
     --scope DATABASES --databases my_test_user_db migrate

After testing, select the intended scope explicitly. The optional Server
``db_migrations.yml`` Compose service defaults to ``--scope ALL migrate``.
Building it requires a reviewed Core wheel directory and its build identity,
supplied by ``SIMSTACK_CORE_WHEEL_DIR`` and ``SIMSTACK_CORE_BUILD``. To inspect
or migrate only the central database, set the scope to ``SERVER``:

.. code-block:: bash

   docker compose -f db_migrations.yml run --rm simstack-migrations \
     uv run --no-sync python -m server.migrations.run_workspace_migrations \
     --scope SERVER show

Adding a migration
------------------

1. Define the target schema and how to verify the change. Plan a backup or
   restore point before modifying production data.
2. Put workspace migrations under ``server/migrations/`` and central database
   migrations under ``server/migrations/application/``. Name the file
   ``YYYYMMDDHHMMSS_short_name.py``.
3. Set ``name`` to the file stem and choose ``dependencies`` in the same scope.
   Review the deployed migration state before running it.
4. Decide whether the old and new Server can share the schema. If they cannot,
   suspend writes for the migration and deploy the compatible Server before
   accepting work again.
5. Update only the affected collections and fields, validate unsupported
   source values, and log counts. Design for retry after a partial failure.
6. Verify a downgrade that preserves saved data, or describe forward-only
   recovery and restoration steps when reversal would discard information.

The examples below illustrate migration structure for new field changes. They
are independent of the migrations shipped in Server.

Example 1: Add Field - ResourceDefinition.is_enabled
----------------------------------------------------

Case: ``ResourceDefinition`` gets a new field ``is_enabled: bool = True`` and
old resource documents must receive the default.

Model change:

.. code-block:: python

   is_enabled: bool = True

Create ``server/migrations/20260527120000_resource_definition_is_enabled.py``:

.. code-block:: python

   """Backfill ResourceDefinition.is_enabled with True when missing."""
   from __future__ import annotations

   import logging

   name = "20260527120000_resource_definition_is_enabled"
   dependencies = ["20260527110000_previous_migration"]

   logger = logging.getLogger(__name__)
   MISSING_IS_ENABLED_QUERY = {"is_enabled": {"$exists": False}}


   def upgrade(db):
       resources_collection = db["resource_definition"]
       result = resources_collection.update_many(
           MISSING_IS_ENABLED_QUERY,
           {"$set": {"is_enabled": True}},
       )

       remaining_missing_count = resources_collection.count_documents(MISSING_IS_ENABLED_QUERY)
       if remaining_missing_count != 0:
           raise RuntimeError(
               f"[{name}] Expected 0 resources without is_enabled, found {remaining_missing_count}."
           )

       logger.info("[%s] Completed database=%s backfilled_resources=%s", name, db.name, result.modified_count)


   def downgrade(db):
       resources_collection = db["resource_definition"]
       result = resources_collection.update_many(
           {},
           {"$unset": {"is_enabled": ""}},
       )
       logger.info("[%s] Completed database=%s removed_is_enabled_field=%s", name, db.name, result.modified_count)

Example 2: Edit Field - QMInput.print_level Enum Rewrite
--------------------------------------------------------

Case: ``QMInput.print_level`` changes from legacy integers ``0``-``4`` to the
existing ``PrintLevel`` enum strings.

Model change:

.. code-block:: python

   print_level: PrintLevel = Field(
       PrintLevel.LOW,
       json_schema_extra={"description": "Print level for the calculation"},
   )

Create ``server/migrations/20260527121000_qm_input_print_level_enum.py``:

.. code-block:: python

   """Convert QMInput.print_level from legacy integers to PrintLevel strings."""
   from __future__ import annotations

   import logging

   name = "20260527121000_qm_input_print_level_enum"
   dependencies = ["20260527120000_resource_definition_is_enabled"]

   logger = logging.getLogger(__name__)

   PRINT_LEVEL_BY_INT = {
       0: "SILENT",
       1: "LOW",
       2: "MEDIUM",
       3: "HIGH",
       4: "EXTREME",
   }


   def upgrade(db):
       qm_inputs = db["qm_input"]
       migrated_count = 0

       for old_value, new_value in PRINT_LEVEL_BY_INT.items():
           result = qm_inputs.update_many(
               {"print_level": old_value},
               {"$set": {"print_level": new_value}},
           )
           migrated_count += result.modified_count

       remaining_legacy_count = qm_inputs.count_documents({"print_level": {"$type": "int"}})
       if remaining_legacy_count:
           raise RuntimeError(
               f"[{name}] Found {remaining_legacy_count} QMInput documents with unsupported integer print_level."
           )

       logger.info("[%s] database=%s migrated_print_levels=%s", name, db.name, migrated_count)


   def downgrade(db):
       qm_inputs = db["qm_input"]
       migrated_count = 0

       for old_value, new_value in PRINT_LEVEL_BY_INT.items():
           result = qm_inputs.update_many(
               {"print_level": new_value},
               {"$set": {"print_level": old_value}},
           )
           migrated_count += result.modified_count

       logger.info("[%s] database=%s downgraded_print_levels=%s", name, db.name, migrated_count)

Example 3: Delete Field - QMInput.name
--------------------------------------

Case: ``QMInput`` drops the legacy ``name`` field because the node title is the
single source of truth and old documents must stop storing the duplicate value.

Model change:

.. code-block:: python

   # Remove this field from QMInput
   name: Optional[str] = None

Create ``server/migrations/20260527122000_qm_input_remove_name.py``:

.. code-block:: python

   """Remove the legacy QMInput.name field."""
   from __future__ import annotations

   import logging

   name = "20260527122000_qm_input_remove_name"
   dependencies = ["20260527121000_qm_input_print_level_enum"]

   logger = logging.getLogger(__name__)
   NAME_EXISTS_QUERY = {"name": {"$exists": True}}


   def upgrade(db):
       qm_inputs = db["qm_input"]
       result = qm_inputs.update_many(NAME_EXISTS_QUERY, {"$unset": {"name": ""}})

       remaining_name_count = qm_inputs.count_documents(NAME_EXISTS_QUERY)
       if remaining_name_count != 0:
           raise RuntimeError(f"[{name}] Expected 0 QMInput documents with legacy name, found {remaining_name_count}.")

       logger.info("[%s] database=%s removed_legacy_name=%s", name, db.name, result.modified_count)


   def downgrade(db):
       raise RuntimeError(
           f"[{name}] Forward-only migration. Restore QMInput.name from backup if rollback is required."
       )

File payload migration
----------------------

Server provides ``server.migrations.inline_files`` for auditing legacy inline
file payloads and publishing verified file bytes to object storage. Run it
with ``--email`` for the workspace owner to inspect the migration. Add
``--apply`` only after checking the audit output and choosing the maintenance
window. Use the Server's MongoDB and object storage configuration on the
operator host.
