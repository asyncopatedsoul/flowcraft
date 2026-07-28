"""media_gatherer — collect media from public websites and APIs.

Public API:

    from media_gatherer import Fetcher, Gatherer, GatherOptions, resolve
"""

from .fetch import Fetcher, FetchError
from .gather import Gatherer, GatherOptions, GatherStats
from .models import GatherRecord, Item, MediaRef, StoredBlob
from .sources import resolve
from .store import BlobStore, Manifest

__version__ = "0.1.0"

__all__ = [
    "Fetcher",
    "FetchError",
    "Gatherer",
    "GatherOptions",
    "GatherStats",
    "GatherRecord",
    "Item",
    "MediaRef",
    "StoredBlob",
    "BlobStore",
    "Manifest",
    "resolve",
    "__version__",
]
