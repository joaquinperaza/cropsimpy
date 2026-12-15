"""End-of-season results of a crop model."""

from collections.abc import Iterator
from dataclasses import dataclass, field


@dataclass
class Summary:
    """End-of-season results, named with the codes of DSSAT's ``Summary.OUT``.

    It reads like a dictionary: `summary["HWAM"]`, `summary.get("NUCM")`, `"ADAT" in summary`,
    `summary.items()`. Dates (``PDAT``, ``ADAT``, ``MDAT``...) are ``YRDOY`` integers, as in
    DSSAT's file; `cropsimpy.core.dates.from_yrdoy` turns one into a `datetime.date`.
    """

    values: dict[str, float] = field(default_factory=dict)

    def __getitem__(self, code: str) -> float:
        return self.values[code]

    def __contains__(self, code: object) -> bool:
        return code in self.values

    def __iter__(self) -> Iterator[str]:
        return iter(self.values)

    def __len__(self) -> int:
        return len(self.values)

    def get(self, code: str, default: float | None = None) -> float | None:
        """Return the value of a code, or `default` if the model does not report it."""
        return self.values.get(code, default)

    def keys(self):
        return self.values.keys()

    def items(self):
        return self.values.items()
