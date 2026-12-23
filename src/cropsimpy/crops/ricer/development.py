"""CERES-Rice daily development through harvest.

Fortran sources: Plant/CERES-Rice/RICE.for (the water stress factors) and
RI_Phenol.for (RI_PHENOL, RI_Stress and PhaseInit). Plant growth and the soil
water balance supply inputs to these routines independently.
"""

from dataclasses import dataclass

from cropsimpy.core import overview
from cropsimpy.core.fortran import single as r
from cropsimpy.core.messages import warning
from cropsimpy.crops.crgro._power import exp_real, pow_real
from cropsimpy.crops.ricer.phenol import seedling, soil_temperatures, thermal_time
from cropsimpy.crops.ricer.state import State
from cropsimpy.crops.ricer.transplant import transplant_phenol


@dataclass(frozen=True)
class DevelopmentDay:
    """Daily inputs to RI_PHENOL from the weather, soil and growing crop."""

    yrdoy: int
    tmax: float
    tmin: float
    srad: float
    dayl: float
    twilen: float
    leafno: int
    biomas: float  # Above-ground dry weight per plant, g
    lai: float
    tilno: float  # Tillers per plant
    tgrogrn: float  # Grain growth of the tillers
    agefac: float
    nstres: float
    eop: float  # Potential transpiration, mm/day
    trwup: float  # Potential root water uptake, cm/day
    flood: float  # Depth of water above the soil, mm
    bunded: bool


def water_stress(s: State, day: DevelopmentDay) -> None:
    """Calculate PHEFAC, SWFAC and TURFAC before RI_PHENOL (RICE.for)."""
    if s.iswwat != "Y":
        return
    s.phefac = s.swfac = s.turfac = 1.0
    edate = s.stgdoy[(0, 9, 11, 11, 10)[s.itrans]]
    eop, trwup = r(day.eop), r(day.trwup)
    if eop <= 0.0 or not 0 < edate < day.yrdoy:
        return
    ep1 = r(eop * r(0.1))
    ratio = r(trwup / ep1)
    if ratio < 3.25 and day.flood <= 0.0:
        factor = exp_real(r(-r(ratio - r(2.1)) / 0.5))
        s.phefac = min(1.0, max(r(0.001), r(r(1.1) / r(1.0 + factor))))
    if ratio < s.rwuep1:
        s.turfac = r(r(r(1.0 / s.rwuep1) * trwup) / ep1)
    if ep1 >= trwup:
        s.swfac = ratio


_TOO_LATE = "Seedlings were transplanted too late."


def _stress(s: State) -> None:
    """Store the four phase averages before PhaseInit resets the counters."""
    i = s.istage
    s.si1[i] = r(s.csd1 / s.icsdur) if s.iswwat == "Y" else 0.0
    s.si2[i] = r(s.csd2 / s.icsdur) if s.iswwat == "Y" else 0.0
    s.si3[i] = r(s.cnsd1 / s.icsdur) if s.iswnit == "Y" else 0.0
    s.si4[i] = r(s.cnsd2 / s.icsdur) if s.iswnit == "Y" else 0.0


def develop(
    s: State,
    day: DevelopmentDay,
    *,
    dlayr: list[float] | None = None,
    sw: list[float] | None = None,
    ll: list[float] | None = None,
) -> None:
    """Advance one day of phenology with supplied growth and water-balance inputs.

    Call once per INTEGR phase before RI_GROSUB. This computes dates and stress,
    leaving carbon assimilation, tillering and yield to the growth routines.
    """
    yrdoy = day.yrdoy
    if s.yrplt == 9999999 or (yrdoy != s.yrplt and s.istage == 7):
        return
    water_stress(s, day)
    s.new_phase = False
    s.cnsd1 = r(r(s.cnsd1 + 1.0) - r(day.nstres))
    s.cnsd2 = r(r(s.cnsd2 + 1.0) - r(day.agefac))
    s.csd1 = r(r(s.csd1 + 1.0) - s.swfac)
    s.csd2 = r(r(s.csd2 + 1.0) - s.turfac)
    s.icsdur += 1
    tmax, tmin = r(day.tmax), r(day.tmin)
    tempm = r(r(tmax + tmin) * 0.5)
    s.seedfrac = s.vegfrac = 0.0
    s.laix = max(s.laix, r(day.lai))
    if yrdoy == s.yrplt and s.itrans in (2, 3):
        transplant_phenol(s)
    if s.istage in (7, 8, 9):
        seedling(
            s, yrdoy, tmax=tmax, tmin=tmin, srad=day.srad, dayl=day.dayl, dlayr=dlayr, sw=sw, ll=ll
        )
        return
    if s.tf_gro:
        if day.leafno <= 10 and tmax >= s.tbase:
            # TNSOIL is saved when a day colder than TBASE bypasses the soil block.
            _, s.tnsoil = soil_temperatures(tmax, tmin, r(day.srad))
        s.dtt = thermal_time(
            tmax=tmax,
            tmin=tmin,
            srad=day.srad,
            dayl=day.dayl,
            leafno=day.leafno,
            istage=s.istage,
            phefac=s.phefac,
            bunded=day.bunded,
        )
        s.sumdtt = r(s.sumdtt + s.dtt)
        s.cumdtt = r(s.cumdtt + s.dtt)
        if s.icsdur == 0:
            s.icsdur = 1

    if s.ltrans and s.tf_gro and 1 <= s.istage <= 5:
        s.ndat += 1
    if s.istage == 1:
        s.xstage = r(s.sumdtt / s.p1)
        s.idur1 += 1
        s.vegfrac = r(s.xstage / 4.5)
        if s.sumdtt < s.p1:
            return
        s.stgdoy[1] = yrdoy
        _stress(s)
        s.istage = 2
        s.sind = 0.0
        s.pi_tf = False
    elif s.istage == 2:
        s.xstage = max(s.xstage, r(1.0 + r(0.5 * s.sind)))
        pdtt = s.dtt
        if s.icsdur == 1 and s.sumdtt > s.p1:
            pdtt = r(s.sumdtt - s.p1)
        tn = r(r(0.25 * tmax) + r(0.75 * tmin))
        if day.leafno <= 10:
            tn = s.tnsoil
        s.cumtmp = r(s.cumtmp + tn)
        twilen = r(day.twilen)
        if twilen > s.p2o:
            s.ratein = r(1.0 / r(136.0 + r(s.p2r * r(twilen - s.p2o))))
        else:
            s.ratein = r(1.0 / 136.0)
        if s.itrans != 1 and yrdoy == s.yrplt:
            s.sind = r(r(s.sumdtt - s.p1) * s.ratein)
            if s.sind > 1.0:
                warning("RIPHEN", [_TOO_LATE])
                overview.write(f"{_TOO_LATE:<78}")  # WRITE (NOUTDO,'(A78)') MSG(1)
        else:
            s.sind = r(s.sind + r(s.ratein * pdtt))
        s.vegfrac = max(s.vegfrac, r(s.xstage / 4.5))
        if s.sind < 1.0:
            return
        tmpi = r(s.cumtmp / s.icsdur)
        if not s.pi_tf:
            if (tn > s.tcldp and s.idur1 >= 1) or s.sind > 2.0:
                s.pi_tf = True
            else:
                s.pi_tf = False
                s.idur1 = 0
            if tmpi < s.tcldp:
                if tn > s.tcldp:
                    s.idur1 += 1
                return
        s.stgdoy[2] = yrdoy
        s.cumheat = 0.0
        s.strcold = s.strheat = 1.0
        _stress(s)
        s.istage = 3
        s.p4 = 120.0
        s.p3 = r(r(5.5 * s.phint) + r(r(0.135) * s.sumdtt))
        s.sumdtt_2 = s.sumdtt
        s.sumdtt = 0.0
    elif s.istage == 3:
        s.xstage = max(s.xstage, r(1.5 + r(r(3.0 * s.sumdtt) / s.p3)))
        if s.sumdtt > r(r(0.65) * s.p3):
            td = r(r(0.75 * tmax) + r(0.25 * tmin))
            s.cumheat = r(s.cumheat + td)
            s.idur1 += 1
            tcanopy = r(r(0.87) + r(r(0.92) * tmin))
            if tcanopy <= s.tcldf:
                s.cumtmp = r(s.cumtmp + r(s.tcldf - tcanopy))
        if s.itrans == 2 and yrdoy == s.yrplt:
            s.p3 = r(s.p3 + r(s.p1 - s.p1t))
            warning("RIPHEN", [_TOO_LATE])
            overview.write(f"{_TOO_LATE:<78}")
        s.vegfrac = max(s.vegfrac, r(s.xstage / 4.5))
        if s.sumdtt < s.p3:
            return
        s.isdate = yrdoy
        s.strcold = r(1.0 - pow_real(r(r(0.01) * s.cumtmp), r(1.667)))
        thead = r(s.cumheat / s.idur1)
        if thead >= s.thot:
            s.strheat = r(1.0 - r(r(0.1) * r(thead - s.thot)))
        s.strheat = max(0.0, min(1.0, s.strheat))
        s.strcold = max(0.0, min(1.0, s.strcold))
        s.stgdoy[3] = yrdoy
        if r(r(day.biomas) * s.plants) <= 1.0:
            s.istage = 5  # RI_Stress records a failed crop at index 5.
            s.plants = 0.0
            if s.presow:
                yr, doy = divmod(yrdoy, 1000)
                failure = [f"Day {yr:4} {doy:3}:", "Crop failure because of severe stress."]
                warning("RIPHEN", failure)
                # WRITE (NOUTDO,'(/,A78,/,A78,/)') MSG(1), MSG(2)
                overview.write("", f"{failure[0]:<78}", f"{failure[1]:<78}", "")
            _stress(s)
            s.istage = 6
        else:
            _stress(s)
            s.istage = 4
            s.sumdtt_3 = r(s.sumdtt + s.sumdtt_2)
            s.vegfrac = 1.0
            s.sumdtt = r(s.sumdtt - s.p3)
    elif s.istage == 4:
        s.xstage = r(4.5 + r(r(1.5 * s.sumdtt) / r(s.p5 * r(0.90))))
        s.idur1 += 1
        s.cumtmp = r(s.cumtmp + tempm)
        s.seedfrac = r(s.sumdtt / s.p5)
        s.vegfrac = 1.0
        if s.sumdtt < s.p4:
            return
        s.fertile = 1.0
        s.wstres = 1.0
        if s.iswwat == "Y":
            s.wstres = max(r(1.0 - r(s.csd1 / s.icsdur)), 0.0)
        s.stgdoy[4] = yrdoy
        _stress(s)
        s.istage = 5
        s.sumdtt_4 = s.sumdtt
        s.sumdtt = r(s.sumdtt - s.p4)
        s.stressw = max(s.si2[3], s.si2[4])
        s.emat = s.ism = 0
    elif s.istage == 5:
        s.xstage = r(6.0 + r(r(4.0 * s.sumdtt) / s.p5))
        s.idur1 += 1
        s.cumtmp = r(s.cumtmp + tempm)
        s.seedfrac = min(1.0, r(r(s.sumdtt + s.sumdtt_4) / s.p5))
        s.vegfrac = 1.0
        if r(day.lai) > r(1.0e-4) and s.sumdtt < r(r(0.90) * s.p5):
            return
        if s.ism <= 0:
            s.stgdoy[5] = yrdoy
            s.harvmat = s.sumdtt if s.itrans in (1, 4) else r(s.p5 + 40.0)
            s.ism = 1
            return
        if s.dtt < r(0.001) or r(day.tilno) <= 1.0:
            s.harvmat = s.sumdtt
        if s.ltrans and s.tf_gro:
            s.ndat += 1  # RI_PHENOL counts a second day during the tiller check.
        if s.sumdtt < s.harvmat:
            if r(day.tgrogrn) > r(0.12):
                return
            s.emat += 1
            if s.emat < 2:
                return
        s.stgdoy[12] = yrdoy
        s.tsgrwt = r(s.cumtmp / s.idur1)
        _stress(s)
        s.istage = 6
        s.seedfrac = 1.0
    elif s.istage == 6:
        s.stgdoy[6] = s.mdate = yrdoy
        s.crop_status = 1
        _stress(s)
        s.istage = 20
        s.cumdtt = s.dtt = 0.0
        s.stgdoy[20] = yrdoy
    # Early returns above deliberately skip PhaseInit.
    s.phase_init()
    if s.istage == 6 and s.itrans == 3:
        s.tf_gro = False
