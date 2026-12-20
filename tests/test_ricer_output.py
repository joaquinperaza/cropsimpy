"""Boundary cases of RI_OPGROW, RI_OPHARV and HRes_Ceres for CERES-Rice."""

from conftest import INPUTS

from cropsimpy.core.dates import from_yrdoy
from cropsimpy.core.fortran import single
from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Species
from cropsimpy.crops.ricer import Environment, Ricer, SoilLayers, inputs_from_experiment
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather


def _rice():
    experiment = Experiment.from_filex(INPUTS / "DTSP8502.RIX")
    inputs = inputs_from_experiment(experiment, 4, genotype_dir=INPUTS)
    soil = SoilLayers(
        dlayr=[10, 30],
        ds=[10, 40],
        ll=[0.15, 0.16],
        dul=[0.3, 0.32],
        sat=[0.45, 0.47],
        shf=[1, 0.8],
        kg2ppm=[0.8, 0.26],
    )
    rice = Ricer(inputs, soil)
    s = rice.state
    s.plants = s.pltpop = 20.0
    s.yrsim, s.yrplt = 1985359, 1985360
    s.iswnit = "Y"
    return rice


def _day(yrdoy, das):
    return Environment(yrdoy, das, srad=20, tmax=30, tmin=20, rain=0, co2=350, dayl=12, twilen=13)


def test_opgrow_frequency_keeps_daily_thermal_time_and_senescence():
    rice = _rice()
    s = rice.state
    s.senesce_reswt[:3] = [1.0, 2.0, 3.0]
    s.senesce_rese[:3] = [0.125, 0.25, 0.5]
    s.dtt = 2.5
    assert rice.output(_day(1985359, 1), frop=4) == (None, None)
    growth, nitrogen = rice.output(_day(1985360, 2), frop=4)
    assert growth["DTTC"] == 3
    assert growth["SNW1C"] == 5
    assert nitrogen["SNN0C"] == 0.125

    s.lai = 4.5
    assert rice.output(_day(1985361, 3), frop=4) == (None, None)
    s.lai = 2.0
    growth, nitrogen = rice.output(_day(1985362, 4), frop=4)
    assert growth["DAP"] == 2
    assert growth["DTTC"] == 9
    assert growth["SNW0C"] == 3
    assert growth["SNW1C"] == 15
    assert nitrogen["SNN0C"] == 0.375
    assert nitrogen["SNN1C"] == 2.25
    assert s.maxlai == 4.5

    s.mdate = 1985363
    s.iswnit = "N"
    growth, nitrogen = rice.output(_day(s.mdate, 5), frop=4)
    assert growth["DTTC"] == 12
    assert nitrogen is None


def test_opgrow_panicle_mass_and_grain_mass_are_distinct():
    rice = _rice()
    s = rice.state
    s.istage, s.leafno, s.tilno = 5, 12, 2.0
    s.panwt, s.grnwt, s.biomas = 20.0, 15.0, 40.0
    s.grainn = 0.25
    s.gpsm = 16000.0
    growth, nitrogen = rice.output(_day(1986001, 8))
    assert growth["DAP"] == 6
    assert growth["GSTD"] == 5
    assert growth["T#AD"] == 60
    assert growth["GWAD"] == 3000
    assert growth["EWAD"] == 4000
    assert growth["SH%D"] == 75
    assert growth["HIAD"] == 0.375
    assert growth["GWGD"] == 25  # PANWT rather than GRNWT in RI_OPGROW.
    assert nitrogen["GNAD"] == 50
    assert nitrogen["GN%D"] == 1.25


def test_opharv_transplant_dates_and_partial_harvest_in_a_sequence():
    rice = _rice()
    rice.rnmode = "Q"
    s = rice.state
    s.stgdoy[9], s.stgdoy[11] = 9999999, s.yrplt
    s.stgdoy[2], s.isdate, s.mdate = 1986005, 1986025, 1986055
    s.skerwt = single(0.025)
    s.harvfrac = [0.0, 0.75, 0.5]
    s.dyield, s.stover, s.pbioms = 3000.0, 4000.0, 8000.0
    s.panwt, s.grnwt, s.biomas = 20.0, 15.0, 40.0
    s.tilno = 2.0
    s.stovn, s.grainn, s.rootn = 0.5, 0.25, 0.125
    s.rtwt = 4.0
    s.rlv[1:3] = [1.0, 1.0]
    s.senesce_reswt[:3] = [20.0, 3.0, 1.0]
    observed = [{"TRNO": 4, "ADAT": from_yrdoy(1986027), "HWAH": 2900}]
    out = rice.summary(s.mdate, observed=observed, trtnum=4)
    assert out["EDAT"] == s.yrplt
    assert out["EDAP"] == -99
    assert out["ADAP"] == 30
    assert out["MDAP"] == 60
    assert out["HWAM"] == 3000
    assert out["HWAH"] == 2250
    assert out["BWAH"] == 2000
    assert out["DWAP"] == 6.25
    assert out["NUCM"] == 150
    ev = rice.evaluation
    assert len(ev.olap) == 20  # 19 one-based variables.
    assert ev.olap[1:4] == ["IDAP", "ADAP", "MDAP"]
    assert int(ev.simulated[1]) == 10
    assert int(ev.measured[2]) == 32
    assert int(ev.measured[4]) == 2900
    assert float(ev.simulated[7]) == 60
    assert int(ev.simulated[19]) == -99
    # The surface retains half the straw and hulls, a quarter of the grain,
    # and half of today's senesced matter. Roots follow length times thickness.
    assert s.harvres_reswt[:3] == [3260.0, 203.0, 601.0]
    assert s.harvres_rese[1:3] == [6.25, 18.75]
    assert not any(s.senesce_reswt)


def test_transplant_environment_includes_nursery_days_before_plantgro():
    """IRMZ8601, treatment 1, DSSAT-CSM 4.8.6.4 EnvSum.OUT and PlantGro.OUT."""
    experiment = Experiment.from_filex(INPUTS / "IRMZ8601.RIX")
    trt = experiment.treatment(1)
    result = simulate(
        experiment,
        1,
        weather=Weather.from_wth(INPUTS / "IRMZ8601.WTH"),
        soil=Soil.from_sol(INPUTS / "CERES-RI.SOL", experiment.field(trt.fl).id_soil),
        cultivar=Cultivar.from_cul(INPUTS / "RICER048.CUL", experiment.cultivar(trt.cu).ingeno),
        species=Species.from_spe(INPUTS / "RICER048.SPE"),
    )
    # ITRANS=3 has ISTAGE=1 from the start (DOY 33). The three days before
    # transplanting count towards phase 1, but not phase 0 or daily growth.
    assert result.daily[0]["DOY"] == 36
    assert result.daily[0]["DAS"] == 4
    assert result.env_summary["NDCH"] == 85
    assert result.env_summary["NDCH1"] == 9
    assert round(result.env_summary["PRCP1"], 1) == 9.6
