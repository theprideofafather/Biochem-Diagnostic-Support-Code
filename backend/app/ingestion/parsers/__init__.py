"""The file parsers, one module per layout (L1 to L4). A parser only splits a file into raw records;
judging the values is the normaliser's job (normalise.py)."""


class LayoutError(ValueError):
    """The file doesn't match the expected layout. The whole file is rejected (FR-ING-5)."""
