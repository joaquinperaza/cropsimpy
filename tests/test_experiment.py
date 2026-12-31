from datetime import date
from pathlib import Path

import pytest

from cropsimpy.io.filex import read_filex
from cropsimpy.management import (
    AutomaticHarvest,
    AutomaticPlanting,
    CultivarEntry,
    Experiment,
    FertilizerApplication,
    InitialLayer,
    IrrigationEvent,
    SimulationGeneral,
    SimulationManagement,
    SimulationOptions,
    Treatment,
)

FILEX = Path(__file__).parent / "data" / "inputs" / "KSAS8101.WHX"


@pytest.fixture(scope="module")
def experiment():
    return Experiment.from_filex(FILEX)


def edited(tmp_path, *changes):
    """Read a copy of the file in which each ``(old, new)`` text has been replaced."""
    content = FILEX.read_bytes()
    for old, new in changes:
        assert old.encode() in content
        content = content.replace(old.encode(), new.encode())
    path = tmp_path / "KSAS8101.WHX"
    path.write_bytes(content)
    return Experiment.from_filex(path)


def test_name_and_description(experiment):
    assert experiment.name == "KSAS8101WH"
    assert experiment.description == "N RESPONSE,KANSAS STATE  3FE(N)*2IR  (DSSAT3)"
    assert read_filex(FILEX) == experiment


def test_treatments(experiment):
    treatments = experiment.treatments

    assert [t.n for t in treatments] == [1, 2, 3, 4, 5, 6]
    assert [t.mi for t in treatments] == [0, 0, 0, 1, 1, 1]
    assert [t.mf for t in treatments] == [1, 2, 3, 1, 2, 3]
    assert all((t.r, t.o, t.c) == (1, 0, 0) for t in treatments)
    assert all((t.cu, t.fl, t.ic, t.mp, t.sm) == (1, 1, 1, 1, 1) for t in treatments)
    assert all((t.sa, t.mr, t.mc, t.mt, t.me, t.mh) == (0,) * 6 for t in treatments)
    assert treatments[0].tname == "DRYLAND  - 0 KG N/HA"
    assert experiment.treatment(6) == Treatment(
        n=6, r=1, tname="IRRIGATED 180 KG N/HA SPL", cu=1, fl=1, ic=1, mp=1, mi=1, mf=3, sm=1
    )


def test_cultivar(experiment):
    assert experiment.cultivars == [
        CultivarEntry(level=1, cr="WH", ingeno="IB0488", cname="NEWTON")
    ]


def test_field(experiment):
    (field,) = experiment.fields

    assert (field.level, field.id_field, field.wsta) == (1, "KSAS0001", "KSAS")
    assert (field.fldt, field.flst) == ("DR000", "00000")
    assert (field.sldp, field.id_soil) == (180.0, "IBWH980018")
    assert (field.flob, field.fldd, field.flds) == (0.0, 0.0, 0.0)
    assert (field.xcrd, field.ycrd, field.elev, field.area) == (0.0, 0.0, 0.0, 0.0)
    assert (field.slen, field.flwr, field.slas) == (0.0, 0.0, 0.0)


def test_missing_values_are_none(experiment):
    (field,) = experiment.fields

    assert field.flsa is None and field.sltx is None and field.flname is None
    assert field.flhst is None and field.fhdur is None
    assert experiment.plantings[0].edate is None
    assert experiment.irrigations[0].idep is None and experiment.irrigations[0].ioff is None
    assert experiment.simulation_controls[0].general.smodel is None


def test_initial_conditions(experiment):
    (initial,) = experiment.initial_conditions

    assert (initial.level, initial.pcr, initial.icdat) == (1, "WH", date(1981, 10, 6))
    assert (initial.icrt, initial.icnd, initial.icrn, initial.icre) == (1200.0, 0.0, 1.0, 1.0)
    assert (initial.icwd, initial.icres, initial.icren) == (None, 6500.0, 1.14)
    assert (initial.icrep, initial.icrip, initial.icrid) == (0.0, 100.0, 15.0)
    assert [layer.icbl for layer in initial.layers] == [15, 30, 60, 90, 120, 150, 180]
    assert initial.layers[0] == InitialLayer(icbl=15.0, sh2o=0.205, snh4=3.4, sno3=9.8)
    assert initial.layers[-1] == InitialLayer(icbl=180.0, sh2o=0.066, snh4=2.7, sno3=4.3)


def test_planting(experiment):
    (planting,) = experiment.plantings

    assert planting.pdate == date(1981, 10, 16)
    assert planting.pdate.timetuple().tm_yday == 289
    assert (planting.ppop, planting.ppoe, planting.pldp) == (162.0, 162.0, 5.5)
    assert (planting.plme, planting.plds, planting.plrs, planting.plrd) == ("S", "R", 16.0, 0.0)
    assert (planting.plwt, planting.sprl, planting.plname) == (None, 0.0, None)


def test_irrigation(experiment):
    (irrigation,) = experiment.irrigations

    assert (irrigation.level, irrigation.efir, irrigation.irname) == (1, 0.7, None)
    assert irrigation.events == [
        IrrigationEvent(idate=date(1982, 4, 6), irop="IR001", irval=65.0),
        IrrigationEvent(idate=date(1982, 4, 20), irop="IR001", irval=78.0),
        IrrigationEvent(idate=date(1982, 4, 27), irop="IR001", irval=70.0),
    ]


def test_fertilizers(experiment):
    one, two, three = experiment.fertilizers

    assert [f.level for f in experiment.fertilizers] == [1, 2, 3]
    assert [a.famn for a in one.applications] == [0.0]
    assert [a.famn for a in two.applications] == [60.0]
    assert [a.famn for a in three.applications] == [90.0, 90.0]
    assert [a.fdate for a in three.applications] == [date(1981, 10, 16), date(1982, 2, 25)]
    assert two.applications[0] == FertilizerApplication(
        fdate=date(1981, 10, 16), fmcd="FE001", facd="AP002", fdep=15.0, famn=60.0,
        famp=0.0, famk=0.0, famc=0.0, famo=0.0, fername="60 N",
    )  # fmt: skip


def test_sections_that_the_file_lacks_are_empty(experiment):
    assert experiment.residues == []
    assert experiment.harvests == []


def test_simulation_controls(experiment):
    (controls,) = experiment.simulation_controls

    assert controls.level == 1
    assert controls.general == SimulationGeneral(
        nyers=1, nreps=1, start="S", sdate=date(1981, 10, 6), rseed=2150, sname="N x IR ASHLAND,KS"
    )
    assert controls.general.sdate.timetuple().tm_yday == 279
    assert controls.options == SimulationOptions(
        water="Y", nitro="Y", symbi="N", phosp="N", potas="N", dises="N", chem="N", till="N",
        co2="M",
    )  # fmt: skip
    assert controls.management == SimulationManagement(
        plant="R", irrig="R", ferti="R", resid="N", harvs="M"
    )
    methods = controls.methods
    assert (methods.wther, methods.evapo, methods.photo) == ("M", "R", "C")
    assert (methods.nswit, methods.mesom, methods.mesol) == (1, "G", "2")
    outputs = controls.outputs
    assert (outputs.fname, outputs.fropt, outputs.vbose, outputs.fmopt) == ("N", 1, "Y", "A")


def test_automatic_management(experiment):
    (controls,) = experiment.simulation_controls

    assert controls.planting == AutomaticPlanting(
        pfrst=date(1981, 10, 9), plast=date(1981, 10, 23), ph2ol=40.0, ph2ou=100.0, ph2od=30.0,
        pstmx=40.0, pstmn=10.0,
    )  # fmt: skip
    assert (controls.irrigation.imdep, controls.irrigation.iroff) == (30.0, "GS000")
    assert (controls.irrigation.imeth, controls.irrigation.ireff) == ("IR001", 1.0)
    assert (controls.nitrogen.namnt, controls.nitrogen.ncode) == (25.0, "FE001")
    assert (controls.residues.ripcn, controls.residues.rtime) == (100.0, 1)
    assert controls.harvest == AutomaticHarvest(
        hfrst=0, hlast=date(1982, 10, 16), hpcnp=100.0, hpcnr=0.0
    )


def test_accessors_follow_the_levels_of_a_treatment(experiment):
    treatment = experiment.treatment(6)

    assert experiment.cultivar(treatment.cu).ingeno == "IB0488"
    assert experiment.field(treatment.fl).wsta == "KSAS"
    assert len(experiment.initial_condition(treatment.ic).layers) == 7
    assert experiment.planting(treatment.mp).ppop == 162.0
    assert len(experiment.irrigation(treatment.mi).events) == 3
    assert len(experiment.fertilizer(treatment.mf).applications) == 2
    assert experiment.simulation_control(treatment.sm).options.water == "Y"


def test_accessors_return_none_for_level_0(experiment):
    treatment = experiment.treatment(1)

    assert experiment.irrigation(treatment.mi) is None
    assert experiment.residue(treatment.mr) is None
    assert experiment.harvest(treatment.mh) is None
    for accessor in (
        experiment.cultivar, experiment.field, experiment.initial_condition,
        experiment.planting, experiment.fertilizer, experiment.simulation_control,
    ):  # fmt: skip
        assert accessor(0) is None


def test_accessors_raise_for_a_level_that_is_not_in_the_file(experiment):
    for accessor in (
        experiment.treatment, experiment.cultivar, experiment.field,
        experiment.initial_condition, experiment.planting, experiment.irrigation,
        experiment.fertilizer, experiment.residue, experiment.harvest,
        experiment.simulation_control,
    ):  # fmt: skip
        with pytest.raises(KeyError):
            accessor(7)
    with pytest.raises(KeyError):
        experiment.treatment(0)


def test_json_round_trip(experiment, tmp_path):
    data = experiment.to_dict()

    assert data["plantings"][0]["pdate"] == "1981-10-16"
    assert data["simulation_controls"][0]["general"]["sdate"] == "1981-10-06"
    assert data["fertilizers"][2]["applications"][1]["famn"] == 90.0
    assert Experiment.from_json(experiment.to_json()) == experiment
    experiment.to_json(tmp_path / "experiment.json")
    assert Experiment.from_json(tmp_path / "experiment.json") == experiment


def test_date_with_less_than_four_digits_is_days_after_planting(tmp_path):
    experiment = edited(
        tmp_path, (" 1 82096 IR001", " 1    30 IR001"), (" 2 81289 FE", " 2     0 FE")
    )

    assert experiment.irrigations[0].events[0] == IrrigationEvent(iday=30, irop="IR001", irval=65.0)
    assert experiment.irrigations[0].events[1].idate == date(1982, 4, 20)
    application = experiment.fertilizers[1].applications[0]
    assert (application.fdate, application.fday) == (None, 0)


@pytest.mark.parametrize("text", ["    0", "00000"])
def test_application_at_planting_is_not_a_missing_date(tmp_path, text):
    experiment = edited(
        tmp_path, (" 2 81289 FE", f" 2 {text} FE"), (" 1 82096 IR001", " 1 00001 IR001")
    )
    application = experiment.fertilizer(2).applications[0]
    assert (application.fdate, application.fday) == (None, 0)
    assert experiment.irrigation(1).events[0].idate == date(2000, 1, 1)
    assert " 2     0 FE" in experiment.to_filex()


def test_columns_and_lines_that_a_file_lacks_are_none(tmp_path):
    experiment = edited(
        tmp_path,
        ("PHOSP POTAS DISES  CHEM  TILL   CO2\n", "PHOSP POTAS DISES\n"),
        ("@N HARVEST     HFRST HLAST HPCNP HPCNR\n 1 HA              0 82289   100     0\n", ""),
        ("  SLDP  ID_SOIL    FLNAME\n", "  SLDP  ID_SOIL\n"),
        ("    180  IBWH980018 -99\n", "    180  IBWH980018\n"),
    )
    (controls,) = experiment.simulation_controls
    options = controls.options

    assert (options.dises, options.chem, options.co2) == ("N", None, None)
    assert controls.harvest is None and controls.residues is not None
    assert (experiment.fields[0].id_soil, experiment.fields[0].flname) == ("IBWH980018", None)


def test_a_planting_number_of_six_columns_loses_the_first(tmp_path):
    """``IPPLNT_Inp`` reads PLRS to SPRL with ``1X,F5.0``: the first column is skipped.

    For these eight numbers DSSAT-CSM writes in DSSAT48.INP 76., 46., 6.5, 444., 24., 12.5, 1.5
    and 0.6, their last five columns with the decimals of its format.
    """
    text = FILEX.read_text(encoding="latin-1")
    (line,) = [line for line in text.splitlines() if line.startswith(" 1 81289   -99   162")]
    six = "1075.51045.51006.51444.51023.51012.51001.510.625"
    planting = edited(tmp_path, (line, line[:38] + six + line[86:])).planting(1)

    assert (planting.plds, planting.plrs, planting.plrd) == ("R", 75.5, 45.5)
    assert (planting.pldp, planting.plwt, planting.page) == (6.5, 444.5, 23.5)
    assert (planting.penv, planting.plph, planting.sprl) == (12.5, 1.5, 0.625)


def test_numbers_and_codes_of_six_columns_lose_the_first_in_every_section():
    """The FORMATs of the input routines skip a column (1X) before most fields.

    The values are those that DSSAT-CSM writes in DSSAT48.INP for the same lines. SASC takes the
    first character of SAEA too: IPSLAN reads it with F6.0 from its second column.
    """
    folder = FILEX.parents[1] / "session_controls"
    potato = Experiment.from_filex(folder / "potato_with_numbers_of_six_columns" / "DIJL9013.PTX")
    field, soil, initial = potato.field(3), potato.soil_analyses[4], potato.initial_condition(5)
    layer, top = soil.layers[0], initial.layers[0]
    water, application = potato.irrigation(13), potato.fertilizer(13).applications[0]
    residue, tillage = potato.residue(2).applications[0], potato.tillages[0].events[0]
    harvest, controls = potato.harvest(8).events[0], potato.simulation_control(9)
    automatic, nitrogen = controls.irrigation, controls.nitrogen

    assert (field.flsa, field.flob, field.fldt, field.fldd) == (12.5, 23.5, "DR001", 100.5)
    assert (field.flds, field.flst, field.sltx, field.sldp) == (22.5, "ST001", "S", 150.5)
    assert (field.xcrd, field.ycrd, field.elev, field.area) == (9.13333, 54.9, 12.5, 123.5)
    assert (field.slen, field.flwr, field.slas, field.flhst) == (45.5, 2.5, 180.5, "FH101")
    assert (soil.smhb, soil.smpx, soil.smke) == ("SA011", "SA001", "SA002")
    assert (layer.sadm, layer.saoc, layer.sani, layer.saphw) == (1.4, 1.9, 0.1, 6.5)
    assert (layer.saphb, layer.sapx, layer.sake, layer.sasc) == (6.1, 10.5, 0.3, 1.51)
    assert layer.saea == 0.7
    assert (initial.icdat, initial.icrt, initial.icnd) == (date(1991, 4, 11), 100.5, 0.5)
    assert (initial.icrn, initial.icre, initial.icwd, initial.icres) == (1, 0.9, 150.5, 200.5)
    assert (initial.icren, initial.icrep, initial.icrip, initial.icrid) == (1.1, 0.2, 90.5, 15.5)
    assert (top.sh2o, top.snh4, top.sno3) == (0.1, 0.3, 2.6)
    assert (water.idep, water.ithr, water.iept, water.iamt) == (30.5, 50.5, 90.5, 10.5)
    assert (water.ioff, water.iame) == ("GS000", "IR001")
    assert (water.events[0].irop, water.events[0].irval) == ("IR005", 30.5)
    assert (application.fmcd, application.facd, application.focd) == ("FE001", "AP001", "CODE1")
    assert (application.fdep, application.famn, application.famp) == (6.5, 90.5, 10.5)
    assert (application.famk, application.famc, application.famo) == (20.5, 5.5, 7.5)
    assert (residue.rcod, residue.ramt, residue.resn, residue.resp) == ("RE001", 800.5, 1.1, 0.2)
    assert (residue.resk, residue.rinp, residue.rdep, residue.rmet) == (0.5, 90.5, 15.5, "AP001")
    assert (tillage.timpl, tillage.tdep) == ("TI003", 15.5)
    assert (harvest.hstg, harvest.hcom, harvest.hsize) == ("GS006", "C0001", "A0001")
    assert (harvest.hpc, harvest.hbpc) == (50.5, 33.5)
    assert (automatic.imdep, automatic.ithrl, automatic.ithru) == (40.5, 60.5, 90.5)
    assert (automatic.iroff, automatic.imeth, automatic.iramt) == ("GS000", "IR001", 10.5)
    assert (automatic.ireff, automatic.avwat, automatic.ifreq) == (0.7, 100.5, 5.5)
    assert (nitrogen.nmdep, nitrogen.nmthr, nitrogen.namnt) == (30.5, 50.5, 25.5)
    assert (nitrogen.ncode, nitrogen.naoff) == ("FE001", "GS000")
    residues = controls.residues
    assert (residues.ripcn, residues.rtime, residues.ridep) == (95.5, 1, 20.5)
    # A character before the code, in the column that is skipped
    assert (potato.field(4).wsta, potato.field(4).id_soil) == ("DIJY", "DIJY000002")
    assert (potato.cultivar(10).ingeno, potato.initial_condition(6).pcr) == ("DM0004", "PT")
    treatment = potato.treatments[9]
    assert (treatment.o, treatment.c, treatment.tname) == (1, 0, "CODES")
    # FROPT 5, 103 and 100: IPSIM reads two digits (4X,I2)
    outputs = [potato.simulation_control(n).outputs for n in (10, 11, 12)]
    assert [output.fropt for output in outputs] == [5, 3, 0]


def test_dates_of_six_digits_lose_the_first():
    """``IPPLNT_Inp`` and ``IPSIM`` read EDATE, PFRST, PLAST and HLAST with ``1X,I5``."""
    folder = FILEX.parents[1] / "session_controls" / "wheat_with_dates_of_six_digits"
    wheat = Experiment.from_filex(folder / "KSAL8101.WHX")
    controls = wheat.simulation_control(2)

    assert wheat.planting(1).edate == date(1981, 10, 27)
    assert (controls.planting.pfrst, controls.planting.plast) == (
        date(1981, 10, 9),
        date(1981, 11, 6),
    )
    assert (controls.harvest.hfrst, controls.harvest.hlast) == (0, date(1982, 7, 19))
    assert (controls.harvest.hpcnp, controls.harvest.hpcnr) == (90.5, 10.5)
    assert (controls.planting.ph2ol, controls.planting.ph2ou) == (10.5, 100)
    assert (controls.planting.ph2od, controls.planting.pstmx) == (30.5, 40.5)
    assert controls.planting.pstmn == 5.5
    assert controls.general.sname == "N x IR ASHLAND,KS"  # After an X in the column before it


def test_a_frequency_of_the_outputs_of_three_digits_is_not_written(experiment):
    """DSSAT-CSM would read its last two."""
    changed = Experiment.from_json(experiment.to_json())
    changed.simulation_controls[0].outputs.fropt = 100
    with pytest.raises(ValueError, match="FROPT"):
        changed.to_filex()


def test_treatment_number_of_two_or_three_digits(tmp_path):
    sequence = edited(tmp_path, (" 6 1 0 0 IRRIGATED 180", " 610 0 0 IRRIGATED 180"))
    large = edited(tmp_path, (" 6 1 0 0 IRRIGATED 180", "1061 0 0 IRRIGATED 180"))

    assert (sequence.treatments[-1].n, sequence.treatments[-1].r) == (6, 10)
    assert (large.treatments[-1].n, large.treatments[-1].r) == (106, 1)
    assert large.treatment(106).mf == 3


def test_value_that_cannot_be_read_names_its_line(tmp_path):
    with pytest.raises(ValueError, match="line 49: PPOP is not a number: 'abc'"):
        edited(tmp_path, (" 1 81289   -99   162", " 1 81289   -99   abc"))
    with pytest.raises(ValueError, match="line 49: PDATE is not a date: '81400'"):
        edited(tmp_path, (" 1 81289   -99   162", " 1 81400   -99   162"))
