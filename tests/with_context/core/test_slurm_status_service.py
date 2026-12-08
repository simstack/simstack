import logging
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from simstack.core.context import context
from simstack.core.definitions import TaskStatus
from simstack.core.resources import allowed_resources
from simstack.core.services.slurm_status_service import (
    SlurmStatusService,
    resource_uses_slurm_queue,
)
from simstack.models import NodeRegistry
from simstack.models.parameters import Parameters, Resource
from simstack.models.resource_definition import ResourceDefinition
from simstack.models.slurm_info import SlurmInfo
from simstack.util.runner_utils import SqueueNotFoundError, SqueueQueryError, clean_slurm_info


async def _upsert_resource_definition(resource_str: str, queue: str) -> Resource:
    allowed_resources.add_resource(resource_str)
    existing = await context.db.find_one(
        ResourceDefinition, ResourceDefinition.resource_str == resource_str
    )
    if existing is None:
        await context.db.save(
            ResourceDefinition(
                resource_str=resource_str,
                workdir=f"/tmp/{resource_str}",
                hostname="localhost",
                queue=queue,
            )
        )
    else:
        existing.queue = queue
        await context.db.save(existing)
    return Resource(value=resource_str)


def _running_task(
    resource: str = "self",
    job_id: str = "12345",
    status: TaskStatus = TaskStatus.RUNNING,
) -> NodeRegistry:
    return NodeRegistry(
        name="hyperpolarizibility",
        status=status,
        function_hash="function-hash",
        arg_hash="arg-hash",
        func_mapping="hyperpolarizibility.workflows.hyperpolarizibility",
        parameters=Parameters(resource=resource),
        job_id=job_id,
    )


@pytest.mark.asyncio
async def test_resource_uses_slurm_queue_requires_slurm_definition(
    initialized_context,
):
    slurm_resource = await _upsert_resource_definition("slurm-host", "slurm-queue")
    default_resource = await _upsert_resource_definition("big1", "default")
    allowed_resources.add_resource("no-def")

    assert await resource_uses_slurm_queue(slurm_resource) is True
    assert await resource_uses_slurm_queue(default_resource) is False
    assert await resource_uses_slurm_queue(Resource(value="no-def")) is False


@pytest.mark.asyncio
async def test_slurm_status_skips_resources_without_slurm_queue(
    initialized_context, monkeypatch
):
    resource = await _upsert_resource_definition("big1", "default")
    await context.db.save(_running_task("big1"))
    clean = AsyncMock()
    monkeypatch.setattr(
        "simstack.core.services.slurm_status_service.clean_slurm_info", clean
    )

    await SlurmStatusService(resource, interval=60).execute()

    clean.assert_not_called()


@pytest.mark.asyncio
async def test_clean_slurm_info_is_silent_when_squeue_missing(
    initialized_context, monkeypatch, caplog
):
    caplog.set_level(logging.WARNING)
    monkeypatch.setattr(
        "simstack.util.runner_utils.subprocess.run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=127,
            stdout="",
            stderr="/bin/sh: 1: squeue: not found",
        ),
    )

    with pytest.raises(SqueueNotFoundError):
        await clean_slurm_info(Resource(value="self"))

    assert "Skipping slurm info cleanup" not in caplog.text
    assert "Error cleaning slurm info" not in caplog.text


@pytest.mark.asyncio
async def test_slurm_status_is_silent_when_squeue_missing(
    initialized_context, monkeypatch, caplog
):
    resource = await _upsert_resource_definition("slurm-host", "slurm-queue")
    task = await context.db.save(_running_task("slurm-host"))
    caplog.set_level(logging.WARNING)
    monkeypatch.setattr(
        "simstack.core.services.slurm_status_service.clean_slurm_info",
        AsyncMock(side_effect=SqueueNotFoundError("squeue is not available")),
    )

    await SlurmStatusService(resource, interval=60).execute()

    saved = await context.db.find_one(NodeRegistry, NodeRegistry.id == task.id)
    assert saved.status == TaskStatus.RUNNING
    assert saved.job_id == "12345"
    assert "Error checking Slurm status" not in caplog.text
    assert "squeue" not in caplog.text.lower()


@pytest.mark.asyncio
async def test_squeue_failure_does_not_mark_running_job_timeout(
    initialized_context, monkeypatch
):
    resource = await _upsert_resource_definition("self", "slurm-queue")
    task = await context.db.save(_running_task())
    monkeypatch.setattr(
        "simstack.core.services.slurm_status_service.clean_slurm_info",
        AsyncMock(),
    )

    def fail_squeue(job_id, task_id, query_resource):
        raise SqueueQueryError(f"squeue for job {job_id} timed out after 30s")

    monkeypatch.setattr(
        "simstack.core.services.slurm_status_service.get_job_info", fail_squeue
    )

    await SlurmStatusService(resource, interval=60).execute()

    saved = await context.db.find_one(NodeRegistry, NodeRegistry.id == task.id)
    assert saved.status == TaskStatus.RUNNING
    assert saved.job_id == "12345"


@pytest.mark.asyncio
async def test_successful_empty_queue_marks_running_job_timeout(
    initialized_context, monkeypatch
):
    resource = await _upsert_resource_definition("self", "slurm-queue")
    task = await context.db.save(_running_task())
    monkeypatch.setattr(
        "simstack.core.services.slurm_status_service.clean_slurm_info",
        AsyncMock(),
    )
    monkeypatch.setattr(
        "simstack.core.services.slurm_status_service.get_job_info",
        lambda *args, **kwargs: None,
    )

    await SlurmStatusService(resource, interval=60).execute()

    saved = await context.db.find_one(NodeRegistry, NodeRegistry.id == task.id)
    assert saved.status == TaskStatus.TIME_OUT
    assert saved.job_id is None
    assert saved.error == "SLURM job 12345 is no longer in the queue"


@pytest.mark.asyncio
async def test_invalid_job_id_marks_running_job_timeout(
    initialized_context, monkeypatch
):
    resource = await _upsert_resource_definition("self", "slurm-queue")
    task = await context.db.save(_running_task())
    monkeypatch.setattr(
        "simstack.core.services.slurm_status_service.clean_slurm_info",
        AsyncMock(),
    )

    def finished_job(*args, **kwargs):
        return SimpleNamespace(
            returncode=1,
            stdout="",
            stderr="squeue: error: Invalid job id specified",
        )

    monkeypatch.setattr("simstack.util.runner_utils.subprocess.run", finished_job)

    await SlurmStatusService(resource, interval=60).execute()

    saved = await context.db.find_one(NodeRegistry, NodeRegistry.id == task.id)
    assert saved.status == TaskStatus.TIME_OUT
    assert saved.job_id is None
    assert saved.error == "SLURM job 12345 is no longer in the queue"


@pytest.mark.asyncio
async def test_queued_job_is_marked_timeout_when_it_leaves_the_queue(
    initialized_context, monkeypatch
):
    resource = await _upsert_resource_definition("self", "slurm-queue")
    task = await context.db.save(_running_task(status=TaskStatus.SLURM_QUEUED))
    monkeypatch.setattr(
        "simstack.core.services.slurm_status_service.clean_slurm_info",
        AsyncMock(),
    )
    monkeypatch.setattr(
        "simstack.core.services.slurm_status_service.get_job_info",
        lambda *args, **kwargs: None,
    )

    await SlurmStatusService(resource, interval=60).execute()

    saved = await context.db.find_one(NodeRegistry, NodeRegistry.id == task.id)
    assert saved.status == TaskStatus.TIME_OUT
    assert saved.job_id is None
    assert saved.error == "SLURM job 12345 is no longer in the queue"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("TO", TaskStatus.TIME_OUT),
        ("F", TaskStatus.FAILED),
        ("OOM", TaskStatus.FAILED),
        ("CA", TaskStatus.FAILED),
        ("NF", TaskStatus.FAILED),
    ],
)
async def test_listed_terminal_state_closes_running_job(
    initialized_context, monkeypatch, code, expected
):
    resource = await _upsert_resource_definition("self", "slurm-queue")
    task = await context.db.save(_running_task())
    slurm_info = SlurmInfo(
        node_registry=task.id,
        resource=resource,
        job_id="12345",
        updated=datetime.now(),
        name="hyperpol",
        user="user",
        code=code,
        time="1:23",
        nodes=["node01"],
    )
    monkeypatch.setattr(
        "simstack.core.services.slurm_status_service.clean_slurm_info",
        AsyncMock(),
    )
    monkeypatch.setattr(
        "simstack.core.services.slurm_status_service.get_job_info",
        lambda *args, **kwargs: slurm_info,
    )

    await SlurmStatusService(resource, interval=60).execute()

    saved = await context.db.find_one(NodeRegistry, NodeRegistry.id == task.id)
    assert saved.status == expected
    assert saved.job_id is None
    assert saved.error == (
        f"SLURM job 12345 ended with state {code} while the task was running"
    )


@pytest.mark.asyncio
async def test_completed_task_is_not_overwritten_when_the_job_has_left(
    initialized_context, monkeypatch
):
    import asyncio

    import nest_asyncio

    resource = await _upsert_resource_definition("self", "slurm-queue")
    task = await context.db.save(_running_task())
    collection = context.db.get_collection(NodeRegistry)
    monkeypatch.setattr(
        "simstack.core.services.slurm_status_service.clean_slurm_info",
        AsyncMock(),
    )

    def complete_then_report_gone(job_id, task_id, query_resource):
        nest_asyncio.apply()

        async def mark_completed() -> None:
            await collection.update_one(
                {"_id": task.id},
                {
                    "$set": {
                        "status": TaskStatus.COMPLETED.value,
                        "error": "finished",
                    }
                },
            )

        asyncio.get_event_loop().run_until_complete(mark_completed())
        return None

    monkeypatch.setattr(
        "simstack.core.services.slurm_status_service.get_job_info",
        complete_then_report_gone,
    )

    await SlurmStatusService(resource, interval=60).execute()

    saved = await context.db.find_one(NodeRegistry, NodeRegistry.id == task.id)
    assert saved.status == TaskStatus.COMPLETED
    assert saved.job_id == "12345"
    assert saved.error == "finished"


@pytest.mark.asyncio
async def test_replacement_job_is_not_overwritten_when_the_previous_job_has_left(
    initialized_context, monkeypatch
):
    resource = await _upsert_resource_definition("self", "slurm-queue")
    task = await context.db.save(_running_task(job_id="12345"))
    collection = context.db.get_collection(NodeRegistry)
    original_find_one = context.db.find_one

    async def find_one_after_replacement_starts(model, *args, **kwargs):
        if model is SlurmInfo:
            await collection.update_one(
                {"_id": task.id}, {"$set": {"job_id": "67890"}}
            )
        return await original_find_one(model, *args, **kwargs)

    monkeypatch.setattr(
        "simstack.core.services.slurm_status_service.clean_slurm_info", AsyncMock()
    )
    monkeypatch.setattr(
        "simstack.core.services.slurm_status_service.get_job_info",
        lambda *args: None,
    )
    monkeypatch.setattr(context.db, "find_one", find_one_after_replacement_starts)

    await SlurmStatusService(resource, interval=60).execute()

    saved = await context.db.find_one(NodeRegistry, NodeRegistry.id == task.id)
    assert saved.status == TaskStatus.RUNNING
    assert saved.job_id == "67890"
    assert saved.error is None


@pytest.mark.asyncio
async def test_successful_squeue_keeps_running_job_and_stores_info(
    initialized_context, monkeypatch
):
    resource = await _upsert_resource_definition("self", "slurm-queue")
    task = await context.db.save(_running_task())
    slurm_info = SlurmInfo(
        node_registry=task.id,
        resource=resource,
        job_id="12345",
        updated=datetime.now(),
        name="hyperpol",
        user="user",
        code="R",
        time="1:23",
        nodes=["node01"],
    )
    monkeypatch.setattr(
        "simstack.core.services.slurm_status_service.clean_slurm_info",
        AsyncMock(),
    )
    monkeypatch.setattr(
        "simstack.core.services.slurm_status_service.get_job_info",
        lambda *args, **kwargs: slurm_info,
    )

    await SlurmStatusService(resource, interval=60).execute()

    saved = await context.db.find_one(NodeRegistry, NodeRegistry.id == task.id)
    stored = await context.db.find_one(SlurmInfo, SlurmInfo.job_id == "12345")
    assert saved.status == TaskStatus.RUNNING
    assert saved.job_id == "12345"
    assert stored is not None
    assert stored.code == "R"
    assert stored.time == "1:23"
