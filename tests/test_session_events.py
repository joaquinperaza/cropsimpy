"""The last OPVIEW stage in management reports from a DSSAT session."""

from conftest import DATA, arguments

from cropsimpy.core.session import Session


def _run(session, number):
    params = arguments(
        DATA / "ebpl8501_experiment" / "EBPL8501.MZX",
        number,
        ("EBCH8401.WTH", "EBCH8501.WTH"),
        "MZ.SOL",
        "MZCER048",
    )
    (result,) = session.run(**params)
    return result


def test_fallow_reports_last_stage_saved_by_the_maize_in_the_session():
    # DSSAT-CSM 4.8.6.4, mode A, EBPL8501.MZX. On both fallows MgmtEvent.OUT
    # still lists the preceding maize harvest on June 3. The date in Summary.OUT
    # is June 20, the actual end of the fallow, and no grain was harvested.
    session = Session("A", {"MgmtEvent.OUT", "Summary.OUT"})
    _run(session, 1)
    maize = _run(session, 2)
    assert maize.summary["HDAT"] == 1985154

    for number in (3, 4):
        result = _run(session, number)
        residue, stage, end = result.management_events
        assert residue["OPERATION"] == "Organic matter"
        assert stage == {
            "RUN": number,
            "DATE": "JUN  3, 1985",
            "DOY": 154,
            "DAS": 164,
            "DAP": 163,
            "CR": "FA",
            "STAGE": 16,
            "STNAME": "Harvest   ",
            "OPERATION": "",
        }
        assert end["OPERATION"] == "End simulation"
        assert end["DOY"] == 171
        assert result.summary["HDAT"] == 1985171
        assert result.summary["MDAT"] == -99
        assert result.summary["HWAM"] == 0

    # The saved stage belongs to that session, not to a new fallow-only one.
    alone = _run(Session("A", {"MgmtEvent.OUT", "Summary.OUT"}), 3)
    assert [row["OPERATION"] for row in alone.management_events] == [
        "Organic matter",
        "End simulation",
    ]
