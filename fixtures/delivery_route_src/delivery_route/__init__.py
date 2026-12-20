"""Delivery route pilot package."""

__all__ = ["export_excel", "import_excel"]


def __getattr__(name: str):
    # Lazy import so modules that do not need openpyxl (e.g. optimizer) stay importable.
    if name in __all__:
        from delivery_route import excel_io

        return getattr(excel_io, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
