"""The powers of APSIM-NWheat whose exponent is a coefficient of the ecotype file.

``WH_temp.for:1208`` and ``:1221`` limit the nitrogen that a layer gives with the moisture of
the soil, ``smdfr**WFNU``, and ``WFNU`` is 2.0 in ``WHAPS048.ECO``. gfortran writes the
product for a constant (``x**2.0``) and calls ``powf`` for a variable, whatever its value;
the ``powf`` of the C library (glibc 2.36 in the reference build) is not always the rounded
product: it differs by the last bit in about one value in a thousand. The uptake then differs
by that bit, and so does the nitrogen of the roots a few days later.

With the planting of ``SWSW7501`` left to the model (PLANT = A, in a window of 45 days from
the start of the simulation) that bit decides one message: on 1975-238 the irrigated treatment
without nitrogen takes from the roots a hair more than they have, and ``nwheats_grnit`` writes
``pnout bound check >navl error`` in ``WARNING.OUT``.

The pairs below are the results of ``x**2.0`` and of ``x**y`` with ``y`` read as 2.0, of a
program compiled with gfortran 13.3 -O3 and linked with the ``powf`` of glibc 2.36. The
``WARNING.OUT`` is that of ``dscsm048 WHAPS048 A SWSW7501.WHX`` (DSSAT-CSM v4.8.6.4) with the
changes above; see ``tests/data/README.md``.
"""

from datetime import timedelta
from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS, arguments

from cropsimpy.core import precision
from cropsimpy.core.session import simulate_treatments
from cropsimpy.crops.crgro import _power
from cropsimpy.io.observed import read_observed
from cropsimpy.io.out import read_messages

# x, x**y with y = 2.0 (powf), x**2.0 (the product)
SQUARES = (
    ("0x1.e1898cp-2", "0x1.c4e316p-3", "0x1.c4e314p-3"),
    ("0x1.453p-1", "0x1.9d12eap-2", "0x1.9d12e8p-2"),
    ("0x1.58d84cp+2", "0x1.d08602p+4", "0x1.d08604p+4"),
    ("0x1.e11168p-1", "0x1.c40136p-1", "0x1.c40134p-1"),
    ("0x1.322c46p-4", "0x1.6e2ddep-8", "0x1.6e2de0p-8"),
    ("0x1.5288fp+4", "0x1.bfade4p+8", "0x1.bfade2p+8"),
)


@pytest.mark.parametrize(("base", "function", "product"), SQUARES)
def test_a_variable_exponent_of_two_is_a_call_to_powf(base, function, product, monkeypatch):
    monkeypatch.setattr(precision, "crop_real", lambda: True)
    x = float.fromhex(base)
    assert precision.powf(x, 2.0) == float.fromhex(function)
    assert _power.pow_real(x, 2.0) == float.fromhex(function)  # the engine without C
    # The constant exponent of the source stays the product that the compiler writes.
    assert precision.power(x, 2.0) == float.fromhex(product)


@pytest.mark.parametrize("exponent", [0.63, 0.6, 1.5, 3.0])
def test_other_exponents_are_the_same_call_in_both_functions(exponent, monkeypatch):
    monkeypatch.setattr(precision, "crop_real", lambda: True)
    for base, _, _ in SQUARES:
        x = float.fromhex(base)
        assert precision.powf(x, exponent) == precision.power(x, exponent)
    assert precision.powf(0.0, exponent) == 0.0
    assert precision.powf(float.fromhex(SQUARES[0][0]), 0.0) == 1.0


@pytest.fixture(scope="module")
def planted_by_the_model():
    """The fourteen treatments of SWSW7501 with PLANT = A, and the warnings of DSSAT."""
    args = arguments(INPUTS / "SWSW7501.WHX", 1, ("SWSW7501.WTH",), "SOIL.SOL", "WHAPS048")
    experiment = args["experiment"]
    for controls in experiment.simulation_controls:
        controls.management.plant = "A"
        controls.planting.pfrst = controls.general.sdate
        controls.planting.plast = controls.general.sdate + timedelta(45)
    runs = simulate_treatments(
        experiment,
        weather=args["weather"],
        soil=args["soil"],
        genotypes={("WH", "WHAPS"): (args["cultivar"], args["ecotype"], args["species"])},
        model="WHAPS048",
        observed=read_observed(INPUTS / "SWSW7501.WHA"),
        rnmode="A",
    )
    return runs


def test_the_ecotype_gives_the_exponent_of_two(planted_by_the_model):
    args = arguments(INPUTS / "SWSW7501.WHX", 1, ("SWSW7501.WTH",), "SOIL.SOL", "WHAPS048")
    assert args["ecotype"].coefficients["WFNU"] == 2.0


def test_the_nitrogen_taken_from_the_roots_is_told_on_the_days_of_dssat(
    planted_by_the_model, tmp_path
):
    with ZipFile(DATA / "whaps_autoplant" / "swsw7501.zip") as archive:
        archive.extractall(tmp_path)
    expected = read_messages(tmp_path / "WARNING.OUT")
    assert len(planted_by_the_model) == 14
    told = {}
    for number, run in enumerate(planted_by_the_model, 1):
        theirs = [m for m in expected if m.run == number]
        mine = [m for m in run.messages if m.kind == "WARNING"]
        assert [(m.errkey, m.yrdoy) for m in mine] == [(m.errkey, m.yrdoy) for m in theirs]
        for a, b in zip(mine, theirs, strict=True):
            if a.errkey == "NWGRNI":
                assert [x.rstrip() for x in a.lines] == [x.rstrip() for x in b.lines]
                assert a.lines[0].rstrip() == "pnout bound check >navl error"
        told[number] = [m.yrdoy for m in mine if m.errkey == "NWGRNI"]
    # The last one is the day that the rounded product does not tell.
    assert told[8] == [1975233, 1975237, 1975238]
    assert not any(days for number, days in told.items() if number != 8)
