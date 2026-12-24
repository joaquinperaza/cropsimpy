"""Van Genuchten parameters of the water retention curve of a soil layer (DSSAT-CSM ``RETC_VG``).

The capillary fringe above a water table needs the water retention curve of each layer: the
water content that the soil holds at a given height above the water table. DSSAT-CSM describes
it with the equation of van Genuchten, whose parameters (``alpha``, ``n`` and ``m = 1 - 1/n``)
it fits to 38 points of a curve built from the lower limit, the drained upper limit and the
saturation of the layer (Saxton and Rawls, 2006). The fit is the least-squares analysis of the
RETC code (van Genuchten, Leij and Yates, 1991), by Marquardt's method.

The Fortran mixes single and double precision: the properties of the soil are single-precision
numbers, some constants are single-precision literals, and the fit itself runs in double
precision. The translation rounds to single precision at the same places.

Arrays keep their Fortran indices: index 0 is not used.

Fortran source: ``Soil/SoilWater/RETC_VG.for`` (``RETC_VG``, ``MODEL_retc``, ``MATINV``,
``Retention``, ``calBrokCryPara``) and the part of ``Soil/SoilUtilities/SOILDYN.for`` that
calls them. Only the branches that ``RETC_VG`` runs with the options it fixes are translated
(retention data only, ``m = 1 - 1/n``); the statistics that RETC works out after the fit, which
DSSAT-CSM does not use, are left out.
"""

from math import atan2, exp, log, log10, sqrt

from cropsimpy.core.fortran import single
from cropsimpy.soil.texture import residual_water

STOPCR = single(0.00010)  # Relative change of the parameters at which the fit stops
MIT = 50  # Maximum number of iterations
NOB = 38  # Points of the retention curve


def _alog(value: float) -> float:
    """The natural logarithm of a single-precision number, in single precision (``ALOG``)."""
    return single(log(value))


def calbrokcrypara(
    texture: str, wcs: float, wcpwp: float, wcfc: float
) -> tuple[float, float, float]:
    """Return the residual water content and the Brooks and Corey parameters of a layer.

    ``wcs``, ``wcpwp`` and ``wcfc`` are the saturation, the lower limit and the drained upper
    limit, single-precision numbers. Returns the residual water content (single precision), the
    bubbling pressure ``hb`` (kPa) and ``lambda``.
    """
    coarse = texture in ("Sand", "LoamySand", "SandyLoam")
    wcr = single(residual_water(texture, wcpwp))
    # ln(1500/10) for coarse soils, whose drained upper limit is at 10 kPa, ln(1500/33) for
    # the others.
    temp = single(5.0106) if coarse else single(3.8166)
    lambda_ = single(_alog(single(single(wcfc - wcr) / single(wcpwp - wcr))) / temp)
    hb = 1500.0 * single(single(wcpwp - wcr) / single(wcs - wcr)) ** (1.0 / lambda_)
    return wcr, hb, lambda_


def retention(
    texture: str, ll: float, dul: float, sat: float, h_bub: float
) -> tuple[list[float], list[float]]:
    """Return 38 points of the retention curve of a layer: water contents and tensions (cm).

    ``ll``, ``dul`` and ``sat`` are single-precision numbers and ``h_bub`` is the bubbling
    pressure, kPa. The curve goes from the lower limit (1500 kPa) to the drained upper limit
    (33 kPa, 10 kPa in coarse soils) in 30 steps and from there to saturation in 7.
    """
    sw_rawls = [0.0] * (NOB + 1)
    h_rawls = [0.0] * (NOB + 1)
    coarse = texture in ("Sand", "LoamySand", "SandyLoam")
    # Tension at the drained upper limit, kPa
    hdul = 10.0 if coarse else 33.0

    bparam = single(single(_alog(1500.0) - _alog(hdul)) / single(_alog(dul) - _alog(ll)))
    aparam = exp(_alog(hdul) + (bparam * _alog(dul)))

    # From the lower limit to the drained upper limit
    sw_rawls[1] = ll
    h_rawls[1] = aparam * (sw_rawls[1] ** (-bparam))
    tempstep = single(single(dul - ll) / 30)
    for i in range(2, 32):
        sw_rawls[i] = ll + tempstep * (i - 1)
        h_rawls[i] = aparam * (sw_rawls[i] ** (-bparam))

    # From the drained upper limit to saturation
    tempstep = single(single(sat - dul) / 7)
    for i in range(32, 39):
        sw_rawls[i] = sw_rawls[i - 1] + tempstep
        h_rawls[i] = hdul - ((sw_rawls[i] - dul) * (hdul - h_bub) / single(sat - dul))
    for i in range(1, NOB + 1):
        h_rawls[i] = h_rawls[i] * single(10.197)  # kPa to cm
    return sw_rawls, h_rawls


def model_retc(b: list[float], x: list[float], indx: list[int]) -> list[float]:
    """Return the water content of the curve with parameters ``b`` at the tensions ``x``.

    ``b`` holds the parameters being fitted in its first places and all of them in places 8 to
    14 (residual and saturated water content, ``alpha``, ``n``, ``m``); the routine copies the
    first into the second, as the Fortran does, and keeps ``n`` above 1.005.
    """
    y = [0.0] * (NOB + 1)
    k = 0
    for i in range(8, 15):
        if indx[i - 7] == 0:
            continue
        k = k + 1
        b[i] = b[k]
    wcr = b[8]
    wcs = b[9]
    alpha = b[10]
    ind = indx[1] + indx[2] + indx[3] + indx[4]
    b[11] = max(1.005, b[11])
    b[12] = 1.0 - 1.0 / b[11]
    if indx[4] == 1:
        b[ind] = b[11]
    rn = b[11]
    rm = b[12]

    for i in range(1, NOB + 1):
        ax = alpha * x[i]
        if ax < 1.0e-20:
            rwc = 1.0
        else:
            ex = rn * log10(ax)
            if not ex > -10.0:
                rwc = 1.0
            elif ex < 10.0:
                rwc = (1.0 + ax**rn) ** (-rm)
            else:
                ex = rm * ex
                if ex < 30.0:
                    rwc = ax ** (-rm * rn)
                else:
                    rwc = 0.0
        y[i] = wcr + (wcs - wcr) * rwc
    return y


def matinv(a: list[list[float]], np: int, b: list[float]) -> None:
    """Invert the matrix ``a`` in place and solve the system for ``b`` (Gauss-Jordan)."""
    indx = [[0, 0, 0] for _ in range(8)]
    ir = 0
    ic = 0
    i = 0
    while True:
        amax = -1.0
        for j in range(1, np + 1):
            if indx[j][1] != 0:
                continue
            for k in range(1, np + 1):
                if indx[k][1] != 0:
                    continue
                p = abs(a[j][k])
                if p <= amax:
                    continue
                ir = j
                ic = k
                amax = p
        if amax <= 0.0:
            break
        indx[ic][1] = ir
        if ir != ic:
            for m in range(1, np + 1):
                p = a[ir][m]
                a[ir][m] = a[ic][m]
                a[ic][m] = p
            p = b[ir]
            b[ir] = b[ic]
            b[ic] = p
            i = i + 1
            indx[i][2] = ic
        p = 1.0 / a[ic][ic]
        a[ic][ic] = 1.0
        for m in range(1, np + 1):
            a[ic][m] = a[ic][m] * p
        b[ic] = b[ic] * p
        for k in range(1, np + 1):
            if k == ic:
                continue
            p = a[k][ic]
            a[k][ic] = 0.0
            for m in range(1, np + 1):
                a[k][m] = a[k][m] - a[ic][m] * p
            b[k] = b[k] - b[ic] * p
    while i != 0:
        ic = indx[i][2]
        ir = indx[ic][1]
        for k in range(1, np + 1):
            p = a[k][ir]
            a[k][ir] = a[k][ic]
            a[k][ic] = p
        i = i - 1


def retc_vg(
    texture: str, ksat: float, ll: float, dul: float, sat: float, wcr: float, h_bub: float
) -> tuple[float, float, float]:
    """Fit the van Genuchten parameters of a layer. Returns ``alpha`` (1/cm), ``m`` and ``n``.

    ``ksat``, ``ll``, ``dul``, ``sat`` and ``wcr`` are single-precision numbers, and so are the
    three results; ``h_bub`` is the bubbling pressure (kPa). The residual and the saturated
    water content are not fitted.
    """
    b = [0.0] * 15
    tb = [0.0] * 15
    th = [0.0] * 15
    b[8] = wcr
    b[9] = sat
    b[10] = single(0.059545455)  # First guesses: the means of the RETC manual
    b[11] = single(1.258181818)
    b[12] = 1.0 - 1.0 / b[11]
    b[13] = 0.5
    b[14] = ksat
    # 1: the parameter is fitted (alpha and n)
    indx = [0, 0, 0, 1, 1, 0, 0, 0]

    # The points of the curve are the observations.
    y, x = retention(texture, ll, dul, sat, h_bub)
    w = [1.0] * (NOB + 1)

    b[11] = max(1.05, b[11])
    b[12] = 1.0 - 1.0 / b[11]
    for i in range(1, NOB + 1):
        x[i] = max(x[i], 1.0e-5)

    # Unknown parameters
    np = 0
    for i in range(8, 15):
        tb[i] = b[i]
        if indx[i - 7] != 0:
            np = np + 1
            b[np] = b[i]
            tb[np] = b[i]
            th[np] = b[i]
        th[i] = b[i]
    ga = single(0.05)
    derl = 0.002

    # Least-squares analysis
    f = model_retc(th, x, indx)
    r = [0.0] * (NOB + 1)
    ssq = 0.0
    for i in range(1, NOB + 1):
        r[i] = w[i] * (y[i] - f[i])
        ssq = ssq + r[i] * r[i]
    nit = 0

    delz = [[0.0] * 8 for _ in range(NOB + 1)]
    q = [0.0] * 8
    d = [[0.0] * 8 for _ in range(8)]
    e = [0.0] * 8
    p = [0.0] * 8
    phi = [0.0] * 8
    sumb = 0.0
    while True:
        nit = nit + 1
        ga = single(0.05) * ga
        for j in range(1, np + 1):
            temp = th[j]
            th[j] = (1.0 + derl) * th[j]
            q[j] = 0.0
            column = model_retc(th, x, indx)
            for i in range(1, NOB + 1):
                delz[i][j] = w[i] * (column[i] - f[i])
                q[j] = q[j] + delz[i][j] * r[i]
            q[j] = q[j] / (th[j] * derl)
            th[j] = temp

        # Steepest descent
        for i in range(1, np + 1):
            for j in range(1, i + 1):
                total = 0.0
                for k in range(1, NOB + 1):
                    total = total + delz[k][i] * delz[k][j]
                d[i][j] = total / (th[i] * th[j] * derl**2)
                d[j][i] = d[i][j]
            e[i] = sqrt(d[i][i])

        accepted = False
        while not accepted:
            # The scaled moment matrix
            a = [[0.0] * 8 for _ in range(8)]
            for i in range(1, np + 1):
                for j in range(1, np + 1):
                    a[i][j] = d[i][j] / (e[i] * e[j])
            for i in range(1, np + 1):
                p[i] = q[i] / e[i]
                phi[i] = p[i]
                a[i][i] = a[i][i] + ga
            matinv(a, np, p)

            # P/E is the correction vector
            step = 1.0
            while True:
                for i in range(1, np + 1):
                    tb[i] = p[i] * step / e[i] + th[i]
                changed_sign = False
                for i in range(1, np + 1):
                    if th[i] * tb[i] <= 0.0:
                        changed_sign = True
                        break
                if not changed_sign:
                    f = model_retc(tb, x, indx)
                    sumb = 0.0
                    for i in range(1, NOB + 1):
                        r[i] = w[i] * (y[i] - f[i])
                        sumb = sumb + r[i] * r[i]
                sum1 = 0.0
                sum2 = 0.0
                sum3 = 0.0
                for i in range(1, np + 1):
                    sum1 = sum1 + p[i] * phi[i]
                    sum2 = sum2 + p[i] * p[i]
                    sum3 = sum3 + phi[i] * phi[i]
                arg = sum1 / sqrt(sum2 * sum3)
                arg1 = 0.0
                if np > 1:
                    # An invalid operation, which stops DSSAT-CSM, if rounding takes ARG above 1
                    arg1 = sqrt(1.0 - arg * arg)
                angle = single(57.29578) * atan2(arg1, arg)

                if not changed_sign and (sumb - ssq) / ssq < 1.0e-5:
                    accepted = True
                    break
                if angle - 30.0 <= 0.0:
                    step = 0.5 * step
                    continue
                ga = 20.0 * ga
                break

        for i in range(1, 15):
            th[i] = tb[i]
        converged = True
        for i in range(1, np + 1):
            if abs(p[i] * step / e[i]) / (1.0e-20 + abs(th[i])) - STOPCR > 0.0:
                converged = False
                break
        if converged:
            break
        ssq = sumb
        if not nit <= MIT:
            break

    alphavg = th[10]
    nvg = th[11]
    mvg = th[12]
    return single(alphavg), single(mvg), single(nvg)


def van_genuchten(
    texture: str, swcn: float, ll: float, dul: float, sat: float, wcr: float
) -> tuple[float, float, float]:
    """Return the van Genuchten parameters that ``SOILDYN`` fits to a layer: alpha, m, n.

    The arguments are the texture class of the layer, its saturated hydraulic conductivity, its
    lower limit, drained upper limit and saturation, as read at the start of the run, and its
    residual water content (that of the soil file, if it has one). A layer whose limits do not
    differ (``DUL = LL`` or ``SAT = DUL``), among others, has no fit: it divides by their
    differences and takes their logarithms, and DSSAT-CSM, compiled to trap the invalid
    operations, stops, whether or not the run needs the curve.
    """
    ll = single(ll)
    dul = single(dul)
    sat = single(sat)
    try:
        _, hb, _ = calbrokcrypara(texture, sat, ll, dul)
        return retc_vg(texture, single(swcn), ll, dul, sat, single(wcr), hb)
    except (ArithmeticError, ValueError, TypeError) as error:
        raise _not_fitted(ll, dul, sat) from error


def brooks_corey(texture: str, sat: float, ll: float, dul: float) -> tuple[float, float]:
    """Return the bubbling pressure (kPa) and ``lambda`` of a layer, which ``SOILDYN`` reports.

    It works them out also for a layer whose van Genuchten parameters are in the soil file, and
    limits that do not allow it stop DSSAT-CSM too.
    """
    ll, dul, sat = single(ll), single(dul), single(sat)
    try:
        return calbrokcrypara(texture, sat, ll, dul)[1:]
    except (ArithmeticError, ValueError, TypeError) as error:
        raise _not_fitted(ll, dul, sat) from error


def _not_fitted(ll: float, dul: float, sat: float) -> FloatingPointError:
    """The stop of a layer whose limits give no curve (a complex power is a ``TypeError``)."""
    return FloatingPointError(
        "the water retention curve of a soil layer cannot be fitted to its lower limit "
        f"({ll:.3f}), drained upper limit ({dul:.3f}) and saturation ({sat:.3f}): DSSAT-CSM "
        "stops with a floating point exception (RETC_VG)"
    )
