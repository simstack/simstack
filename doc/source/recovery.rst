.. _workflow-recovery:

Checkpoint Recovery
===================

A workflow can use a published checkpoint from a timed-out run to submit a
recovery child. The workflow decides which checkpoint to use, how to construct
the restart input and how much walltime to request. Keep checkpoints and other
recovery inputs in published outputs so they can be resolved on another Runner.

1. Look up the original run through ``context.server.tasks`` and resolve its
   scientific references through ``context.server.values``.
2. Call the workflow's calculator with ``recovery_of=original`` and the rebuilt
   input. Server pins the recovery child to the original repository revision.
3. After the recovery child succeeds, use
   ``await context.server.tasks.adopt_recovery_result(original, source, coordinator=coordinator)``
   when the workflow needs to adopt the recovery child's result.
   Server marks the original task completed with the adopted result and
   keeps the original timed-out attempt and its output snapshot.

Each execution has its own output snapshots. Use the task API for retries and
recovery so that lifecycle transitions and historical results remain auditable.
See :ref:`submitting-workflows` for Slurm launch settings.
