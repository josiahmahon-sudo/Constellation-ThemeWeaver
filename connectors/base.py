from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class RawRequest:
    source: str
    source_id: str
    text: str
    author: Optional[str] = None
    created_at: Optional[datetime] = None
    votes: int = 0
    metadata: dict = field(default_factory=dict)


class BaseConnector(ABC):
    name: str = "base"
    display_name: str = "Base Connector"

    @abstractmethod
    async def fetch(self) -> list[RawRequest]:
        """Fetch new items from the source. Returns RawRequest list."""
        ...
