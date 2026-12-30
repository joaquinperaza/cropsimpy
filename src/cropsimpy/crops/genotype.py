"""Genotype coefficients: cultivar, ecotype and species.

DSSAT-CSM describes a genotype at three levels, each in its own file: the cultivar (``.CUL``),
the ecotype, when used (``.ECO``) and the species (``.SPE``). The coefficients differ from one
crop model to the next, so the classes keep them in dictionaries keyed by DSSAT's own codes
(``P1V``, ``PHINT``, ``PARUE``...).
"""

from dataclasses import dataclass, field
from os import PathLike
from typing import Self

from cropsimpy.io.serialization import JsonMixin


@dataclass
class Cultivar(JsonMixin):
    """A cultivar and its coefficients (one line of a ``.CUL`` file).

    Examples:
        Read a cultivar and see what a change in one coefficient does. `P1V` is the
        vernalization requirement of wheat: with a lower value the crop flowers earlier. Press
        **Run**: the code runs in your browser.

        ```pyrun
        from cropsimpy.core.simulation import simulate
        from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
        from cropsimpy.management import Experiment
        from cropsimpy.soil import Soil
        from cropsimpy.weather import Weather

        cultivar = Cultivar.from_cul("WHCER048.CUL", "IB0488")
        print(cultivar.name, cultivar.coefficients)

        experiment = Experiment.from_filex("KSAS8101.WHX")
        weather = Weather.from_wth("KSAS8101.WTH", "KSAS8201.WTH")
        soil = Soil.from_sol("SOIL.SOL", "IBWH980018")
        ecotype = Ecotype.from_eco("WHCER048.ECO", cultivar.eco)
        species = Species.from_spe("WHCER048.SPE")

        print(" P1V  Anthesis  Maturity   Yield")
        for p1v in (10, 30, 48.45, 60):
            cultivar.coefficients["P1V"] = p1v
            result = simulate(
                experiment, 6, weather=weather, soil=soil,
                cultivar=cultivar, ecotype=ecotype, species=species,
            )
            summary = result.summary
            print(f"{p1v:5.1f} {summary['ADAP']:9.0f} {summary['MDAP']:9.0f} {summary['HWAM']:7.0f}")
        ```
    """

    id: str  # VAR#
    name: str = ""  # VAR-NAME
    expno: str | None = None  # EXP#
    eco: str | None = None  # ECO#, the ecotype the cultivar belongs to
    coefficients: dict[str, float] = field(default_factory=dict)

    @classmethod
    def from_cul(cls, path: str | PathLike[str], cultivar_id: str) -> Self:
        """Read one cultivar from a DSSAT ``.CUL`` file."""
        from cropsimpy.io.genotype import read_cul

        return read_cul(path, cultivar_id)


@dataclass
class Ecotype(JsonMixin):
    """An ecotype and its coefficients (one line of a ``.ECO`` file)."""

    id: str  # ECO#
    coefficients: dict[str, float] = field(default_factory=dict)

    @classmethod
    def from_eco(cls, path: str | PathLike[str], ecotype_id: str) -> Self:
        """Read one ecotype from a DSSAT ``.ECO`` file."""
        from cropsimpy.io.genotype import read_eco

        return read_eco(path, ecotype_id)


@dataclass
class Species(JsonMixin):
    """The coefficients of a species (a ``.SPE`` file).

    CERES-Rice reads species and cultivar data without an ecotype file.
    Each code maps to the list of values found below it (CROPSIM family of models: CSCER) or
    beside it (CERES models: MZCER) in the file. For CROPGRO, the file layout
    determines each code and the selectors hold the names of the response functions.
    """

    name: str = ""
    coefficients: dict[str, list[float]] = field(default_factory=dict)
    selectors: dict[str, list[str]] = field(default_factory=dict)

    @classmethod
    def from_spe(cls, path: str | PathLike[str]) -> Self:
        """Read a species file from the CROPSIM, CERES or CROPGRO family."""
        from cropsimpy.io.genotype import read_spe

        return read_spe(path)
