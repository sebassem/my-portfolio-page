"""Storage backends for rate limiting and caching."""

__all__: list[str] = []

try:
    from .azure_table_storage import AzureTableStorage

    __all__.append("AzureTableStorage")
except ImportError:
    pass

try:
    from .firestore_storage import FirestoreStorage

    __all__.append("FirestoreStorage")
except ImportError:
    pass

