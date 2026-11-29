"""Target-specific screening templates and their user-scoped lookup."""

import re
from collections.abc import Sequence
from itertools import count
from typing import TYPE_CHECKING, Annotated

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from mcp_servers.chem.models import LipinskiThresholds

if TYPE_CHECKING:
    from langgraph.store.base import BaseStore

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
DEFAULT_TARGET = "KRAS G12C"
TEMPLATE_GUIDANCE = (
    "有 recalled_template 时，按该靶点模板沿用筛选阈值和检索词。"
    "类药性筛选将阈值传给 filter_druglike。检索时按需要纳入模板中的检索词。"
    "用户本轮明确指定的参数优先。"
)


def normalize_target_key(target: str) -> str:
    return re.sub(r"[\s_-]+", " ", target.upper()).strip()


class ScreeningTemplate(BaseModel):
    """User-confirmed Lipinski thresholds and search terms for a target."""

    model_config = ConfigDict(extra="forbid")

    target: NonBlank
    thresholds: LipinskiThresholds
    search_terms: list[NonBlank] = Field(default_factory=list)

    @field_validator("target", mode="before")
    @classmethod
    def normalize_target(cls, target: object) -> object:
        return normalize_target_key(target) if isinstance(target, str) else target


def template_user_id(config: RunnableConfig) -> str | None:
    configurable = config.get("configurable")
    return None if configurable is None else configurable.get("user_id")


async def recall_template(
    store: "BaseStore | None", user_id: str | None, messages: Sequence[BaseMessage]
) -> ScreeningTemplate | None:
    if store is None or user_id is None:
        return None

    namespace = (user_id, "templates")
    keys: list[str] = []
    page_size = 100
    for offset in count(0, page_size):
        items = await store.asearch(namespace, limit=page_size, offset=offset)
        keys.extend(item.key for item in items if item.namespace == namespace)
        if len(items) < page_size:
            break

    # Match target names next to punctuation or Chinese text, but not a longer gene ID.
    alternatives = "|".join(
        re.escape(key) for key in sorted(keys, key=lambda key: (-len(key), key))
    )
    if not alternatives:
        return None
    targets = re.compile(rf"(?<![A-Z0-9])(?:{alternatives})(?![A-Z0-9])")
    for message in reversed(messages):
        if isinstance(message, (HumanMessage, AIMessage)):
            match = targets.search(normalize_target_key(message.text))
            if match is not None:
                item = await store.aget(namespace, match[0])
                if item is not None:
                    return ScreeningTemplate.model_validate(item.value)
    return None
