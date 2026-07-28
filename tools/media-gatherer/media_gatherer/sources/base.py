"""Source adapter contract.

A source turns a target URL into a stream of `Item`s carrying media candidates. Adapters
should prefer a site's documented public API or feed over parsing its HTML.
"""

from __future__ import annotations

from typing import Iterator, Optional

from ..fetch import Fetcher
from ..models import Item


class Source:
    name: str = "base"

    def __init__(self, fetcher: Fetcher, options: Optional[dict] = None):
        self.fetcher = fetcher
        self.options = options or {}

    @classmethod
    def handles(cls, url: str) -> bool:
        """True when this adapter claims the target URL."""
        raise NotImplementedError

    def items(self, url: str, limit: Optional[int] = None) -> Iterator[Item]:
        """Yield items found at `url`, newest first where the source has an order."""
        raise NotImplementedError
