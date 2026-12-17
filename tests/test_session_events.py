"""The last OPVIEW stage in management reports from a DSSAT session."""

from conftest import DATA, arguments

from cropsimpy.core.session import Session
from cropsimpy.io.out import read_mgmtevent
from cropsimpy.management.opmgmt import OpMgmt, format_event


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
    assert "CARRYOVER" not in maize.management_events[-1]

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


def test_event_dates_when_daily_operations_stop_and_resume():
    # DSSAT-CSM 4.8.6.004, UYLECS11. The cover crop ends on day 259.
    # Soybean is planted on day 319, but OpMgmt still prints DOY 259.
    def report(run, crop, fertilizer):
        return OpMgmt("N", fertilizer, "N", "N", "N", "Y", crop, run=run)

    def events(r, date, das, planting):
        return r.events(date, das, planting, -99, 0, -99, 0, -99, 0, 0, 0)

    cover = report(1, "WH", "D")
    events(cover, 2000259, 259, 2000136)
    soy = report(2, "SB", "N")
    soy.keep_stage(cover)
    assert not soy.dprint
    (planting,) = events(soy, 2000319, 60, 2000319)
    assert planting["OPERATION"] == "Planting"
    assert format_event(planting)[0].rstrip() == (
        "   2 SEP 15, 2000  259     60    123  SB                Planting"
    )
    # A managed crop refreshes the date. An independent simulation starts at zero.
    following = report(3, "WH", "D")
    following.keep_stage(soy)
    (planting,) = events(following, 2001136, 41, 2001136)
    assert (planting["DATE"], planting["DAP"]) == ("MAY 16, 2001", 0)
    (alone,) = events(report(1, "SB", "N"), 2000319, 60, 2000319)
    assert (alone["DATE"], alone["DOY"], alone["DAP"]) == ("JAN  0,    0", 0, 0)


def test_sequence_event_residue_lines_roundtrip(tmp_path):
    report = OpMgmt("N", "D", "N", "N", "N", "Y", "WH")
    report.events(2000259, 259, 2000136, -99, 0, -99, 0, -99, 0, 0, 0)
    (event,) = report.seasend(259, [1.0, 0.2], 0.0, 886.8, [3547.0, 400.0, 340.0])
    lines = format_event(event)
    assert lines[-2:] == [
        "                                             Surface residue carryover   3547. kg/ha",
        "                                             Root residue carryover       740. kg/ha",
    ]
    (none,) = report.seasend(259, [1.0, 0.2], 0.0, 886.8, [0.0, 0.0])
    assert "CARRYOVER" not in none
    path = tmp_path / "MgmtEvent.OUT"
    path.write_text("\n".join(["@RUN", *lines, "@RUN", *format_event(none)]))
    ((with_residues,), (without,)) = read_mgmtevent(path)
    assert with_residues["CARRYOVER"] == [
        {"TEXT": "Surface residue carryover", "AMOUNT": "3547."},
        {"TEXT": "Root residue carryover", "AMOUNT": "740."},
    ]
    assert len(with_residues["HARVESTED"]) == len(without["HARVESTED"]) == 2
    assert "CARRYOVER" not in without
