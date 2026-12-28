"""Thread directory and target screening template persistence backed by BaseStore."""

from datetime import UTC, datetime
from itertools import count
from typing import Literal
from uuid import UUID

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.store.base import BaseStore, Item
from pydantic import BaseModel, ConfigDict, Field

from agent.templates import NonBlank, ScreeningTemplate, normalize_target_key
from mcp_servers.chem.models import DatasetId, LipinskiThresholds
from sandbox.artifacts import delete_thread_artifacts

from .schemas import UserId

type ThreadStatus = Literal["idle", "running", "awaiting_approval", "error"]
THREADS_KIND = "threads"
TEMPLATES_KIND = "templates"
DEFAULT_THREAD_TITLE = "新会话"
_MAX_DERIVED_TITLE = 42


class ThreadSummary(BaseModel):
    """Metadata for one conversation thread listed in the workbench sidebar."""

    thread_id: UUID
    user_id: UserId
    title: NonBlank
    custom_title: bool = False
    status: ThreadStatus = "idle"
    dataset_id: DatasetId | None = None
    created_at: datetime
    updated_at: datetime


class ThreadListResponse(BaseModel):
    """User-scoped conversation threads ordered by most recently updated."""

    threads: list[ThreadSummary]


class CreateThreadRequest(BaseModel):
    """Optional metadata when creating a new conversation thread."""

    model_config = ConfigDict(extra="forbid")

    user_id: UserId = "default"
    title: NonBlank | None = Field(default=None, max_length=120)


class UpdateThreadRequest(BaseModel):
    """Rename a user's conversation thread."""

    model_config = ConfigDict(extra="forbid")

    user_id: UserId = "default"
    title: NonBlank = Field(max_length=120)


class TemplateRecord(ScreeningTemplate):
    """One saved target screening template with its last-modified timestamp."""

    updated_at: datetime


class TemplateListResponse(BaseModel):
    """All screening templates saved for one user."""

    templates: list[TemplateRecord]


class TemplateUpsertRequest(BaseModel):
    """Create or replace Lipinski thresholds and search terms for one target."""

    model_config = ConfigDict(extra="forbid")

    thresholds: LipinskiThresholds
    search_terms: list[NonBlank] = Field(default_factory=list)


def derive_thread_title(message: str) -> str:
    """Create a concise sidebar title from the first non-empty line of a prompt."""
    first_line = next(
        (line.strip() for line in message.splitlines() if line.strip()), ""
    )
    compact = " ".join(first_line.split())
    if not compact:
        return DEFAULT_THREAD_TITLE
    if len(compact) <= _MAX_DERIVED_TITLE:
        return compact
    return compact[: _MAX_DERIVED_TITLE - 1] + "…"


async def _all_items(store: BaseStore, namespace: tuple[str, ...]) -> list[Item]:
    items: list[Item] = []
    page_size = 100
    for offset in count(0, page_size):
        batch = await store.asearch(namespace, limit=page_size, offset=offset)
        items.extend(item for item in batch if item.namespace == namespace)
        if len(batch) < page_size:
            break
    return items


async def list_threads(
    store: BaseStore, user_id: str, *, limit: int = 100
) -> ThreadListResponse:
    """List threads owned by user_id, newest activity first."""
    items = await _all_items(store, (user_id, THREADS_KIND))
    threads = [ThreadSummary.model_validate(item.value) for item in items]
    threads.sort(key=lambda row: (row.updated_at, str(row.thread_id)), reverse=True)
    return ThreadListResponse(threads=threads[:limit])


async def create_thread_record(
    store: BaseStore,
    user_id: str,
    thread_id: UUID,
    *,
    title: str | None = None,
) -> ThreadSummary:
    """Insert initial metadata for a newly created thread."""
    now = datetime.now(UTC)
    record = ThreadSummary(
        thread_id=thread_id,
        user_id=user_id,
        title=DEFAULT_THREAD_TITLE if title is None else title,
        custom_title=title is not None,
        status="idle",
        created_at=now,
        updated_at=now,
    )
    await store.aput(
        (user_id, THREADS_KIND), str(thread_id), record.model_dump(mode="json")
    )
    return record


async def touch_thread_record(
    store: BaseStore,
    user_id: str,
    thread_id: UUID,
    *,
    status: ThreadStatus,
    message: str | None = None,
    dataset_id: DatasetId | None = None,
) -> ThreadSummary:
    """Create or update a thread's status, timestamp, and auto-derived title."""
    namespace = (user_id, THREADS_KIND)
    key = str(thread_id)
    now = datetime.now(UTC)
    existing = await store.aget(namespace, key)
    if existing is None:
        record = ThreadSummary(
            thread_id=thread_id,
            user_id=user_id,
            title=DEFAULT_THREAD_TITLE
            if message is None
            else derive_thread_title(message),
            custom_title=False,
            status=status,
            dataset_id=dataset_id,
            created_at=now,
            updated_at=now,
        )
    else:
        previous = ThreadSummary.model_validate(existing.value)
        title = previous.title
        if (
            not previous.custom_title
            and previous.title == DEFAULT_THREAD_TITLE
            and message is not None
        ):
            title = derive_thread_title(message)
        record = previous.model_copy(
            update={
                "title": title,
                "status": status,
                "dataset_id": previous.dataset_id if dataset_id is None else dataset_id,
                "updated_at": now,
            }
        )
    await store.aput(namespace, key, record.model_dump(mode="json"))
    return record


async def rename_thread_record(
    store: BaseStore, user_id: str, thread_id: UUID, title: str
) -> ThreadSummary | None:
    """Update a thread's custom title; return None when not owned by user_id."""
    namespace = (user_id, THREADS_KIND)
    key = str(thread_id)
    existing = await store.aget(namespace, key)
    if existing is None:
        return None
    previous = ThreadSummary.model_validate(existing.value)
    updated = previous.model_copy(
        update={"title": title, "custom_title": True, "updated_at": datetime.now(UTC)}
    )
    await store.aput(namespace, key, updated.model_dump(mode="json"))
    return updated


async def delete_thread_record(
    store: BaseStore,
    user_id: str,
    thread_id: UUID,
    *,
    checkpointer: BaseCheckpointSaver | None = None,
) -> bool:
    """Delete a user's thread directory record, checkpoints, and sandbox charts."""
    namespace = (user_id, THREADS_KIND)
    key = str(thread_id)
    existing = await store.aget(namespace, key)
    if existing is None:
        return False
    await store.adelete(namespace, key)
    if checkpointer is not None:
        await checkpointer.adelete_thread(key)
    delete_thread_artifacts(thread_id)
    return True


async def list_templates(store: BaseStore, user_id: str) -> TemplateListResponse:
    """List all saved target screening templates for user_id."""
    items = await _all_items(store, (user_id, TEMPLATES_KIND))
    records = [
        TemplateRecord(
            **ScreeningTemplate.model_validate(item.value).model_dump(),
            updated_at=item.updated_at,
        )
        for item in items
    ]
    records.sort(key=lambda row: (-row.updated_at.timestamp(), row.target))
    return TemplateListResponse(templates=records)


async def upsert_template(
    store: BaseStore,
    user_id: str,
    target: str,
    request: TemplateUpsertRequest,
) -> TemplateRecord:
    """Save or overwrite a user's target screening template."""
    template = ScreeningTemplate(
        target=target,
        thresholds=request.thresholds,
        search_terms=request.search_terms,
    )
    namespace = (user_id, TEMPLATES_KIND)
    await store.aput(namespace, template.target, template.model_dump(mode="json"))
    saved = await store.aget(namespace, template.target)
    assert saved is not None
    return TemplateRecord(**template.model_dump(), updated_at=saved.updated_at)


async def delete_template(store: BaseStore, user_id: str, target: str) -> bool:
    """Delete one saved target screening template; return False if absent."""
    key = normalize_target_key(target)
    if not key:
        raise ValueError("靶点名称不能为空。")
    namespace = (user_id, TEMPLATES_KIND)
    existing = await store.aget(namespace, key)
    if existing is None:
        return False
    await store.adelete(namespace, key)
    return True
