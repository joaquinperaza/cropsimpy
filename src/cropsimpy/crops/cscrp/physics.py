"""Soil layers, canopy energy balance and CROPSIM utilities from CSCRP.for and CSUTS.for."""

from math import sqrt

from cropsimpy.core.fortran import single as f
from cropsimpy.core.precision import exp, powf
from cropsimpy.spam._optics import logf
from cropsimpy.weather._real import vpslop_real as vpslop


def csidlayr(nlayr, dlayr, depth):
    """Identify the first layer whose bottom reaches the requested depth."""
    bottom = 0.0
    for layer in range(1, nlayr + 1):
        bottom = f(bottom + dlayr[layer])
        if depth <= bottom:
            return layer
    return nlayr


def csvpsat(t):
    """CROPSIM saturation vapour pressure, Pa."""
    return f(f(610.78) * f(exp(f(f(f(17.269) * t) / f(t + f(237.30))))))


def csyval(x, x1, y1, x2, y2):
    """CSYVAL extrapolates below the first point and caps at the second ordinate."""
    return min(y2, f(y1 + f(f(f(y2 - y1) * f(x - x1)) / f(x2 - x1))))


def evapo(s, rcrop, task):
    """The Penman, Penman-Monteith, Priestley-Taylor and energy budget calculations."""
    tmax, tmin, srad, clouds = s.tmax, s.tmin, s.srad, s.clouds
    rt = f(f(8.314) * f(f(f(tmax + tmin) * 0.5) + 273.0))
    vpair = csvpsat(s.tdew)
    dair = f(f(f(f(0.1) * 18.0) / rt) * f(f(f(101300.0 - vpair) / f(0.622)) + vpair))
    lhvap = f(f(2501.0 - f(f(f(2.373) * f(tmax + tmin)) * 0.5)) * 1000.0)
    psycon = f(f(1005.0 * 101300.0) / f(f(0.622) * lhvap))
    vpd = f(f(f(csvpsat(tmax) + csvpsat(tmin)) / 2.0) - vpair)
    slope = f(f(vpslop(tmax) + vpslop(tmin)) / 2.0)
    eopen = eomp = eopt = 0.0
    if task == "M":
        # gfortran writes (TMAX+273.)**4 as the square of the REAL square
        tk4 = f(f(_square(_square(f(tmax + 273.0))) + _square(_square(f(tmin + 273.0)))) / 2)
        radb = f(
            f(f(f(4.903e-9) * tk4) * f(f(0.4) - f(f(0.005) * f(sqrt(vpair)))))
            * f(f(f(1.1) * f(1.0 - clouds)) - f(0.1))
        )
        rnet = f(f(f(1.0 - s.albedo) * srad) - radb)
        rnetmg = f(f(rnet / lhvap) * 1e6)
        wfnfao = f(f(0.0027) * f(1.0 + f(f(0.01) * s.windsp)))
        eopen = f(f(f(slope * rnetmg) + f(f(psycon * wfnfao) * vpd)) / f(slope + psycon))
        eomp = f(
            f(
                f(slope * rnetmg)
                + f(
                    f(f(f(f(dair * f(0.01)) * 1005.0) * f(1e-6)) * vpd) / f(s.ratm * f(1.157407e-5))
                )
            )
            / f(slope + f(psycon * f(1.0 + f(rcrop / s.ratm))))
        )
        td = f(f(f(0.6) * tmax) + f(f(0.4) * tmin))
        eeq = f(f(f(srad * f(23.923)) * f(f(2.04e-4) - f(f(1.83e-4) * s.albedo))) * f(td + 29.0))
        eopt = f(eeq * f(1.1))
        if tmax > 35.0:
            eopt = f(eeq * f(f(f(tmax - 35.0) * f(0.05)) + f(1.1)))
        elif tmax < 5.0:
            eopt = f(f(eeq * f(0.01)) * f(exp(f(f(0.18) * f(tmax + 20.0)))))
    tair = f(f(tmax + tmin) / 2.0)
    sigma = f(f(5.673) * f(1e-8))
    emisa = f(f(0.61) + f(f(0.05) * f(sqrt(f(vpair / 100)))))
    emisac = f(emisa + f(clouds * f(f(1.0 - emisa) - f(8.0 / f(tair + 273.0)))))
    dlw = f(f(f(emisac * sigma) * powf(f(tair + 273.0), 4.0)) * f(86400 * f(1e-6)))
    rhoa = f(f(f(3.4838) * 100000.0) / f(tair + 273.0))
    htvap = f(f(2500.3) - f(f(2.297) * tair))
    tcan = tair
    addvar = subvar = 1.0
    conversion = f(1e6 / 86400.0)
    for _ in range(20):
        hfluxc = f(f(f(f(f(1.005) * rhoa) * f(tcan - tair)) / f(s.ratm * f(0.6))) / conversion)
        if task != "C":
            lefluxc = f(
                f(
                    f(f(f(f(htvap * rhoa) * f(0.622)) / 100000.0) * f(csvpsat(tcan) - vpair))
                    / f(rcrop + f(s.ratm * f(0.6)))
                )
                / conversion
            )
        else:
            lefluxc = f(f(s.eo / 1e6) * lhvap)
        ulw = f(f(sigma * powf(f(tcan + 273.0), 4.0)) / conversion)
        delta = f(f(srad + dlw) - f(f(ulw + hfluxc) + lefluxc))
        if delta > 0:
            subvar = _step(addvar, subvar)
            tcan = f(tcan + addvar)
        elif delta < 0:
            addvar = _step(subvar, addvar)
            tcan = f(tcan - subvar)
        if abs(delta) < 1.0:
            break
    return eopen, eomp, eopt, f(f(lefluxc / lhvap) * 1e6), tcan


def _square(value):
    return f(value * value)


def _step(previous, current):
    if previous >= 1.0:
        return 0.5
    if previous >= 0.5:
        return f(0.3)
    if previous >= f(0.3):
        return f(0.2)
    if previous >= f(0.2):
        return f(0.1)
    return current


def root_water(s):
    """CSCRPROOTWU, used only for standalone FileX input outside the CSM."""
    if s.iswwat == "N":
        return
    if not hasattr(s, "tss"):
        s.tss = [0.0] * 21
    wup = [0.0] * 21
    s.trwup = 0.0
    for l in range(1, s.nlayr + 1):
        if s.rlv[l] <= f(1e-5) or s.sw[l] <= s.ll[l]:
            if l == 1 and s.rtdep <= s.dlayr[1] and s.sw[2] > s.ll[2]:
                wup[l] = f(s.eop * f(0.1))
        else:
            swcon2 = 45.0 if s.ll[l] > f(0.3) else f(120.0 - f(250.0 * s.ll[l]))
            rwup = f(
                f(f(1.32e-3) * f(exp(min(f(swcon2 * f(s.sw[l] - s.ll[l])), 40.0))))
                / f(f(7.01) - logf(s.rlv[l]))
            )
            wfewu = 1.0
            if s.rwupm > 0:
                space = f(s.sat[l] - s.sw[l])
                s.tss[l] = 0.0 if space < s.rwupm else s.tss[l] + 1
                if s.tss[l] > 2:
                    wfewu = f(1.0 - f(1.0 - min(1.0, max(0.0, f(space / s.rwupm)))))
            rwup = min(rwup, f(s.rwumx * wfewu))
            wup[l] = f(f(rwup * s.rlv[l]) * s.dlayr[l])
            if s.mewnu in ("W", "B"):
                rlfw = max(0.0, min(1.0, f(s.rlv[l] / s.rlfwu))) if s.rlfwu > 0 else 1.0
                wup[l] = f(f(s.dlayr[l] * f(s.sw[l] - s.ll[l])) * rlfw)
        s.trwup = f(s.trwup + wup[l])
        if s.rlv[l] <= 0:
            break
    s.trwu = 0.0
    if s.trwup > 0:
        demand = f(s.eop * f(0.1))
        wupr = f(s.trwup / demand) if demand > 0 else 0.0
        wuf = (
            f(demand / s.trwup)
            if wupr >= s.wfeu
            else f(1.0 - f(f(max(0.0, wupr) / s.wfeu) * f(1.0 - f(1.0 / s.wfeu))))
        )
        for l in range(1, s.nlayr + 1):
            s.uh2o[l] = f(wup[l] * wuf)
            s.trwu = f(s.trwu + s.uh2o[l])
        if s.wtdep > 0 and s.rtdep >= s.wtdep:
            s.trwu = demand
            s.trwup = f(20.0 * demand)
    else:
        s.uh2o = [0.0] * 21


def canopy_layers(s):
    """Allocate green and active leaf area by height (CSCRP.for:483-612).

    In Cscrplayers CAID is local and equals LAI. The crop's CAID also includes
    stems and ears and must not be overwritten here. Each layer traverses the
    cohorts from newest to oldest, carrying the excess down to the next layer.
    """
    from cropsimpy.crops.csuts import yvalxy

    s.lail = [0.0] * 31
    s.laila = [0.0] * 31
    s.laia = 0.0
    if s.lai <= 0:
        return
    thickness = 10.0
    while True:
        count = int(f(s.canht / thickness)) + 1
        top = f(s.canht % thickness)
        if top <= 0:
            count -= 1
            top = thickness
        if count <= 30:
            break
        thickness = f(thickness * 2.0)
    upper = 1.0
    carry = active_carry = 0.0
    base = s.canht
    for layer in range(count, 0, -1):
        base = f(base - (top if layer == count else thickness))
        lower = yvalxy(s.chtpc, s.clapc, f(base / s.canht))
        capacity = f(s.lai * f(upper - lower))
        area = active = 0.0
        for cohort in range(s.lnumsg, 0, -1):
            green = f(s.lap[cohort] - s.laps[cohort])
            area = f(f(area + carry) + f(f(green * s.pltpop) * f(0.0001)))
            active = f(active + active_carry)
            if green > 0:
                healthy = f(green - s.lapp[cohort])
                active = f(active + f(f(healthy * s.pltpop) * f(0.0001)))
            carry = active_carry = 0.0
            if area >= capacity:
                carry = f(area - capacity)
                active_carry = f(f(active * carry) / area) if area else float("nan")
                area = f(area - carry)
                active = f(active - active_carry)
        s.lail[layer] = area
        s.laila[layer] = active
        s.laia = f(s.laia + active)
        upper = lower
