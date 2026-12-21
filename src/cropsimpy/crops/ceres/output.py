"""The daily outputs that CERES-Maize and CERES-Sorghum share: ``PlantGro.OUT``, ``PlantN.OUT``.

``SG_CERES`` calls ``MZ_OPGROW`` and ``MZ_OPNIT`` themselves ("Yes, MZ is correct!"), and
``ML_CERES`` calls ``MZ_OPNIT``. The functions take the state of the crop model, whose
attributes are the Fortran arguments in lowercase.

Fortran source: ``Plant/CERES-Maize/MZ_OPGROW.for`` and ``MZ_OPNIT.for``.
"""

from typing import Any

from cropsimpy.core.dates import timdif
from cropsimpy.core.fortran import single as f


class OpGrow:
    """What ``MZ_OPGROW`` keeps from one run of a session to the next (its ``SAVE``).

    ``count`` is the number of days since its last line (``COUNT``). ``MZ_OPGROW`` never sets
    it back to zero when a season starts: the days that a season leaves after its last line
    reach the first line of the next season, on its planting day, and divide its stresses.
    Those of CERES-Maize are zero on that day. IXIM never sets ``KSTRES``, which stays zero:
    ``KSTD`` is one over those days, 0.200 after a season that ends four days after a line.
    """

    def __init__(self) -> None:
        self.count = 0


def opgrow(s: Any, prints: bool = True) -> dict[str, float] | None:
    """Return the variables of ``PlantGro.OUT`` (``MZ_OPGROW``), ``None`` if not ``prints``.

    ``MZ_OPGROW`` means to print the stresses averaged over the days since its last line,
    but it sets their sums back to zero every day: what it prints are the stresses of the
    day divided by the number of days since its last line. With a line every day they
    are the stresses of the day.

    It adds today's senesced matter to ``cumsensurf`` and ``cumsensoil`` and counts the days
    since its last line in ``s.opgrow``, the `OpGrow` of the session.
    """
    nlayr = s.nlayr
    year, doy = divmod(s.yrdoy, 1000)
    podwtd = 0.0
    dap = max(0, timdif(s.yrplt, s.yrdoy))
    if dap > s.das:
        dap = 0

    # Cumulative senescence
    s.cumsensurf = f(s.cumsensurf + s.senesce_reswt[0])
    for layer in range(1, nlayr + 1):
        s.cumsensoil = f(s.cumsensoil + s.senesce_reswt[layer])

    memory = s.opgrow
    memory.count = memory.count + 1
    if not prints:
        return None
    count = memory.count
    memory.count = 0

    if s.seedno > 0.0:
        sdsize = f(f(s.sdwt / s.seedno) * 1000.0)
    else:
        sdsize = 0.0

    record = {
        "YEAR": year,
        "DOY": doy,
        "DAS": s.das,
        "DAP": dap,
        "L#SD": s.vstage,
        "GSTD": s.rstage,
        "LAID": s.xlai,
        "LWAD": f(s.wtlf * 10.0),
        "SWAD": f(s.stmwto * 10.0),
        "GWAD": f(s.sdwt * 10.0),
        "RWAD": f(f(s.rtwt * 10.0) * s.pltpop),
        "VWAD": f(f(s.wtlf * 10.0) + f(s.stmwto * 10.0)),
        "CWAD": f(s.topwt * 10.0),
        "G#AD": s.seedno,
        "GWGD": sdsize,
        "HIAD": s.hi,
        "PWAD": f(s.podwt * 10.0),
        "P#AD": s.podno,
        # The stresses of the day over the days since the last line (see above)
        "WSPD": f(f(1.0 - s.swfac) / count),
        "WSGD": f(f(1.0 - s.turfac) / count),
        "NSTD": f(f(1.0 - s.nstres) / count),
        "EWSD": f(s.satfac / count),
        "PST1A": f(f(1.0 - s.pstres1) / count),
        "PST2A": f(f(1.0 - s.pstres2) / count),
        "KSTD": f(f(1.0 - s.kstres) / count),
        "LN%D": s.pcnl,
        "SH%D": s.shelpc,
        "HIPD": s.hip,
        "PWDD": f(podwtd * 10.0),
        "PWTD": f(f(podwtd + s.podwt) * 10.0),
        "SLAD": s.sla,
        "CHTD": s.canht,
        "CWID": s.canwh,
        "RDPD": f(s.rtdep / 100.0),
    }
    # Root length density of the first layers: at least 4 and at most 10.
    for layer in range(1, min(10, max(4, nlayr)) + 1):
        record[f"RL{layer}D"] = s.rlv[layer]
    record.update(
        {
            "CDAD": f(s.wtco * 10.0),
            "LDAD": f(s.wtlo * 10.0),
            "SDAD": f(s.wtso * 10.0),
            "SNW0C": s.cumsensurf,
            "SNW1C": s.cumsensoil,
            "DTTD": s.dtt,
        }
    )
    return record


def opnit(s: Any, prints: bool = True) -> dict[str, float] | None:
    """Return the variables of ``PlantN.OUT`` (``MZ_OPNIT``), ``None`` if not ``prints``.

    It adds the nitrogen senesced today to ``cumsensurfn`` and ``cumsensoiln``.
    """
    year, doy = divmod(s.yrdoy, 1000)

    # Cumulative N senesced
    s.cumsensurfn = f(s.cumsensurfn + s.senesce_rese[0])
    for layer in range(1, s.nlayr + 1):
        s.cumsensoiln = f(s.cumsensoiln + s.senesce_rese[layer])

    if not prints:
        return None
    return {
        "YEAR": year,
        "DOY": doy,
        "DAS": s.das,
        "DAP": max(0, timdif(s.yrplt, s.yrdoy)),
        "CNAD": f(s.wtncan * 10.0),
        "GNAD": f(s.wtnsd * 10.0),
        "VNAD": f(s.wtnveg * 10.0),
        "GN%D": s.pcngrn,
        "VN%D": s.pcnveg,
        "NUPC": f(s.wtnup * 10.0),
        "LNAD": f(s.wtnlf * 10.0),
        "SNAD": f(s.wtnst * 10.0),
        "LN%D": s.pcnl,
        "SN%D": s.pcnst,
        "RN%D": s.pcnrt,
        "SNN0C": s.cumsensurfn,
        "SNN1C": s.cumsensoiln,
    }
