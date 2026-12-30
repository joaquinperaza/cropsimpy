"""Fresh weight of the pods and multiple harvests of CROPGRO, from Plant/CROPGRO/FreshWt.for.

PODS calls FRESHWT for the species whose file has the fresh weight switch (``*FRESH WEIGHT``:
tomato, bell pepper, strawberry and green bean in DSSAT-CSM 4.8.6.4). Each day after the first
seed it gives every cohort of pods a dry matter concentration from its age, adds up the fresh
and dry weights, and, on the days that the harvest module flags (``HARVF``, a reported harvest
date), removes the cohorts that have reached the age ``XMAGE`` of the ecotype. The seeds and
shells removed leave the plant in GROW (``HPODWT``, ``HSDWT``, ``HSHELWT``).

The routine keeps its totals between calls (``SAVE``): `FreshWtState` holds them.
"""

from cropsimpy.core.dates import timdif, yr_doy
from cropsimpy.core.fortran import nint, single
from cropsimpy.core.messages import warning
from cropsimpy.core.phases import Phase
from cropsimpy.crops.codes import CROP_NAMES

from ._power import exp_real as exp
from .state import FreshWtState, State

# The crops that FRESHWT knows (the others take the curve of tomato)
_CROPS = ("CU", "GB", "PR", "SR", "TM")


def freshwt(
    s: State,
    phase: Phase,
    *,
    idetl: str = "Y",
    harvf: int = 0,
    frop: int = 1,
    crop: str | None = None,
):
    """FRESHWT: one phase of the fresh weight routine.

    ``idetl`` is the switch of the detailed outputs, ``harvf`` the harvest flag that AUTHAR set
    the day before (PLANT runs before the management module) and ``frop`` the output interval.
    ``crop`` is the crop of the run, when it is not that of ``s``: a fallow (FA), which starts
    the season of the routine with what the last crop left. The output phase returns the record
    of ``FreshWt.OUT`` for the day, or None.
    """
    f = single
    c = s.pods
    w: FreshWtState = s.fresh
    iswfwt = c.iswfwt
    crop = crop or s.crop
    if phase == Phase.SEASINIT:
        # Switch for fresh weight calculations
        if iswfwt != "Y" or idetl in ("N", "0"):
            return None
        # FRESHWT tests INDEX('CU,GB,PR,SR,TM',CROP) < 0, which is never true: the message
        # for a crop without fresh weight calculations is never written.
        if crop in _CROPS and c.xmage < 1.0:
            warning(
                "FRSHWT",
                [
                    "Please check the value of XMAGE in Ecotype file.",
                    "XMAGE cannot be lower than 1.0.",
                    f"XMAGE = {c.xmage:8.2f}",
                    f"{crop:2s} {CROP_NAMES.get(crop, ''):16s}",
                ],
            )
            raise ValueError(
                "XMAGE of the ecotype cannot be lower than 1.0 for a crop with fresh weight: "
                "DSSAT-CSM stops (FRSHWT)"
            )
        w.avgdmc = 0.0
        w.avgdpw = 0.0
        w.avgfpw = 0.0
        w.podage = 0.0
        w.tdpw = 0.0
        w.tfpw = 0.0

        w.twtsh = 0.0
        s.hsdwt = 0.0
        s.hshelwt = 0.0
        w.rtfpw = 0.0
        s.hpodwt = 0.0
        w.hfpow = 0.0

        w.chpdt = 0.0
        w.chfpw = 0.0
        w.cmfnm = 0
        w.chnum = 0
        w.cpodn = 0

        w.hrvd = 0.0
        w.hrvf = 0.0
        w.hrsn = 0.0
        w.hrpn = 0.0
        w.hrdsd = 0.0
        w.hrdsh = 0.0

        w.ish_date = -99
        w.ish_weight = -99.0
        return None

    if phase == Phase.INTEGR:
        # The calculations go on for multiple harvests whatever the value of IDETL.
        if iswfwt != "Y":
            return None

        # Total values
        w.tosdn = 0.0
        w.towsd = 0.0
        w.toshn = 0.0
        w.towsh = 0.0
        w.topow = 0.0
        w.tofpw = 0.0

        # Mature in the basket
        w.mtfpw = 0.0
        w.mtdpw = 0.0
        w.mtdsd = 0.0
        w.mtdsh = 0.0
        w.mfnum = 0.0

        # Ready to harvest
        s.hsdwt = 0.0
        s.hshelwt = 0.0
        s.hpodwt = 0.0
        w.hfpow = 0.0

        for i in range(1, 8):
            w.clas[i] = 0.0

        nr2tim = c.nr2tim
        for npp in range(1, nr2tim + 2):
            page = f(s.phtim[nr2tim + 1] - s.phtim[npp])
            w.page = page
            w.xpage[npp] = page

            # Dry matter concentration (fraction)
            if crop == "GB":  # Snap bean
                w.dmc[npp] = f(f(0.023) + f(f(0.0277) * exp(f(f(0.116) * page))))
            elif crop == "PR":  # Bell pepper
                w.dmc[npp] = f(
                    f(f(5.6165) + f(f(11.5396) * exp(f(f(f(-3.6197) * page) / f(40.0))))) / f(100.0)
                )
            elif crop == "SR":  # Strawberry: a fixed value
                w.dmc[npp] = f(0.16)
            else:  # Cucumber, tomato and the default
                w.dmc[npp] = f(
                    f(f(5.0) + f(f(7.2) * exp(f(f(f(-7.5) * page) / f(40.0))))) / f(100.0)
                )

            # Fresh weight (g/pod)
            podwt = f(s.wtsd[npp] + s.wtshe[npp])
            if s.sheln[npp] > 0.0:
                w.freshpodwt[npp] = f(f(podwt / w.dmc[npp]) / s.sheln[npp])
                w.drypodwt[npp] = f(podwt / s.sheln[npp])
            else:
                w.freshpodwt[npp] = 0.0

            # Snap bean quality
            if crop == "GB":
                # PodDiam = mm/pod; PodLen = cm/pod (PodLen is not used)
                poddiam = f(f(8.991) * f(1.0 - exp(f(f(-0.438) * f(w.freshpodwt[npp] + f(0.5))))))
                fresh = f(podwt / w.dmc[npp])
                if poddiam < f(4.7625):
                    w.clas[7] = f(w.clas[7] + fresh)  # Culls
                elif poddiam < f(5.7547):
                    w.clas[1] = f(w.clas[1] + fresh)  # Sieve size 1
                elif poddiam < f(7.3422):
                    w.clas[2] = f(w.clas[2] + fresh)
                elif poddiam < f(8.3344):
                    w.clas[3] = f(w.clas[3] + fresh)
                elif poddiam < f(9.5250):
                    w.clas[4] = f(w.clas[4] + fresh)
                elif poddiam < f(10.7156):
                    w.clas[5] = f(w.clas[5] + fresh)
                else:
                    w.clas[6] = f(w.clas[6] + fresh)

            w.tosdn = f(w.tosdn + s.sdno[npp])  # Total seed number
            w.towsd = f(w.towsd + s.wtsd[npp])  # Total weight of seed
            w.toshn = f(w.toshn + s.sheln[npp])  # Total shell number
            w.towsh = f(w.towsh + s.wtshe[npp])  # Total weight of shell
            w.topow = f(f(w.topow + s.wtsd[npp]) + s.wtshe[npp])  # Total pod weight
            w.tofpw = f(w.tofpw + f(podwt / w.dmc[npp]))  # Total fresh pod weight

            # Accumulating in the basket for harvesting (MultiHarvest)
            if page >= c.xmage:
                w.mtfpw = f(w.mtfpw + f(podwt / w.dmc[npp]))  # Fresh weight of mature fruits
                w.mtdpw = f(f(w.mtdpw + s.wtsd[npp]) + s.wtshe[npp])  # Their dry weight
                w.mtdsd = f(w.mtdsd + s.wtsd[npp])  # Their seed mass
                w.mtdsh = f(w.mtdsh + s.wtshe[npp])  # Their shell mass
                w.mfnum = f(w.mfnum + s.sheln[npp])  # Number of mature fruits

            # Apply harvest
            if harvf == 1 and page >= c.xmage:
                s.hshelwt = w.mtdsh
                s.hsdwt = w.mtdsd
                s.hpodwt = w.mtdpw
                w.hfpow = w.mtfpw
                s.sheln[npp] = 0.0
                s.wtshe[npp] = 0.0
                s.wtsd[npp] = 0.0
                s.sdno[npp] = 0.0
                w.ish_wt = f(f(f(s.hshelwt + s.hsdwt) + s.hpodwt) + w.hfpow)
                w.ish_date = s.yrdoy
                w.ish_weight = w.ish_wt

        # Prepare model outputs
        w.podage = w.xpage[1]
        # Avg. total shell number and pod weight
        if w.toshn > 0.0:
            w.avgfpw = f(w.tofpw / w.toshn)
            w.avgdpw = f(w.topow / w.toshn)
            w.cpodn = w.cpodn + nint(w.topow)
            w.cmfnm = w.cmfnm + nint(w.mfnum)
        else:
            w.avgfpw = 0.0
            w.avgdpw = 0.0
        # Avg. dry matter content
        if w.tofpw > 0.0:
            w.avgdmc = f(w.topow / w.tofpw)
        else:
            w.avgdmc = 0.0
        # Cumulative harvested amounts
        if harvf == 1:
            w.chpdt = f(w.chpdt + s.hpodwt)
            w.chfpw = f(w.chfpw + w.mtfpw)
            w.chnum = w.chnum + 1
        return None

    if phase == Phase.OUTPUT:
        if iswfwt != "Y" or idetl in ("N", "0"):
            return None
        if s.yrdoy < s.yrplt or s.yrplt < 0:
            return None
        # Daily output every FROP days
        if s.das % frop != 0:
            return None
        year, doy = yr_doy(s.yrdoy)
        dap = max(0, timdif(s.yrplt, s.yrdoy))
        if dap > s.das:
            dap = 0
        record: dict[str, float] = {
            "YEAR": year,
            "DOY": doy,
            "DAS": s.das,
            "DAP": dap,
            "PDMCD": w.avgdmc,
            "AFPWD": w.avgfpw,
            "ADPWD": w.avgdpw,
            "PAGED": w.podage,
        }
        if crop == "GB":
            record.update(
                FCULD=nint(w.clas[7]),
                FSZ1D=nint(w.clas[1]),
                FSZ2D=nint(w.clas[2]),
                FSZ3D=nint(w.clas[3]),
                FSZ4D=nint(w.clas[4]),
                FSZ5D=nint(w.clas[5]),
                FSZ6D=nint(w.clas[6]),
            )
        record.update(
            XMAGE=c.xmage,
            CHNUM=w.chnum,
            TOSHN=w.toshn,
            TOWSH=f(w.towsh * 10.0),
            MTDSH=f(w.mtdsh * 10.0),
            HSHEL=f(s.hshelwt * 10.0),
            TOPOW=f(w.topow * 10.0),
            HPODW=f(s.hpodwt * 10.0),
            CHPDT=f(w.chpdt * 10.0),
            CPODN=w.cpodn * 10,
            TOFPW=nint(f(w.tofpw * 10.0)),
            MTFPW=f(w.mtfpw * 10.0),
            MTDPW=f(w.mtdpw * 10.0),
            HFPOW=f(w.hfpow * 10.0),
            CHFPW=f(w.chfpw * 10.0),
            CMFNM=w.cmfnm,
            TOSDN=w.tosdn,
            TOWSD=f(w.towsd * 10.0),
            MTDSD=f(w.mtdsd * 10.0),
            HSDWT=f(s.hsdwt * 10.0),
        )
        return record
    return None
