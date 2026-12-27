"""Crop reports from WH_OPGROW.for, WH_OPNIT.for and WH_OPHARV.for."""

from cropsimpy.core.dates import yr_doy
from cropsimpy.core.fortran import nint
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.whaps.growth import Growth
from cropsimpy.crops.whaps.nitrogen import GRAIN, LEAF, ROOT, SHEATH, STEM, trapped
from cropsimpy.crops.whaps.roots import total


def daily(
    g: Growth, date: int, das: int, dap: int, nitrogen_report: bool = True, canht: float = 0.0
):
    """PlantGro and PlantN records, before field-width formatting.

    ``nitrogen_report`` says whether WH_OPNIT computes its line: it returns at once without
    the growth or the nitrogen outputs (GROUT or NIOUT = N), and a nitrogen that does not fit
    in single precision in kg/ha does not stop the run there (`nitrogen.trapped`). ``canht`` is
    the canopy height, m, which NWheat does not compute: PLANT sets it to 0.5 with the dynamic
    Penman-Monteith method, and it is zero with the others.
    """
    p, n, r = g.p, g.nitrogen, g.roots
    wt = [f(x * g.pop) for x in g.weight]
    top = max(0.0, total(wt[LEAF : GRAIN + 1]))
    number = f(g.gpp * g.pop)
    hi = f(wt[GRAIN] / top) if top > 0 else 0.0
    size = f(f(wt[GRAIN] / number) * 1000.0) if number > 0 else 0.0
    pct = [f(f(x * 100.0) / y) if y > 0 else 0.0 for x, y in zip(n.pool, g.weight)]
    vegetative = total(g.weight[j] for j in (SHEATH, STEM, LEAF))
    vn = 0.0
    if g.weight[STEM] > 0.0:
        vn = f(f(total(n.pool[j] for j in (STEM, LEAF, SHEATH)) / vegetative) * 100.0)
    time = {"YEAR": yr_doy(date)[0], "DOY": yr_doy(date)[1], "DAS": das, "DAP": dap}
    grow = {
        **time,
        "DCCD": p.dc_code,
        "GSTD": p.istage,
        "LAID": g.lai,
        "LWAD": nint(f(wt[LEAF] * 10.0)),
        "SWAD": nint(f(wt[STEM] * 10.0)),
        "GWAD": nint(f(wt[GRAIN] * 10.0)),
        "RWAD": nint(f(f(g.weight[ROOT] * 10.0) * g.pop)),
        "VWAD": nint(f(total(wt[j] for j in (LEAF, STEM, SHEATH)) * 10.0)),
        "CWAD": nint(f(top * 10.0)),
        "G#AD": nint(number),
        "G#AD2": nint(f(g.gad2 * g.pop)),
        "GWGD": size,
        "HIAD": hi,
        "SHAD": nint(f(wt[SHEATH] * 10.0)),
        "WSPD": f(1.0 - r.photo),
        "WSGD": f(1 - r.expansion),
        "SLFT": g.slft,
        "NSTD": f(1 - n.factor[1]),
        "EWSD": 0.0,
        "PST1A": 0.0,
        "PST2A": 0.0,
        "KSTD": 1.0,
        "LN%D": pct[LEAF],
        "TPSM": f(g.tiln * g.pop),
        "HIPD": 0.0,
        "PWDD": 0,
        "PWTD": nint(f(wt[SHEATH] * 10.0)),
        "SLAD": f(g.sla / 100.0),
        "CHTD": canht,
        "CWID": 0.0,
        "RDPD": f(r.depth / 1000.0),
    }
    for i in range(min(10, max(4, len(r.rlv)))):
        grow[f"RL{i + 1}D"] = r.rlv[i] if i < len(r.rlv) else 0.0
    grow.update(CDAD=0, LDAD=0, SDAD=0, SNW0C=0, SNW1C=0, DTTD=p.dtt, SUMDTT=p.sumstgdtt[p.istage])
    parts = [f(x * 10.0) for x in g.nitrogen_by_part]
    canopy = f(g.wtncan * 10.0)
    if nitrogen_report:
        for value in (canopy, *parts):
            trapped(value, "the nitrogen of an organ in kg/ha (WH_OPNIT)")
    nitrogen = {
        **time,
        "CNAD": canopy,
        "GNAD": parts[GRAIN],
        "GN%D": pct[GRAIN],
        "VN%D": vn,
        "NUPC": f(f(n.uptake / 10.0) * 10.0),
        "LNAD": parts[LEAF],
        "SNAD": parts[STEM],
        "LN%D": pct[LEAF],
        "SN%D": pct[STEM],
        "RN%D": pct[ROOT],
        "SNN0C": 0.0,
        "SNN1C": 0.0,
        **{f"NFact{i + 1}": f(1.0 - x) for i, x in enumerate(n.factor)},
        "RootN": parts[ROOT],
        "lfshthN": parts[SHEATH],
    }
    return grow, nitrogen
