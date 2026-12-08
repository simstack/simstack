import logging
from datetime import datetime

from simstack.core.context import context
from simstack.core.definitions import TaskStatus
from simstack.models import NodeRegistry
from simstack.models.parameters import Queue, Resource
from simstack.models.resource_definition import ResourceDefinition
from simstack.models.slurm_info import SlurmInfo
from simstack.util.runner_utils import (
    SqueueNotFoundError,
    SqueueQueryError,
    get_job_info,
    clean_slurm_info,
)
from simstack.core.services.base_service import BaseService

logger = logging.getLogger("NodeRunner")

# Statuses that still belong to a live Slurm submission. A job that leaves the
# queue in one of these states ended without the node recording completion.
_OPEN_SLURM_STATUSES = (
    TaskStatus.RUNNING,
    TaskStatus.SLURM_QUEUED,
    TaskStatus.SLURM_RUNNING,
)

# squeue state codes that mean the allocation is already over. Short codes are
# the default ST column; long names appear when the site format uses %T.
# COMPLETED is included because the batch script exits 0 from the pre-timeout
# SIGUSR1 handler, so a wall-time wind-down is not always state TIMEOUT.
_TERMINAL_SQUEUE_CODES = {
    "TO": TaskStatus.TIME_OUT,
    "TIMEOUT": TaskStatus.TIME_OUT,
    "DL": TaskStatus.TIME_OUT,
    "DEADLINE": TaskStatus.TIME_OUT,
    "CD": TaskStatus.TIME_OUT,
    "COMPLETED": TaskStatus.TIME_OUT,
    "BF": TaskStatus.FAILED,
    "BOOT_FAIL": TaskStatus.FAILED,
    "CA": TaskStatus.FAILED,
    "CANCELLED": TaskStatus.FAILED,
    "F": TaskStatus.FAILED,
    "FAILED": TaskStatus.FAILED,
    "NF": TaskStatus.FAILED,
    "NODE_FAIL": TaskStatus.FAILED,
    "OOM": TaskStatus.FAILED,
    "OUT_OF_MEMORY": TaskStatus.FAILED,
    "PR": TaskStatus.FAILED,
    "PREEMPTED": TaskStatus.FAILED,
    "RV": TaskStatus.FAILED,
    "REVOKED": TaskStatus.FAILED,
    "SE": TaskStatus.FAILED,
    "SPECIAL_EXIT": TaskStatus.FAILED,
}


async def resource_uses_slurm_queue(resource: Resource) -> bool:
    resource_def = await context.db.find_one(
        ResourceDefinition,
        ResourceDefinition.resource_str == str(resource),
    )
    return resource_def is not None and resource_def.queue == Queue.SLURM_QUEUE


class SlurmStatusService(BaseService):
    """Poll ``squeue`` for this resource and close tasks whose Slurm jobs ended.

    A missing ``squeue`` binary or a failed probe (controller down, command
    timeout, unexpected output) leaves the task unchanged. A job that is no
    longer listed, or that is listed in a terminal state, is recorded as
    ``timeout`` or ``failed`` while the task is still running or queued.
    """

    def __init__(self, resource: Resource, interval: int) -> None:
        super().__init__("SlurmStatus", resource, interval)
        self._resource_name = str(resource)

    async def execute(self) -> None:
        try:
            if not await resource_uses_slurm_queue(self._resource):
                return
            # logger.info(f"Running clean_slurm_info for {self._resource} and user {self._username}")
            await clean_slurm_info(self._resource, user=self._username)

            running_tasks = await context.db.find(
                NodeRegistry,
                (NodeRegistry.status == TaskStatus.RUNNING)
                & (NodeRegistry.parameters.resource == self._resource),
            )
            queued_tasks = await context.db.find(
                NodeRegistry,
                (NodeRegistry.status == TaskStatus.SLURM_QUEUED)
                & (NodeRegistry.parameters.resource == self._resource),
            )
            slurm_running_tasks = await context.db.find(
                NodeRegistry,
                (NodeRegistry.status == TaskStatus.SLURM_RUNNING)
                & (NodeRegistry.parameters.resource == self._resource),
            )
            # logger.info(f"Checking Slurm status for {len(running_tasks)} running jobs on resource {self._resource}")

            watched = (
                list(running_tasks) + list(queued_tasks) + list(slurm_running_tasks)
            )
            for task in watched:
                if task.job_id is None:
                    continue
                try:
                    slurm_info = get_job_info(
                        task.job_id, task.id, Resource(value=self._resource_name)
                    )
                except SqueueNotFoundError:
                    return
                except SqueueQueryError as exc:
                    logger.warning(
                        "squeue failed for job %s (task %s); leaving status %s unchanged: %s",
                        task.job_id,
                        task.id,
                        task.status,
                        exc,
                    )
                    continue
                slurm_entry = await context.db.find_one(
                    SlurmInfo, SlurmInfo.job_id == task.job_id
                )
                ended_status = (
                    _TERMINAL_SQUEUE_CODES.get(slurm_info.code)
                    if slurm_info is not None
                    else None
                )
                if slurm_info is not None and ended_status is None:
                    if slurm_entry:
                        slurm_entry.code = slurm_info.code
                        slurm_entry.time = slurm_info.time
                        slurm_entry.updated = datetime.now()
                        await context.db.save(slurm_entry)
                    else:
                        await context.db.save(slurm_info)
                    continue
                if slurm_entry:
                    await context.db.delete(slurm_entry)
                if slurm_info is None:
                    ended_status = TaskStatus.TIME_OUT
                    error = f"SLURM job {task.job_id} is no longer in the queue"
                elif ended_status is None:
                    raise ValueError(
                        f"SLURM job {task.job_id} is still listed with state "
                        f"{slurm_info.code}, which is not a terminal state"
                    )
                else:
                    error = (
                        f"SLURM job {task.job_id} ended with state "
                        f"{slurm_info.code} while the task was {task.status.value}"
                    )
                collection = context.db.get_collection(NodeRegistry)
                updated = await collection.find_one_and_update(
                    {
                        "_id": task.id,
                        "job_id": task.job_id,
                        "status": {
                            "$in": [status.value for status in _OPEN_SLURM_STATUSES]
                        },
                    },
                    {
                        "$set": {
                            "status": ended_status.value,
                            "job_id": None,
                            "error": error,
                        }
                    },
                )
                if updated is None:
                    logger.info(
                        "task_id: %s status or job id changed before SLURM end state %s "
                        "could be recorded (%s)",
                        task.id,
                        ended_status.value,
                        error,
                    )
                    continue
                logger.error("task_id: %s %s", task.id, error)

        except SqueueNotFoundError:
            return
        except Exception as e:
            logger.exception(f"Error checking Slurm status: {e}")
            raise e
