"""The numbers of ``Evaluate.OUT`` of CERES-Wheat and Barley, as the Fortran writes them.

``CER_Output`` reads the measurements of the FileA into REAL variables and computes their
equivalents in REAL. A kernel weight of 19.5 mg (treatment 2 of ``SWSW7501``) becomes
``19.5/1000.0 = 0.0195000004`` g, which DSSAT-CSM v4.8.6.4 writes ``0.020`` with three
decimals; 23.5 mg (treatment 14) becomes 0.0234999992 and is written ``0.023``. The same
divisions in binary64 give 0.0195 and 0.0235: half a unit of the last decimal from what DSSAT
wrote, which the tolerance of the other comparisons accepts, and on the other side of it.

Here every number of every line of ``Evaluate.OUT`` is written as an ``F`` edit descriptor
writes a REAL and compared, as text, with the file of DSSAT.
"""

from decimal import ROUND_HALF_EVEN, Decimal

from test_cscer_outputs import FOLDER, experiment_results, read_run_table  # noqa: F401


def written(value: float, decimals: int) -> Decimal:
    """A number as ``Fw.d`` writes it: its exact value, with an exact half to the even digit."""
    return Decimal(value).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_EVEN)


def test_evaluate_is_written_as_dssat_writes_it(experiment_results):  # noqa: F811
    whole, results, _ = experiment_results
    expected = read_run_table(FOLDER / whole.folder / "Evaluate.OUT")
    found = []
    numbers = 0
    for run, (printed, result) in enumerate(zip(expected, results, strict=True), 1):
        for code, text in printed.items():
            value = result.evaluate.get(code)
            if "." not in text or not isinstance(value, float):
                continue
            numbers += 1
            if written(value, len(text.partition(".")[2])) != Decimal(text):
                found.append((run, code, text, value))
    assert numbers > 0
    assert found == []


def test_the_kernel_weights_of_swsw7501_fall_on_each_side_of_the_half():
    # What the two treatments exercise: the REAL quotient is above the half for 19.5 mg and
    # below it for 23.5 mg, and the binary64 quotient is on the other side of both.
    from cropsimpy.core.fortran import single

    assert (written(single(19.5 / 1000.0), 3), written(19.5 / 1000.0, 3)) == (
        Decimal("0.020"),
        Decimal("0.019"),
    )
    assert (written(single(23.5 / 1000.0), 3), written(23.5 / 1000.0, 3)) == (
        Decimal("0.023"),
        Decimal("0.024"),
    )
