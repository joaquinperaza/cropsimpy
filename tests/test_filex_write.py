"""Tests of the FileX writer, `cropsimpy.io.filex.write_filex` and `Experiment.to_filex`."""

from datetime import date
from pathlib import Path

import pytest

from cropsimpy.io.filex import read_filex, write_filex
from cropsimpy.management import (
    AutomaticIrrigation,
    CultivarEntry,
    Experiment,
    Field,
    IrrigationEvent,
    Planting,
    SimulationControls,
    SimulationGeneral,
    SimulationMethods,
    SimulationOptions,
    Treatment,
)
from cropsimpy.management.experiment import General, SimulationDates

DATA = Path(__file__).parent / "data"
INPUTS = DATA / "inputs"
EXTENSIONS = {".WHX", ".BAX", ".MZX", ".SQX", ".SNX"}
FILEX = sorted(path for path in DATA.glob("*/*") if path.suffix.upper() in EXTENSIONS)


def data_lines(text: str) -> list[str]:
    """The lines that DSSAT reads: no blank lines, comments or end-of-file mark."""
    lines = []
    for line in text.splitlines():
        if line.startswith("\x1a"):
            break
        if line.strip() and not line.startswith("!"):
            lines.append(line.rstrip())
    return lines


def edited(tmp_path, source, *changes):
    """Read a copy of a file in which each ``(old, new)`` text has been replaced."""
    content = source.read_bytes()
    for old, new in changes:
        assert old.encode() in content
        content = content.replace(old.encode(), new.encode())
    path = tmp_path / source.name
    path.write_bytes(content)
    return read_filex(path)


def written_lines(experiment, start):
    """The lines of the written file from the first that starts with ``start``."""
    lines = write_filex(experiment).splitlines()
    index = next(i for i, line in enumerate(lines) if line.startswith(start))
    return lines[index:]


def minimal() -> Experiment:
    """An experiment made in Python, with the records that DSSAT needs."""
    return Experiment(
        name="TEST2001WH",
        description="Made in Python",
        treatments=[Treatment(n=1, r=1, tname="One", cu=1, fl=1, mp=1, sm=1)],
        cultivars=[CultivarEntry(level=1, cr="WH", ingeno="IB0488", cname="NEWTON")],
        fields=[Field(level=1, id_field="KSAS0001", wsta="KSAS", sldp=180, id_soil="IBWH980018")],
        plantings=[
            Planting(level=1, pdate=date(2020, 10, 16), ppop=162, ppoe=162, plme="S", plds="R")
        ],
        simulation_controls=[
            SimulationControls(
                level=1, general=SimulationGeneral(nyers=1, nreps=1, sdate=date(2020, 10, 6))
            )
        ],
    )


@pytest.mark.parametrize("path", FILEX, ids=lambda path: f"{path.parent.name}/{path.name}")
def test_round_trip_through_the_reader(path, tmp_path):
    experiment = read_filex(path)
    written = tmp_path / path.name

    text = write_filex(experiment, written)

    assert read_filex(written) == experiment
    assert write_filex(read_filex(written)) == text  # writing the written file changes nothing


def test_to_filex_returns_the_text_and_writes_it(tmp_path):
    experiment = Experiment.from_filex(INPUTS / "KSAS8101.WHX")

    text = experiment.to_filex(tmp_path / "KSAS8101.WHX")

    assert text == experiment.to_filex()
    assert (tmp_path / "KSAS8101.WHX").read_text(encoding="utf-8") == text
    assert text.startswith("*EXP.DETAILS: KSAS8101WH N RESPONSE,KANSAS STATE")


@pytest.mark.parametrize("name", ["KSAS8101.WHX", "UFGA8201.MZX", "UAFD7465.SNX"])
def test_layout_is_that_of_dssat_files(name):
    # From the treatments on, the lines are those of DSSAT's own file, character by character.
    original = data_lines((INPUTS / name).read_text(encoding="latin-1"))
    written = data_lines(write_filex(read_filex(INPUTS / name)))

    assert written[0] == original[0]
    assert written[written.index(TREATMENTS) :] == original[original.index(TREATMENTS) :]


TREATMENTS = "*TREATMENTS                        -------------FACTOR LEVELS------------"


def test_general_section_in_the_layout_of_dssat_files():
    original = (INPUTS / "KSAS8101.WHX").read_text(encoding="latin-1")
    written = write_filex(read_filex(INPUTS / "KSAS8101.WHX"))

    assert data_lines(written)[:11] == data_lines(original)[:11]  # *EXP.DETAILS and *GENERAL


def test_treatment_and_rotation_numbers_as_in_dssat_sequence_files():
    original = (INPUTS / "CHWC0012.SQX").read_text(encoding="utf-8")
    text = write_filex(read_filex(INPUTS / "CHWC0012.SQX"))
    treatments = [line for line in data_lines(text) if line[:4] in (" 1 9", " 110", " 117")]

    assert treatments == [
        line for line in data_lines(original) if line[:4] in (" 1 9", " 110", " 117")
    ]
    for line in treatments:
        # FORMAT 56 (2I2) of a sequence run reads treatment 1; FORMAT 55 (I3,I1) reads the
        # numbers as DSSAT reads them from its own file.
        assert int(line[:2]) == 1
    assert [int(line[2:4]) for line in treatments] == [9, 10, 17]


def test_numbers_of_two_or_three_digits():
    def line(n, r):
        return write_filex(Experiment(name="X", treatments=[Treatment(n=n, r=r)])).splitlines()[4]

    assert line(1, 1)[:4] == " 1 1"  # I3,I1 and 2I2 read 1 and 1
    assert line(12, 3)[:4] == "12 3"  # I3,I1 and 2I2 read 12 and 3
    assert line(1, 10)[:4] == " 110"  # 2I2 reads 1 and 10, as in CHWC0012.SQX
    assert line(106, 1)[:4] == "1061"  # I3,I1 reads 106 and 1
    with pytest.raises(ValueError, match="treatment 106, rotation 10"):
        line(106, 10)


def test_levels_and_codes_in_the_fixed_columns_of_ipexp():
    line = written_lines(read_filex(INPUTS / "KSAS8101.WHX"), "@N R O C")[6]

    # FORMAT 55: I3,I1,2(1X,I1),1X,A25,14I3
    assert line[9:34] == "IRRIGATED 180 KG N/HA SPL"
    assert [int(line[34 + 3 * i : 37 + 3 * i]) for i in range(13)] == [
        1, 1, 0, 1, 1, 1, 3, 0, 0, 0, 0, 0, 1
    ]  # fmt: skip


def test_irrigation_event_with_the_old_fourth_value(tmp_path):
    path = DATA / "ksas8101_flood_iirv_trt3" / "KSAS8101.WHX"
    experiment = read_filex(path)
    event = experiment.irrigation(2).events[2]
    lines = written_lines(experiment, "*IRRIGATION")

    assert event == IrrigationEvent(idate=date(1981, 10, 17), irop="IR009", irval=100.0, iirv=7)
    assert " 2 81290 IR009   100     7" in lines
    line = next(line for line in lines if line.startswith(" 2 81290 IR009"))
    assert line[24:26] == " 7"  # FORMAT 60 of IPIRR: I3,I5,1X,A5,1X,F5.0,4X,I2


def test_automatic_irrigation_by_growth_stage_with_water_and_frequency():
    path = DATA / "ufga8201_irrig_gs_trt1" / "UFGA8201.MZX"
    original = (path).read_text(encoding="latin-1").splitlines()
    lines = written_lines(read_filex(path), "@N IRRIGATION")[:4]

    start = original.index(lines[0])
    assert lines == original[start : start + 4]
    assert lines[0].endswith("IREFF AVWAT IFREQ")
    # FORMAT 69 of IPSIM: AVWAT in columns 58-62, IFREQ in 64-69, which IPSIM checks in 64-68
    assert [(line[57:62].strip(), line[63:68].strip(), line[68:]) for line in lines[1:]] == [
        ("60", "3", ""), ("80", "2", ""), ("40", "4", "")
    ]  # fmt: skip


def test_avwat_and_ifreq_are_written_only_if_given():
    experiment = minimal()
    controls = experiment.simulation_controls[0]
    controls.irrigation = AutomaticIrrigation(imdep=30, ithrl=50, ithru=100, iroff="GS000")
    lines = written_lines(experiment, "@N IRRIGATION")
    assert lines[0].endswith("IREFF")

    controls.irrigation_stages.append(AutomaticIrrigation(imdep=40, iroff="GS004", ifreq=3))
    lines = written_lines(experiment, "@N IRRIGATION")
    assert lines[0].endswith("IREFF AVWAT IFREQ")
    assert lines[1] == " 1 IR             30    50   100 GS000   -99   -99   -99"
    assert lines[2] == " 1 IR             40   -99   -99 GS004   -99   -99   -99           3"
    assert lines[3].startswith("@N NITROGEN")  # IPSIM stops reading stages at a header


def test_days_after_planting_where_the_date_is_missing(tmp_path):
    experiment = edited(
        tmp_path, INPUTS / "KSAS8101.WHX", (" 1 82096 IR001", " 1    30 IR001"),
        (" 2 81289 FE", " 2     0 FE"),
    )  # fmt: skip
    lines = write_filex(experiment).splitlines()

    assert " 1    30 IR001    65" in lines
    assert " 2     0 FE001 AP002    15    60     0     0     0     0   -99 60 N" in lines
    assert read_filex_text(tmp_path, lines).irrigation(1).events[0].iday == 30


def read_filex_text(tmp_path, lines):
    path = tmp_path / "WRITTEN.WHX"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return read_filex(path)


def test_dates_have_five_digits_except_those_of_simdates():
    experiment = minimal()
    controls = experiment.simulation_controls[0]
    controls.simdates = SimulationDates(fodat=date(2021, 6, 1), foname="June forecast")
    lines = write_filex(experiment).splitlines()

    planting = next(line for line in lines if line.startswith(" 1 20290"))
    assert planting[3:8] == "20290"  # FORMAT 60 of IPPLNT_Inp: I5
    general = next(line for line in lines if line.startswith(" 1 GE"))
    assert general[33:38] == "20280"  # FORMAT 55 of IPSIM: I5
    simdates = next(line for line in lines if line.startswith(" 1 SI"))
    assert simdates[28:36] == " 2021152"  # IPSIM reads FODAT with (I3,25X,I8)
    assert simdates[70:] == "June forecast"


def test_missing_values_and_lines_of_the_simulation_controls(tmp_path):
    experiment = minimal()
    lines = write_filex(experiment).splitlines()
    path = tmp_path / "TEST2001.WHX"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    again = read_filex(path)

    assert (
        " 1 KSAS0001 KSAS       -99   -99   -99   -99   -99   -99 -99    180  IBWH980018 -99"
        in lines
    )
    # SNAME and SMODEL are left blank, as in DSSAT's files: a -99 would name a crop model
    assert " 1 GE              1     1   -99 20280   -99" in lines
    # IPSIM reads the five first lines by position: the missing ones are written
    assert " 1 OP            -99   -99   -99   -99   -99   -99   -99   -99" in lines
    assert " 1 ME            -99   -99   -99   -99   -99   -99   -99         -99" in lines
    outputs = " 1 OU            -99   -99   -99         -99" + "   -99" * 8
    assert outputs in lines
    assert again.simulation_control(1).options == SimulationOptions()
    assert again.simulation_control(1).planting is None
    assert again.field(1).flsa is None and again.planting(1).plds == "R"


def test_values_that_dssat_could_not_read_are_errors():
    experiment = minimal()
    experiment.plantings[0].ppop = 1234567.0  # F6.0
    with pytest.raises(ValueError, match="PPOP = 1234567.0 does not fit in 6 characters"):
        write_filex(experiment)

    experiment = minimal()
    experiment.simulation_controls[0].methods = SimulationMethods(nswit=10)
    with pytest.raises(ValueError, match="NSWIT = 10"):
        write_filex(experiment)


def test_numbers_in_their_shortest_form_and_rounded_to_fit():
    experiment = minimal()
    planting = experiment.plantings[0]
    planting.plrs, planting.pldp, planting.plwt = 0.205, 1.10, 1 / 3
    line = next(line for line in write_filex(experiment).splitlines() if line.startswith(" 1 2"))

    assert line[39:44] == " .205"  # PLRS, F5.0
    assert line[51:56] == "  1.1"  # PLDP
    assert line[57:62] == ".3333"  # PLWT rounded to the decimals that fit five characters


def test_text_is_cut_to_its_field_in_bytes():
    experiment = minimal()
    experiment.treatments[0].tname = "Paysandú, a name of more than 25 characters"
    line = write_filex(experiment).splitlines()[4]
    raw = line.encode()

    assert raw[9:34].decode() == "Paysandú, a name of more"  # 25 bytes
    assert raw[34:].decode() == "  1  1  0  0  1  0  0  0  0  0  0  0  1"


def test_general_section(tmp_path):
    experiment = read_filex(INPUTS / "KSAS8101.WHX")
    general = experiment.general

    assert general.people == "WAGGER,M.G. KISSEL,D"
    assert general.site == "ASHLAND,KS,USA  39.0;-97.0;226;CFA"
    assert (
        general.notes.splitlines()[0]
        == "Documented in Wagger,M.G. 1983 Nitrogen cycling in the plan-soil system."
    )
    assert len(general.notes.splitlines()) == 3
    assert general.parea is None
    sequence = read_filex(INPUTS / "CHWC0012.SQX").general
    assert sequence.notes.splitlines()[2].startswith("Pradip Adhikari and Nina Omani worked")
    assert "Ale’s" in sequence.notes


def test_line_of_the_plots_of_general(tmp_path):
    plots = (
        "@SITE\n ASHLAND,KS,USA  39.0;-97.0;226;CFA\n"
        "@ PAREA  PRNO  PLEN  PLDR  PLSP  PLAY HAREA  HRNO  HLEN  HARM.........\n"
        "     69     4    11   -99   300  RCBD   -99     2   -99  By hand\n"
    )
    experiment = edited(
        tmp_path, INPUTS / "KSAS8101.WHX", ("@SITE\n ASHLAND,KS,USA  39.0;-97.0;226;CFA\n", plots)
    )
    general = experiment.general

    assert (general.parea, general.prno, general.plen, general.plsp) == (69.0, 4, 11.0, 300.0)
    assert (general.play, general.hrno, general.harm, general.pldr) == ("RCBD", 2, "By hand", None)
    assert plots.splitlines()[2] in write_filex(experiment).splitlines()


def test_automatic_mowing_and_simulation_dates(tmp_path):
    harvest = "@N HARVEST     HFRST HLAST HPCNP HPCNR\n 1 HA              0 82289   100     0\n"
    mowing = (
        "@N HARVEST     HFRST HLAST HPCNP HPCNR HMFRQ HMGDD HMCUT HMMOW HRSPL AMVS \n"
        " 1 HA              0 82289   100     0    35   600  0.10  2000    30    2\n"
        "@N SIMDATES    ENDAT    SDUR   FODAT  FSTRYR  FENDYR FWFILE           FONAME\n"
        " 1 SI                        1982152" + " " * 34 + "Jun 1, 1982 forecast\n"
    )
    experiment = edited(tmp_path, INPUTS / "KSAS8101.WHX", (harvest, mowing))
    controls = experiment.simulation_control(1)
    lines = written_lines(experiment, "@N HARVEST")

    assert (controls.harvest.hmfrq, controls.harvest.hmcut, controls.harvest.hmvs) == (35, 0.1, 2)
    assert controls.simdates == SimulationDates(
        fodat=date(1982, 6, 1), foname="Jun 1, 1982 forecast"
    )
    assert lines[0].endswith("HMCUT HMMOW HRSPL HMVS")
    # FORMAT 71 of IPSIM reads HMCUT with F5.2: it keeps its decimal point
    assert lines[1] == " 1 HA              0 82289   100     0    35   600  0.10  2000    30    2"
    assert lines[3] == (
        " 1 SI            -99     -99 1982152     -99     -99 -99              Jun 1, 1982 forecast"
    )


def test_plastic_mulch_and_methods_of_dssat_4_8(tmp_path):
    experiment = minimal()
    experiment.fields[0].pmalb, experiment.fields[0].pmwd = 0.15, 75.0
    experiment.simulation_controls[0].methods = SimulationMethods(metmp="E", meghg="1")
    text = write_filex(experiment)
    lines = text.splitlines()
    path = tmp_path / "TEST2001.WHX"
    path.write_text(text, encoding="utf-8")

    index = lines.index("@L  PMALB  PMWD")
    assert lines[index + 1] == " 1    .15    75"  # FORMAT 90 of IPFLD: I3,4F6.0
    methods = next(line for line in lines if line.startswith(" 1 ME"))
    assert (methods[85], methods[91]) == ("E", "1")  # FORMAT 61 of IPSIM
    assert read_filex(path).field(1).pmalb == 0.15
    assert read_filex(path).simulation_control(1).methods.meghg == "1"


def test_general_survives_json(tmp_path):
    experiment = read_filex(INPUTS / "CHWC0012.SQX")

    assert Experiment.from_json(experiment.to_json()) == experiment
    assert isinstance(Experiment.from_json(experiment.to_json()).general, General)
