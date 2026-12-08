from django.utils import timezone

from .models import WorkflowTask


def create_task(
    *,
    tenant,
    entity_type,
    entity_id,
    task_type,
    title,
    role_name="",
    priority=WorkflowTask.Priority.NORMAL,
    due_at=None,
    payload=None,
    owner=None,
):
    return WorkflowTask.objects.create(
        tenant=tenant,
        entity_type=entity_type,
        entity_id=str(entity_id),
        task_type=task_type,
        title=title,
        role_name=role_name,
        owner=owner,
        priority=priority,
        due_at=due_at,
        payload=payload or {},
    )


def complete_entity_tasks(*, tenant, entity_type, entity_id, actor=None):
    now = timezone.now()
    tasks = WorkflowTask.objects.filter(
        tenant=tenant,
        entity_type=entity_type,
        entity_id=str(entity_id),
        status__in=[WorkflowTask.Status.OPEN, WorkflowTask.Status.CLAIMED],
    )
    for task in tasks:
        task.status = WorkflowTask.Status.DONE
        task.completed_at = now
        if actor is not None and task.owner_id is None:
            task.owner = actor
        task.save(update_fields=["status", "completed_at", "owner", "updated_at"])
    return tasks.count()


def claim_task(task, user):
    if task.status != WorkflowTask.Status.OPEN:
        return task
    task.status = WorkflowTask.Status.CLAIMED
    task.owner = user
    task.claimed_at = timezone.now()
    task.save(update_fields=["status", "owner", "claimed_at", "updated_at"])
    return task
