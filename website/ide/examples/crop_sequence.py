"""A rainfed crop sequence at La Estanzuela, Uruguay.

Change SUMMER to "soybean" to try a different first crop. These US cultivars
are uncalibrated for this site. The soil starts with assumed water and N
and the wheat template's straw. The model uses a fallback soil C:N ratio of
10 in the two deepest layers. This version omits soybean harvest residues,
so yield differences cannot measure the full effect of the preceding crop.
"""

from copy import deepcopy
from datetime import date, timedelta
from statistics import mean

from cropsimpy.core.dates import from_yrdoy
from cropsimpy.core.session import Session
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment, InitialLayer
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

SUMMER = "maize"
YEAR = 1980
START = date(YEAR, 10, 16)
WHEAT = date(YEAR + 1, 6, 15)
SOIL_ID = "WI_PHUY047"
# Experiment template, treatment number and genotype file prefix
TEMPLATES = {
    "maize": ("UFGA8201.MZX", 1, "MZCER048"),
    "soybean": ("CLMO8501.SBX", 2, "SBGRO048"),
    "wheat": ("KSAS8101.WHX", 3, "WHCER048"),
}

weather = Weather.from_wth(*[f"data/UYLE{y % 100:02d}01.WTH" for y in range(1966, 1993)])
# Estimate the missing soil temperature inputs from monthly air temperatures.
monthly = [
    mean((d.tmax + d.tmin) / 2 for d in weather.days if d.date.month == month)
    for month in range(1, 13)
]
weather.tav = round(mean(monthly), 1)
weather.amp = round(max(monthly) - min(monthly), 1)

soil = Soil.from_sol("data/UY.SOL", SOIL_ID)
template = Experiment.from_filex("data/KSAS8101.WHX")
field = template.field(1)
field.id_field, field.wsta, field.id_soil = "UYLE0001", "UYLE", SOIL_ID
field.xcrd, field.ycrd, field.elev = weather.long, weather.lat, weather.elev
field.sldp = soil.layers[-1].slb

initial = template.initial_condition(1)
initial.icdat = START
initial.layers = [
    InitialLayer(
        icbl=layer.slb,
        sh2o=layer.slll + 0.7 * (layer.sdul - layer.slll),
        snh4=2,
        sno3=10 if layer.slb <= 30 else 5,
    )
    for layer in soil.layers
]


def grow(session, crop, sowing):
    filename, number, prefix = TEMPLATES[crop]
    exp = Experiment.from_filex("data/" + filename)
    exp.fields = [deepcopy(field)]
    exp.initial_conditions = [deepcopy(initial)]
    tr = exp.treatment(number)
    control = exp.simulation_control(tr.sm)
    control.general.sdate, control.general.nyers = START, 2
    control.options.water = control.options.nitro = "Y"
    control.options.symbi = "Y" if crop == "soybean" else "N"
    control.options.till = control.management.resid = "N"
    control.methods.mesom = "G"  # CERES soil organic matter, without a surface mulch model
    control.management.irrig = "N"
    tr.mi = 0  # Remove any irrigation events from the template.
    planting = exp.planting(tr.mp)
    planting.pdate = sowing
    if crop == "wheat":
        control.management.ferti = "R"  # Apply the two recorded doses, in kg N/ha.
        planting.ppop = planting.ppoe = 250
        first, second = exp.fertilizer(tr.mf).applications
        first.fdate, first.famn = sowing, 40
        second.fdate, second.famn = date(sowing.year, 8, 10), 60
    else:
        tr.mf = 0
        control.management.ferti = "N"

    base = "data/" + prefix
    cultivar = Cultivar.from_cul(base + ".CUL", exp.cultivar(tr.cu).ingeno)
    result, = session.run(
        exp, number, weather=weather, soil=soil, cultivar=cultivar,
        ecotype=Ecotype.from_eco(base + ".ECO", cultivar.eco),
        species=Species.from_spe(base + ".SPE"),
    )
    s = result.summary
    assert from_yrdoy(s["PDAT"]) == sowing
    assert s["IRCM"] == 0 and s["NICM"] == (100 if crop == "wheat" else 0)
    harvest = from_yrdoy(s["HDAT"])
    assert sowing < from_yrdoy(s["MDAT"]) <= harvest
    print(f"{crop}: {sowing} to {harvest}, {s['HWAM']:.0f} kg dry grain/ha")
    return result


# Use one Q session per rotation. The second run includes the fallow before wheat.
sequence = Session("Q")
summer = grow(sequence, SUMMER, date(YEAR, 11, 15))
assert from_yrdoy(summer.summary["SDAT"]) == START
harvest = from_yrdoy(summer.summary["HDAT"])
assert harvest < WHEAT
wheat = grow(sequence, "wheat", WHEAT)
restart = from_yrdoy(wheat.summary["SDAT"])
assert restart == harvest + timedelta(days=1)
water = wheat.water_balance_summary["SWTDi"]
mineral_n = wheat.n_balance["NIADi"]
assert water == summer.water_balance_summary["SWTD"]
assert mineral_n == summer.n_balance["NIAD"]
print(f"Carryover on {restart}: {water:.1f} mm water and {mineral_n:.1f} kg mineral N/ha.")
if SUMMER == "soybean":
    print("This version does not transfer soybean harvest residues to wheat.")
