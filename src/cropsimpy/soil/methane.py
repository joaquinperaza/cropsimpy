"""Methane: its production, oxidation, storage and emission (DSSAT-CSM ``MethaneDynamics``).

Every day the carbon that the decomposition of the organic matter releases as CO2 in each
layer (``newCO2`` of the organic matter module) is the substrate of the methane. Where the soil
is wet enough (its air-filled pores, less than 30% of its pores) and the alternative electron
acceptors of the soil (a buffer, from the soil analysis or 26.5 mol of C equivalent per m3)
are used up, part of it becomes methane; the rest is respired as CO2 and reduces the buffer,
which a drier soil oxidizes again. The fluxes of the methane produced (consumed by the
methanotrophs, leached, carried to the air through the roots or by ebullition, or diffusing)
are split by the steady-state model of oxygen and methane of J. Arah, solved over 51 depths
from the top of the bund (100 mm above the soil) to the bottom of the profile. Methane stored
in the flood water and in the soil escapes, half of it each day, when the field is not
flooded.

The module runs whenever nitrogen is simulated, flooded or not: in an upland field the soil
produces methane on the days its layers are nearly saturated.

The steady-state model is solved by Newton-Raphson iterations that stop when the change of
the concentrations no longer decreases. Under flood water that point depends on the rounding
of every operation: in double precision the iterations stop at other points than DSSAT-CSM's,
and the fluxes of a day can differ by a third. The model is therefore computed in single
precision, operation by operation, in the order of the Fortran (`f`, which is
`cropsimpy.core.fortran.single`, rounds each result), and so are the values it is given.

The literal translation of the solver (``Pseudo``, ``NewtonRaphson``, ``Thomas`` and the rate
functions) is kept in `ArahModel` (`ArahModel.literal`), but the model solves with a faster
version of it, which gives the same concentrations and fluxes to the last bit: every value that
the model keeps is computed with the same single-precision operations, on the same values and
in the same order. The faster version

- computes once what the Fortran computes again in every iteration although it does not
  change: the coefficients that depend only on the water, the air and the roots of the day,
  the terms that depend only on the substances that an iteration does not change, and the
  interpolation of the layers to the 51 depths;
- does not compute what cannot change: where the consumption of oxygen (without methane
  production, the oxidation of methane alone) is too small to change the diagonal of its
  equations in single precision (`ArahModel._o2_bounds` proves it at each depth), and where
  the diagonal of the buffer or of methane is that of the concentration it was last computed
  for;
- does not repeat a step: the next ``Pseudo`` of a substance often starts with the step that
  the last one rejected, from the same profile, and if its equations are the same the result
  of that step is kept (`_pseudo_fast`);
- compares the changes of the profiles (``assess``, ``compare``), which decide only when the
  iterations stop and are never kept, in double precision, within a proven bound of their
  single-precision values, and computes those exactly when a comparison falls within the bound
  (`_Change`).

Where its conditions do not hold, the faster version computes every operation of the Fortran,
and a day whose coefficients are not all finite numbers is solved with the literal translation.
So is a day whose equations have a null pivot at the bottom of the profile (`_NullPivotError`):
``Thomas`` then takes for the last depth what its array has at the depth above, which it has not
computed yet: the correction of the iteration before, or of the substance solved before.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer. The
arrays of the steady-state model are indexed by substance (1 organic matter, 2 oxygen, 3 the
buffer, 4 methane) and by depth (1 to 51).

Fortran source: ``Soil/GHG/Methane.for`` (``MethaneDynamics``, ``OpMethane``),
``Soil/GHG/Methmod.for`` (``MethaneConstants``, ``MethaneVariables``, ``Setup``,
``SteadyState``, ``Pseudo``, ``CalculateTotals`` and the routines they call) and the daily
values that ``OpGHG`` of ``Soil/GHG/GHG_mod.for`` writes to ``GHG.OUT``.
"""

from array import array
from collections.abc import Sequence
from math import fsum, isfinite

from cropsimpy.core.fortran import NL, single, single_buffer

# The result of one operation of the Fortran, a REAL: the steady-state model is computed in
# single precision (see the module docstring), and the short name keeps its formulas readable.
f = single

# The loops of the solver round each operation through this buffer of one REAL:
# ``_R[0] = x * y`` then ``_R[0]`` is ``f(x * y)`` without the cost of a call.
_R = single_buffer()


# MethaneConstants (single-precision constants, as the Fortran literals are)
LARGE = f(1.0e6)
SMALL = f(1.0e-6)
OM, O2, BB, CH4 = 1, 2, 3, 4  # Substances: organic matter, oxygen, buffer, methane
STEPS = 51  # Depths of the steady-state model
NITERATIONS = 100  # Declared, not used
EBULLK = f(86400.0)  # Ebullition coefficient, 1/d
SOLUB = (0.0, 0.0, f(1.23), 0.0, f(1.31))  # Solubility in water at 25 degrees, mol/m3
ALPHA = (0.0, 0.0, f(0.03), f(1.0e9), f(0.03))  # Solubility constant (aqueous / gaseous)
DA = (0.0, 0.0, f(2.02e-5), 0.0, f(1.06e-5))  # Gaseous diffusion constants, m2/s
DW = (0.0, 0.0, f(2.00e-9), f(1.5e-9), f(1.49e-9))  # Aqueous diffusion constants, m2/s
# Inhibition efficiency of a substance on the reduction of another, ETA[sub1][sub2]
ETA = (
    (0.0,) * 5,
    (0.0, 0.0, 0.0, 0.0, 0.0),
    (0.0, 0.0, 0.0, 100.0, 400.0),
    (0.0, 0.0, 0.0, 0.0, 200.0),
    (0.0, 0.0, 0.0, 0.0, 0.0),
)
# Michaelis constants, mol/m3, K[sub1][sub2]: of respiration, of the oxidation of O2 and CH4
K = (
    (0.0,) * 5,
    (0.0, 0.0, 0.0, 0.0, 0.0),
    (0.0, f(0.22), 0.0, 0.0, f(0.33)),
    (0.0, 1.00, 0.0, 0.0, 0.0),
    (0.0, 0.0, f(0.44), 0.0, 0.0),
)

# MethaneDynamics
SPD = f(24.0 * 3600.0)  # Seconds per day
REFHEIGHT = 100.0  # The top of the steady-state model: the top of the bund, mm
BUFFERREGENRATE = f(0.070)  # Reoxidation of the buffer, 1/d
FRAC_AFPMAX = f(0.30)  # Air-filled porosity, as a fraction of the porosity, below which
#                        methane is produced
LAMDA_RHO = f(0.00015)  # Root transmissivity per root length, m of air per m of root

# The solver
TINY = f(1.0e-30)  # The smallest pivot of the Thomas algorithm (its zero-divide checks)
ALPHA_G = ALPHA[O2]  # The solubility constant of oxygen, which is that of methane too
K21 = K[O2][OM]  # Michaelis constants of the consumption of oxygen and methane
K24 = K[O2][CH4]
K42 = K[CH4][O2]
_ZEROS = [0.0] * (STEPS + 1)


class _NullPivotError(ArithmeticError):
    """The last pivot of the Thomas algorithm is null: `_thomas` alone has what DSSAT-CSM uses."""


class Totals:
    """The fluxes of a substance over the profile (``TSubstance``), mol/m2/s."""

    def __init__(self, ident: int) -> None:
        self.id = ident
        self.diffusion = 0.0  # Never computed by DSSAT-CSM
        self.leaching = 0.0
        self.production = 0.0
        self.consumption = 0.0
        self.rootfluxin = 0.0
        self.rootfluxout = 0.0
        self.ebullition = 0.0
        self.storage = 0.0
        self.storageflux = 0.0


class ArahModel:
    """The steady-state model of oxygen and methane of J. Arah (``Methmod.for``).

    `first_run` tells whether this is the first season that the model runs in a DSSAT-CSM
    session: its first call (``Setup``) changes a module constant, the surface concentration of
    the buffer (``ya0``), so that DSSAT-CSM starts the profile with a buffer of 1.E-3 mol/m3 in
    the first run that calls it in a session and with none in the runs after it
    (`setup_was_called`).

    `setup` and `steady_state` compute with the faster version of the solver (see the module
    docstring); with `literal` set they compute with the literal translation, which gives the
    same results more slowly.
    """

    literal = False  # Solve with the literal translation of the Fortran

    def __init__(self, first_run: bool = True) -> None:
        # Surface gas concentration, mol/m3
        self.ya0 = [0.0, 0.0, f(7.76), f(-1.0e-3), f(7.5e-5)]
        self.ys0 = [0.0] * 5
        if not first_run:
            # The first call of a session has already turned the buffer to zero.
            self.ya0[BB] = 0.0
        size = STEPS + 1
        self.z = [0.0] * size  # Depth, m
        self.epsilon = [0.0] * size  # Air-filled porosity, m3/m3
        self.lamda = [0.0] * size  # Root transmissivity, 1/s
        self.theta = [0.0] * size  # Water content, m3/m3
        self.l = [0.0] * size  # Leaching rate (L of the Fortran), m3/m3/s
        self.rho = [0.0] * size  # Never set: interpolated as zeros
        self.dd = [[0.0] * size for _ in range(5)]  # Diffusion constant, m2/s
        self.ll = [[0.0] * size for _ in range(5)]  # Root transport factor, 1/s
        self.vv = [[0.0] * size for _ in range(5)]  # Reaction potential, mol/m3/s
        self.yy = [[0.0] * size for _ in range(5)]  # Concentration, mol/m3
        # The derivatives of the soluble and gaseous concentrations, which depend only on the
        # water and air of each depth: computed once a day, when the model is set up
        self.dys = [[0.0] * size for _ in range(5)]
        self.dya = [[0.0] * size for _ in range(5)]
        self.inityy = [[0.0] * size for _ in range(5)]
        self.h = 0.0  # Depth step, m
        self.lz = 0.0  # Leaching rate at the bottom, m3/m2/s
        self.lamda_rho = LAMDA_RHO
        self.tsubstrate = 0.0
        self.firsttime = True
        self.oxy = Totals(O2)
        self.meth = Totals(CH4)
        # The faster solver: the interpolation of each profile of layer depths, and what `setup`
        # prepares for the day (see `_prepare`)
        self._plans: dict[bytes, _Plan] = {}
        self._day: _Day | None = None

    def setup_was_called(self) -> None:
        """Note that ``Setup`` ran in the session: the buffer of its next profile is zero."""
        self.ya0[BB] = 0.0

    # ----------------------------------------------------------------------------------------
    # Phase conversions

    def ys(self, s: int, i: int, y: list[list[float]]) -> float:
        """Soluble concentration from the bulk one."""
        if ALPHA[s] >= LARGE:
            if self.theta[i] > 0.0:
                return f(y[s][i] / self.theta[i])
            return 0.0
        return f(f(ALPHA[s] * y[s][i]) / f(self.epsilon[i] + f(ALPHA[s] * self.theta[i])))

    def dys_dy(self, s: int, i: int) -> float:
        return self.dys[s][i]

    def _dys_dy(self, s: int, i: int) -> float:
        if ALPHA[s] >= LARGE:
            if self.theta[i] > 0.0:
                return f(1.0 / self.theta[i])
            return 0.0
        return f(ALPHA[s] / f(self.epsilon[i] + f(ALPHA[s] * self.theta[i])))

    def ya(self, s: int, i: int, y: list[list[float]]) -> float:
        """Gaseous concentration from the bulk one."""
        if ALPHA[s] >= LARGE:
            return 0.0
        return f(y[s][i] / f(self.epsilon[i] + f(self.theta[i] * ALPHA[s])))

    def dya_dy(self, s: int, i: int) -> float:
        return self.dya[s][i]

    def _dya_dy(self, s: int, i: int) -> float:
        if ALPHA[s] >= LARGE:
            return 0.0
        return f(1.0 / f(self.epsilon[i] + f(self.theta[i] * ALPHA[s])))

    # ----------------------------------------------------------------------------------------
    # Rates and their derivatives

    def ii(self, s: int, i: int, y: list[list[float]]) -> float:
        """Inhibition."""
        factor = 1.0
        for su in range(O2, s):
            factor = f(factor / f(1.0 + f(ETA[su][s] * self.ys(su, i, y))))
        return factor

    def oo(self, s: int, i: int, y: list[list[float]]) -> float:
        """Apparent production from root transport."""
        return f(self.ll[s][i] * self.ya(s, 1, y))

    def pp(self, s: int, i: int, y: list[list[float]]) -> float:
        """Production."""
        if s == CH4:
            return f(self.ii(CH4, i, y) * self.vv[OM][i])
        return 0.0

    def qq(self, s: int, i: int, y: list[list[float]]) -> float:
        """Consumption."""
        vv = self.vv
        if s == O2:
            ys_o2 = self.ys(O2, i, y)
            term1 = f(f(vv[O2][i] * ys_o2) / f(K[O2][OM] + ys_o2))
            term2 = f(f(f(2.0 * vv[CH4][i]) * ys_o2) / f(K[O2][CH4] + ys_o2))
            ys_ch4 = self.ys(CH4, i, y)
            term2 = f(f(term2 * ys_ch4) / f(K[CH4][O2] + ys_ch4))
            return f(term1 + term2)
        if s == BB:
            ys_bb = self.ys(BB, i, y)
            return f(f(vv[BB][i] * ys_bb) / f(K[BB][OM] + ys_bb))
        if s == CH4:
            ys_o2 = self.ys(O2, i, y)
            value = f(f(vv[CH4][i] * ys_o2) / f(K[O2][CH4] + ys_o2))
            ys_ch4 = self.ys(CH4, i, y)
            return f(f(value * ys_ch4) / f(K[CH4][O2] + ys_ch4))
        return 0.0

    def q_y(self, s: int, i: int, y: list[list[float]]) -> float:
        vv = self.vv
        if s == O2:
            dys = self.dys_dy(O2, i)
            ys_o2 = self.ys(O2, i, y)
            term1 = f(f(vv[O2][i] * dys) / f(K[O2][OM] + ys_o2))
            term2 = f(f(f(2.0 * vv[CH4][i]) * dys) / f(K[O2][CH4] + ys_o2))
            ys_ch4 = self.ys(CH4, i, y)
            term2 = f(f(term2 * ys_ch4) / f(K[CH4][O2] + ys_ch4))
            return f(term1 + term2)
        if s == BB:
            return f(f(vv[BB][i] * self.dys_dy(BB, i)) / f(K[BB][OM] + self.ys(BB, i, y)))
        if s == CH4:
            ys_o2 = self.ys(O2, i, y)
            value = f(f(vv[CH4][i] * ys_o2) / f(K[O2][CH4] + ys_o2))
            return f(f(value * self.dys_dy(CH4, i)) / f(K[CH4][O2] + self.ys(CH4, i, y)))
        return 0.0

    def dq_dy(self, s: int, i: int, y: list[list[float]]) -> float:
        vv = self.vv
        if s == O2:
            # The parentheses of the Fortran put the second term in the denominator of the
            # first.
            ys_o2 = self.ys(O2, i, y)
            ys_ch4 = self.ys(CH4, i, y)
            a = f(K[O2][OM] + ys_o2)
            term = f(f(f(2.0 * vv[CH4][i]) * ys_o2) / f(K[O2][CH4] + ys_o2))
            b = f(K[CH4][O2] + ys_ch4)
            term = f(f(term * K[CH4][O2]) / f(b * b))
            value = f(f(vv[O2][i] * K[O2][OM]) / f(f(a * a) + term))
            return f(value * self.dys_dy(s, i))
        if s == BB:
            ys_bb = self.ys(BB, i, y)
            a = f(K[BB][OM] + ys_bb)
            return f(f(vv[BB][i] * K[BB][OM]) / f(a * a))
        if s == CH4:
            ys_o2 = self.ys(O2, i, y)
            ys_ch4 = self.ys(CH4, i, y)
            value = f(f(vv[CH4][i] * ys_o2) / f(K[O2][CH4] + ys_o2))
            b = f(K[CH4][O2] + ys_ch4)
            value = f(f(value * K[CH4][O2]) / f(b * b))
            return f(value * self.dys_dy(s, i))
        return 0.0

    def rr(self, s: int, i: int, y: list[list[float]]) -> float:
        """Root-mediated transport."""
        return f(self.ll[s][i] * self.ya(s, i, y))

    def r_y(self, s: int, i: int) -> float:
        return f(self.ll[s][i] * self.dya_dy(s, i))

    def ss(self, s: int, i: int, y: list[list[float]]) -> float:
        """Ebullition."""
        ys = self.ys(s, i, y)
        if ys > SOLUB[s]:
            return f(f(ys - SOLUB[s]) / EBULLK)
        return 0.0

    def s_y(self, s: int, i: int, y: list[list[float]]) -> float:
        ys = self.ys(s, i, y)
        if ys > SOLUB[s]:
            return f(f(f(ys - SOLUB[s]) / EBULLK) / y[s][i])
        return 0.0

    def ds_dy(self, s: int, i: int, y: list[list[float]]) -> float:
        if self.ys(s, i, y) > SOLUB[s]:
            return f(self.dys_dy(s, i) / EBULLK)
        return 0.0

    # ----------------------------------------------------------------------------------------
    # Setup and the solution

    def setup(self, nlayrs: int) -> None:
        """Set the model up for the day (``Setup``): interpolate the layers to the 51 depths.

        Unless `literal` is set, it also prepares what the solver needs that does not change
        during the day (`_prepare`).
        """
        if self.literal:
            self._setup_literal(nlayrs)
            return
        ya0 = self.ya0
        ys0 = self.ys0
        for s in (O2, BB, CH4):
            if ya0[s] > 0.0:
                ys0[s] = f(ALPHA[s] * ya0[s])
            else:
                ys0[s] = -ya0[s]
                ya0[s] = 0.0

        z = self.z
        key = _bits(z, nlayrs)
        plan = self._plans.get(key)
        if plan is None:
            if len(self._plans) >= 64:  # The flood depth changes the depths every day.
                self._plans.clear()
            plan = self._plans[key] = _Plan(nlayrs, z)
        self.h = plan.h
        epsilon = self.epsilon
        theta = self.theta
        lamda = self.lamda
        vv = self.vv
        _interpolate(plan, nlayrs, epsilon)
        _interpolate(plan, nlayrs, theta)
        # rho is never set: its zeros interpolate to zeros, and nothing reads them.
        plan.interpolate(nlayrs, lamda, "lamda")
        # The maximum rates of methanogenesis and of aerobic respiration are the same values,
        # and that of the oxidation of methane is a constant.
        om = _bits(vv[OM], nlayrs)
        plan.interpolate(nlayrs, vv[OM], "om", om)
        if _bits(vv[O2], nlayrs) == om:
            vv[O2][1:] = vv[OM][1:]
        else:
            plan.interpolate(nlayrs, vv[O2], "o2")
        plan.interpolate(nlayrs, vv[CH4], "ch4")
        vv[BB][1:] = _ZEROS[1:]
        z[1:] = plan.grid[1:]

        r = _R
        lv = self.l
        r[0] = self.lz * theta[STEPS]
        lzt = r[0]
        dd2, dd3, dd4 = self.dd[O2], self.dd[BB], self.dd[CH4]
        ll2, ll3, ll4 = self.ll[O2], self.ll[BB], self.ll[CH4]
        dys2, dys3, dys4 = self.dys[O2], self.dys[BB], self.dys[CH4]
        dya2, dya3, dya4 = self.dya[O2], self.dya[BB], self.dya[CH4]
        da2, da3, da4 = DA[O2], DA[BB], DA[CH4]
        dw2, dw3, dw4 = DW[O2], DW[BB], DW[CH4]
        alpha = ALPHA_G
        den = [0.0] * (STEPS + 1)
        for i in range(1, STEPS + 1):
            ep = epsilon[i]
            th = theta[i]
            la = lamda[i]
            if th > 0.0:
                r[0] = lzt / th
                lv[i] = r[0]
                r[0] = 1.0 / th
                dys3[i] = r[0]
            else:
                lv[i] = 0.0
                dys3[i] = 0.0
            dya3[i] = 0.0
            # Oxygen and methane have the same solubility constant: the same derivatives.
            r[0] = alpha * th
            t = r[0]
            r[0] = ep + t
            dn = den[i] = r[0]
            r[0] = alpha / dn
            dys2[i] = dys4[i] = r[0]
            r[0] = 1.0 / dn
            dya2[i] = dya4[i] = r[0]
            r[0] = da2 * ep
            t = r[0]
            r[0] = dw2 * th
            u = r[0]
            r[0] = t + u
            dd2[i] = r[0]
            r[0] = da3 * ep
            t = r[0]
            r[0] = dw3 * th
            u = r[0]
            r[0] = t + u
            dd3[i] = r[0]
            r[0] = da4 * ep
            t = r[0]
            r[0] = dw4 * th
            u = r[0]
            r[0] = t + u
            dd4[i] = r[0]
            r[0] = da2 * la
            ll2[i] = r[0]
            r[0] = da3 * la
            ll3[i] = r[0]
            r[0] = da4 * la
            ll4[i] = r[0]
        yy = self.yy
        for s in (O2, BB, CH4):
            row = yy[s]
            if self.firsttime:
                a0 = ya0[s]
                s0 = ys0[s]
                for i in range(1, STEPS + 1):
                    r[0] = a0 * epsilon[i]
                    t = r[0]
                    r[0] = s0 * theta[i]
                    u = r[0]
                    r[0] = t + u
                    row[i] = r[0]
            self.inityy[s][1:] = row[1:]
        self.firsttime = False
        self._prepare(plan, den)

    def _setup_literal(self, nlayrs: int) -> None:
        """`setup`, literally translated."""
        self._day = None
        ya0 = self.ya0
        ys0 = self.ys0
        for s in (O2, BB, CH4):
            if ya0[s] > 0.0:
                ys0[s] = f(ALPHA[s] * ya0[s])
            else:
                ys0[s] = -ya0[s]
                ya0[s] = 0.0

        z = self.z
        h = self.h = f(f(z[nlayrs] - z[1]) / (STEPS - 1))
        _interpolate_steps(nlayrs, self.epsilon, h, z)
        _interpolate_steps(nlayrs, self.theta, h, z)
        _interpolate_steps(nlayrs, self.rho, h, z)
        _interpolate_steps(nlayrs, self.lamda, h, z)
        for s in (OM, O2, CH4):
            t = list(self.vv[s])
            _interpolate_steps(nlayrs, t, h, z)
            self.vv[s][1:] = t[1:]
        for i in range(1, STEPS + 1):
            self.vv[BB][i] = 0.0
        theta = self.theta
        epsilon = self.epsilon
        for i in range(1, STEPS + 1):
            z[i] = f(z[1] + f((i - 1) * h))
            if theta[i] > 0.0:
                self.l[i] = f(f(self.lz * theta[STEPS]) / theta[i])
            else:
                self.l[i] = 0.0
            for s in (O2, BB, CH4):
                if self.firsttime:
                    self.yy[s][i] = f(f(ya0[s] * epsilon[i]) + f(ys0[s] * theta[i]))
                self.inityy[s][i] = self.yy[s][i]
                self.dd[s][i] = f(f(DA[s] * epsilon[i]) + f(DW[s] * theta[i]))
                self.ll[s][i] = f(DA[s] * self.lamda[i])
                self.dys[s][i] = self._dys_dy(s, i)
                self.dya[s][i] = self._dya_dy(s, i)
        self.firsttime = False

    def steady_state(self, totals: bool = True) -> None:
        """Solve for the steady-state concentrations and fluxes (``SteadyState``).

        Without `totals` it leaves the fluxes of the day (``CalculateTotals``) as they were:
        nothing in the model depends on them, and a day that is solved only for the
        concentrations it leaves to the next does not need them.
        """
        day = self._day
        if self.literal or day is None or not day.ok:
            self._steady_state_literal(totals)
            return
        start = list(self.yy)
        try:
            self._steady_state_fast()
        except _NullPivotError:
            day.ok = False
            self.yy[:] = [list(row) for row in start]
            self._steady_state_literal(totals)
            return
        if totals:
            self._totals()

    def _steady_state_fast(self) -> None:
        """The concentrations of `steady_state`, with the faster solver."""
        yy = self.yy
        small = f(SMALL * STEPS)
        difference1 = _LARGE
        while True:
            old_difference = difference1
            o2, bb, ch4 = yy[O2], yy[BB], yy[CH4]
            new_o2, sum_o2, old_sum_o2 = self._pseudo_o2(o2, ch4)
            new_bb, sum_bb, old_sum_bb = self._pseudo_bb(bb)
            new_ch4, sum_ch4, old_sum_ch4 = self._pseudo_ch4(ch4, new_o2, new_bb)
            # compare (see _Change): the sums of the profiles are those that Pseudo has added.
            difference1 = _compared(
                ((new_o2, o2), (new_bb, bb), (new_ch4, ch4)),
                (
                    _change(new_o2, o2, sum_o2, old_sum_o2),
                    _change(new_bb, bb, sum_bb, old_sum_bb),
                    _change(new_ch4, ch4, sum_ch4, old_sum_ch4),
                ),
            )
            discard = difference1.at_least(old_difference)
            finished = discard or difference1.at_most(small)
            if discard:
                difference1 = old_difference
            else:
                yy[O2], yy[BB], yy[CH4] = new_o2, new_bb, new_ch4
            if finished:
                break

    def _totals(self) -> None:
        """The substrate and the fluxes of the day (the end of ``SteadyState``)."""
        self.tsubstrate = 0.0
        for i in range(1, STEPS + 1):
            self.tsubstrate = f(self.tsubstrate + f(self.vv[OM][i] * self.h))
        if self.literal or self._day is None or not self._day.ok:
            self._calculate_totals(self.oxy)
            self._calculate_totals(self.meth)
        else:
            self._calculate_totals_fast()

    def _steady_state_literal(self, totals: bool = True) -> None:
        """`steady_state`, literally translated."""
        difference1 = LARGE
        finished = False
        yy = self.yy
        # The error vector of Pseudo is a local array that DSSAT-CSM never sets to zero: it is in
        # the same place of the memory in all the calls of the day, with what the last one left
        # (seen in the Fortran, see _thomas; at the depth that matters the day starts with zero).
        dv = [0.0] * (STEPS + 1)
        while not finished:
            old_difference = difference1
            oldyy = _store(yy)
            for s in (O2, BB, CH4):
                self._pseudo(s, yy, dv)
            difference1 = _compare(yy, oldyy)
            finished = difference1 >= old_difference or difference1 <= f(SMALL * STEPS)
            if difference1 >= old_difference:
                for s in (O2, BB, CH4):
                    yy[s][:] = oldyy[s]
                difference1 = old_difference
        if totals:
            self._totals()

    def _pseudo(self, s: int, w: list[list[float]], dv: list[float]) -> None:
        """Newton-Raphson iterations for a substance (``Pseudo``), with ``dv`` as it was left."""
        error = LARGE
        finished = False
        while not finished:
            olderror = error
            oldw = list(w[s])
            self._newton_raphson(s, w, dv)
            row = w[s]
            for i in range(1, STEPS + 1):
                row[i] = f(row[i] + dv[i])
            _squash(row)
            error = _assess(oldw, row)
            if error > f(olderror / 2.0):
                for i in range(1, STEPS + 1):
                    row[i] = f(f(row[i] + oldw[i]) / 2.0)
                error = _assess(oldw, row)
            finished = error >= olderror or error <= SMALL
            if error >= olderror:
                row[:] = oldw
                error = olderror

    def _newton_raphson(self, s: int, y: list[list[float]], dv: list[float]) -> None:
        """The error vector ``dv`` of the Newton-Raphson step (``NewtonRaphson``)."""
        h = self.h
        dd = self.dd[s]
        lv = self.l
        size = STEPS + 1
        a = [0.0] * size
        b = [0.0] * size
        c = [0.0] * size
        d = [0.0] * size
        nr_b = [0.0] * size
        nr_d = [0.0] * size
        h2 = f(2.0 * h)
        h4h = f(f(4.0 * h) * h)
        dys = self.dys[s]
        # get_a
        a[1] = 0.0
        for i in range(2, STEPS):
            value = f(f(dd[i - 1] + f(4.0 * dd[i])) - dd[i + 1])
            a[i] = f(value + f(f(h2 * lv[i]) * dys[i]))
        a[STEPS] = f(8.0 * dd[STEPS])
        # get_b
        b[1] = -1.0
        for i in range(2, STEPS + 1):
            lp = lv[i + 1] if i < STEPS else lv[STEPS]
            value = f(-f(8.0 * dd[i]) - f(f(h2 * f(lp - lv[i - 1])) * dys[i]))
            rates = f(f(self.q_y(s, i, y) + self.r_y(s, i)) + self.s_y(s, i, y))
            b[i] = f(value - f(h4h * rates))
        # get_c
        c[1] = 0.0
        for i in range(2, STEPS):
            value = f(f(dd[i + 1] + f(4.0 * dd[i])) - dd[i - 1])
            c[i] = f(value - f(f(h2 * lv[i]) * dys[i]))
        c[STEPS] = 0.0
        # get_d
        d[1] = y[s][1]
        for i in range(2, STEPS + 1):
            d[i] = f(h4h * f(self.oo(s, i, y) + self.pp(s, i, y)))
        # getNR_b (its local copies of the derivatives are not used)
        nr_b[1] = -1.0
        for i in range(2, STEPS + 1):
            lp = lv[i + 1] if i < STEPS else lv[STEPS]
            value = f(-f(8.0 * dd[i]) - f(f(h2 * f(lp - lv[i - 1])) * dys[i]))
            rates = f(f(self.dq_dy(s, i, y) + self.r_y(s, i)) + self.ds_dy(s, i, y))
            nr_b[i] = f(value - f(h4h * rates))
        # getNR_d
        ys_ = y[s]
        nr_d[1] = f(f(f(b[1] * ys_[1]) + f(c[1] * ys_[2])) + d[1])
        for i in range(2, STEPS):
            value = f(f(a[i] * ys_[i - 1]) + f(b[i] * ys_[i]))
            nr_d[i] = f(f(value + f(c[i] * ys_[i + 1])) + d[i])
        nr_d[STEPS] = f(f(f(a[STEPS] * ys_[STEPS - 1]) + f(b[STEPS] * ys_[STEPS])) + d[STEPS])
        _thomas(a, nr_b, c, nr_d, dv)

    def _calculate_totals(self, sub: Totals) -> None:
        """The fluxes of a substance over the profile (``CalculateTotals``).

        The leaching is that of methane whatever the substance, as in DSSAT-CSM.
        """
        s = sub.id
        yy = self.yy
        h = self.h
        sub.leaching = f(self.l[STEPS] * self.ys(CH4, STEPS, yy))
        sub.rootfluxin = 0.0
        sub.production = 0.0
        sub.consumption = 0.0
        sub.rootfluxout = 0.0
        sub.ebullition = 0.0
        sub.storage = 0.0
        sub.storageflux = 0.0
        for i in range(1, STEPS + 1):
            sub.rootfluxin = f(sub.rootfluxin + f(self.oo(s, i, yy) * h))
            sub.production = f(sub.production + f(self.pp(s, i, yy) * h))
            sub.consumption = f(sub.consumption + f(self.qq(s, i, yy) * h))
            sub.rootfluxout = f(sub.rootfluxout + f(self.rr(s, i, yy) * h))
            sub.ebullition = f(sub.ebullition + f(self.ss(s, i, yy) * h))
            sub.storage = f(sub.storage + f(yy[s][i] * h))
            change = f(f(f(yy[s][i] - self.inityy[s][i]) * h) / f(3600.0 * 24.0))
            sub.storageflux = f(sub.storageflux + change)

    # ----------------------------------------------------------------------------------------
    # The faster solver: the operations of the literal translation, in the same order, without
    # the repetitions (see the module docstring). ``r[0] = x; y = r[0]`` is ``y = f(x)``, and an
    # addition of +0.0 to a REAL is exact, so it is not rounded.

    def _prepare(self, plan: "_Plan", den: list[float]) -> None:
        """Compute what the solver needs that does not change during the day (`_Day`).

        The coefficients of ``get_a``, ``get_c``, the part of ``get_b`` and ``getNR_b`` that
        does not depend on the concentrations, ``R_y`` and the products of ``Thomas`` that do
        not either, for each substance; and the bounds that `_o2_bounds` uses.
        """
        r = _R
        n = STEPS + 1
        day = self._day = _Day()
        day.den = den
        h2 = plan.h2
        h4h = day.h4h = plan.h4h
        lv = self.l
        dys2 = self.dys[O2]
        dys3 = self.dys[BB]
        # f(f(h2 * L(i)) * dys) and f(f(h2 * f(L(i+1) - L(i-1))) * dys), with the dys of
        # oxygen and methane (the same) and with that of the buffer
        pl24 = [0.0] * n
        pd24 = [0.0] * n
        pl3 = [0.0] * n
        pd3 = [0.0] * n
        for i in range(2, STEPS + 1):
            lp = lv[i + 1] if i < STEPS else lv[STEPS]
            r[0] = h2 * lv[i]
            hl = r[0]
            r[0] = lp - lv[i - 1]
            t = r[0]
            r[0] = h2 * t
            hd = r[0]
            r[0] = hl * dys2[i]
            pl24[i] = r[0]
            r[0] = hd * dys2[i]
            pd24[i] = r[0]
            r[0] = hl * dys3[i]
            pl3[i] = r[0]
            r[0] = hd * dys3[i]
            pd3[i] = r[0]
        checked = [dys2, dys3, self.dya[O2], lv, self.vv[OM], self.vv[O2], self.vv[CH4]]
        for s, pl, pd in ((O2, pl24, pd24), (BB, pl3, pd3), (CH4, pl24, pd24)):
            coefficients = _coefficients(self.dd[s], pl, pd, self.ll[s], self.dya[s])
            day.a[s], day.c[s], day.vb[s], day.rr[s], day.ac[s] = coefficients
            checked.extend(coefficients)
        # The faster solver relies on finite coefficients (a sum is finite only if all its
        # terms are): otherwise the day is solved with the literal translation.
        day.ok = all(isfinite(sum(values)) for values in checked)
        if not day.ok:
            return

        # Oxygen: on a day without methane production its maximum respiration rate (VV(o2))
        # is zero, and so are the terms of Q_y and dQ_dy that it multiplies.
        vv2 = self.vv[O2]
        vv4 = self.vv[CH4]
        a2 = day.a2 = [0.0] * n
        for i in range(2, STEPS + 1):
            r[0] = 2.0 * vv4[i]
            t = r[0]
            r[0] = t * dys2[i]
            a2[i] = r[0]
        day.o2zero = not any(vv2[2:])
        if day.o2zero:
            # The diagonal of getNR_b without consumption (dQ_dy is zero), its pivots, and the
            # bounds of the consumption under which get_b gives the same diagonal.
            vb = day.vb[O2]
            rr = day.rr[O2]
            ac = day.ac[O2]
            b0 = day.b0 = [0.0] * n
            mu0 = day.mu0 = [0.0] * n
            a2k = day.a2k = [0.0] * n
            g = day.g = [0.0] * n
            xmax = day.xmax = [0.0] * n
            ythr = day.ythr = [0.0] * n
            b0[1] = mu0[1] = m = -1.0
            for i in range(2, STEPS + 1):
                r[0] = h4h * (rr[i] + 0.0)
                x0 = r[0]
                r[0] = vb[i] - x0
                b = b0[i] = r[0]
                r[0] = ac[i] / m
                t = r[0]
                r[0] = b - t
                m = r[0]
                if -TINY < m < TINY:
                    m = TINY if m > 0.0 else -TINY
                mu0[i] = m
                r[0] = a2[i] / K24
                a2k[i] = r[0]
                g[i] = a2k[i] * ALPHA_G / (den[i] * K42) * (1.0 + 1.0e-6)
                # get_b gives b0 while the rounded f(h4h * rates) stays below xmax: half the
                # spacing of the REALs at b0 is at least |b0| * 2**-25.
                xmax[i] = (vb[i] - b) + abs(b) * 2.9e-8 if b < -1.0e-30 else -1.0
                # Below this concentration the soluble one is below the solubility: no
                # ebullition (S_y and dS_y are zero).
                ythr[i] = SOLUB[O2] * den[i] / ALPHA_G * (1.0 - 1.0e-6)
            day.minthr = min(ythr[2:])

        # The buffer: VV(bb) and Da(bb) are zero, so Q_y, dQ_dy and R_y are too, and getNR_b
        # takes one of two values at each depth, with ebullition or without it.
        vb = day.vb[BB]
        rr = day.rr[BB]
        theta = self.theta
        ll3 = self.ll[BB]
        qr = day.bb_qr = [0.0] * n
        bz = day.bb_bz = [0.0] * n
        nrbe = day.bb_nrbe = [0.0] * n
        d = day.bb_d = [0.0] * n
        day.bb_thpos = [th > 0.0 for th in theta]
        for i in range(2, STEPS + 1):
            q = qr[i] = 0.0 + rr[i]
            r[0] = h4h * (q + 0.0)
            t = r[0]
            r[0] = vb[i] - t
            bz[i] = r[0]
            r[0] = dys3[i] / EBULLK
            t = r[0]
            r[0] = q + t
            t = r[0]
            r[0] = h4h * t
            t = r[0]
            r[0] = vb[i] - t
            nrbe[i] = r[0]
            r[0] = ll3[i] * 0.0  # OO: the gaseous concentration of the buffer is zero
            r[0] = h4h * (r[0] + 0.0)
            d[i] = r[0]
        day.bb_s = [None] * n
        day.bb_b = [-1.0] + [-1.0] * STEPS
        day.bb_nrb = [-1.0, -1.0] + [None] * (STEPS - 1)
        day.bb_mu = [-1.0] * n

        # Methane: get_b and getNR_b depend on its concentration through K(ch4,o2) + ys only.
        day.ch4_k = [None] * n
        day.ch4_lo = [1.0] * n
        day.ch4_hi = [0.0] * n
        day.ch4_v4 = [0.0] * n
        day.ch4_vk = [0.0] * n
        day.ch4_b = [-1.0] * n
        day.ch4_nrb = [-1.0, -1.0] + [None] * (STEPS - 1)
        day.ch4_mu = [-1.0] * n
        day.ch4_d = [0.0] * n
        day.omzero = not any(self.vv[OM][2:])

    def _calculate_totals_fast(self) -> None:
        """`_calculate_totals` of oxygen and of methane, with the soluble concentrations of each
        depth computed once for both."""
        r = _R
        den = self._day.den
        h = self.h
        theta = self.theta
        lv = self.l
        o2, bb, ch4 = self.yy[O2], self.yy[BB], self.yy[CH4]
        ini2, ini4 = self.inityy[O2], self.inityy[CH4]
        vv2, vv4, vvom = self.vv[O2], self.vv[CH4], self.vv[OM]
        ll2, ll4 = self.ll[O2], self.ll[CH4]
        alpha = ALPHA_G
        so2, sc = SOLUB[O2], SOLUB[CH4]
        spd = f(3600.0 * 24.0)
        r[0] = o2[1] / den[1]
        ya2 = r[0]  # ya(o2, 1)
        r[0] = ch4[1] / den[1]
        ya4 = r[0]
        # Oxygen, then methane: RootFluxIn, Production, Consumption, RootFluxOut, Ebullition,
        # Storage and StorageFlux
        fi2 = pr2 = co2 = fo2 = eb2 = st2 = sf2 = 0.0
        fi4 = pr4 = co4 = fo4 = eb4 = st4 = sf4 = 0.0
        for i in range(1, STEPS + 1):
            dn = den[i]
            y2 = o2[i]
            y4 = ch4[i]
            r[0] = alpha * y2
            t = r[0]
            r[0] = t / dn
            yso = r[0]
            r[0] = alpha * y4
            t = r[0]
            r[0] = t / dn
            ysc = r[0]
            r[0] = K24 + yso
            k24 = r[0]
            r[0] = K42 + ysc
            k42 = r[0]
            # Oxygen
            r[0] = ll2[i] * ya2
            t = r[0]
            r[0] = t * h
            t = r[0]
            r[0] = fi2 + t
            fi2 = r[0]
            r[0] = pr2 + 0.0 * h  # PP of oxygen is zero
            pr2 = r[0]
            r[0] = vv2[i] * yso
            t = r[0]
            r[0] = K21 + yso
            u = r[0]
            r[0] = t / u
            q1 = r[0]
            r[0] = 2.0 * vv4[i]
            t = r[0]
            r[0] = t * yso
            t = r[0]
            r[0] = t / k24
            t = r[0]
            r[0] = t * ysc
            t = r[0]
            r[0] = t / k42
            t = r[0]
            r[0] = q1 + t
            t = r[0]
            r[0] = t * h
            t = r[0]
            r[0] = co2 + t
            co2 = r[0]
            r[0] = y2 / dn
            t = r[0]
            r[0] = ll2[i] * t
            t = r[0]
            r[0] = t * h
            t = r[0]
            r[0] = fo2 + t
            fo2 = r[0]
            if yso > so2:
                r[0] = yso - so2
                t = r[0]
                r[0] = t / EBULLK
                t = r[0]
            else:
                t = 0.0
            r[0] = t * h
            t = r[0]
            r[0] = eb2 + t
            eb2 = r[0]
            r[0] = y2 * h
            t = r[0]
            r[0] = st2 + t
            st2 = r[0]
            r[0] = y2 - ini2[i]
            t = r[0]
            r[0] = t * h
            t = r[0]
            r[0] = t / spd
            t = r[0]
            r[0] = sf2 + t
            sf2 = r[0]
            # Methane
            r[0] = ll4[i] * ya4
            t = r[0]
            r[0] = t * h
            t = r[0]
            r[0] = fi4 + t
            fi4 = r[0]
            ysb = 0.0
            if theta[i] > 0.0:
                r[0] = bb[i] / theta[i]
                ysb = r[0]
            r[0] = 400.0 * yso  # II: eta(o2,ch4), then eta(bb,ch4)
            t = r[0]
            r[0] = 1.0 + t
            t = r[0]
            r[0] = 1.0 / t
            factor = r[0]
            r[0] = 200.0 * ysb
            t = r[0]
            r[0] = 1.0 + t
            t = r[0]
            r[0] = factor / t
            factor = r[0]
            r[0] = factor * vvom[i]
            t = r[0]
            r[0] = t * h
            t = r[0]
            r[0] = pr4 + t
            pr4 = r[0]
            r[0] = vv4[i] * yso
            t = r[0]
            r[0] = t / k24
            t = r[0]
            r[0] = t * ysc
            t = r[0]
            r[0] = t / k42
            t = r[0]
            r[0] = t * h
            t = r[0]
            r[0] = co4 + t
            co4 = r[0]
            r[0] = y4 / dn
            t = r[0]
            r[0] = ll4[i] * t
            t = r[0]
            r[0] = t * h
            t = r[0]
            r[0] = fo4 + t
            fo4 = r[0]
            if ysc > sc:
                r[0] = ysc - sc
                t = r[0]
                r[0] = t / EBULLK
                t = r[0]
            else:
                t = 0.0
            r[0] = t * h
            t = r[0]
            r[0] = eb4 + t
            eb4 = r[0]
            r[0] = y4 * h
            t = r[0]
            r[0] = st4 + t
            st4 = r[0]
            r[0] = y4 - ini4[i]
            t = r[0]
            r[0] = t * h
            t = r[0]
            r[0] = t / spd
            t = r[0]
            r[0] = sf4 + t
            sf4 = r[0]
        # Leaching: that of methane, for both (see _calculate_totals)
        r[0] = alpha * ch4[STEPS]
        t = r[0]
        r[0] = t / den[STEPS]
        t = r[0]
        r[0] = lv[STEPS] * t
        leaching = r[0]
        for sub, values in (
            (self.oxy, (fi2, pr2, co2, fo2, eb2, st2, sf2)),
            (self.meth, (fi4, pr4, co4, fo4, eb4, st4, sf4)),
        ):
            sub.leaching = leaching
            (
                sub.rootfluxin,
                sub.production,
                sub.consumption,
                sub.rootfluxout,
                sub.ebullition,
                sub.storage,
                sub.storageflux,
            ) = values

    def _o2_general(self) -> "_Day":
        """The coefficients of Q_y and dQ_dy of oxygen that a day with respiration needs."""
        day = self._day
        if day.a1 is None:
            r = _R
            n = STEPS + 1
            vv2 = self.vv[O2]
            vv4 = self.vv[CH4]
            dys = self.dys[O2]
            a1 = day.a1 = [0.0] * n
            a3 = day.a3 = [0.0] * n
            b1 = day.b1 = [0.0] * n
            ds = day.ds = [0.0] * n
            for i in range(2, STEPS + 1):
                r[0] = vv2[i] * dys[i]
                a1[i] = r[0]
                r[0] = 2.0 * vv4[i]
                a3[i] = r[0]
                r[0] = vv2[i] * K21
                b1[i] = r[0]
                r[0] = dys[i] / EBULLK
                ds[i] = r[0]
        return day

    def _o2_d(self, y1: float) -> list[float]:
        """get_d of oxygen, which depends on the concentration at the top only."""
        day = self._day
        if day.o2_d is None or day.o2_y1 != y1:
            r = _R
            h4h = day.h4h
            ll = self.ll[O2]
            d = day.o2_d = [0.0] * (STEPS + 1)
            day.o2_y1 = y1
            day.o2_dv += 1
            r[0] = y1 / day.den[1]
            ya1 = r[0]
            for i in range(2, STEPS + 1):
                r[0] = ll[i] * ya1
                r[0] = h4h * (r[0] + 0.0)  # PP of oxygen is zero
                d[i] = r[0]
        d = day.o2_d
        d[1] = y1
        return d

    def _o2_bounds(self, ch4: list[float]) -> list[int]:
        """The depths at which get_b of oxygen may differ from its value without consumption.

        On a day without respiration, the consumption of oxygen (Q_y) is the oxidation of
        methane alone: it decreases with the concentration of oxygen, so it is at most its
        value with no oxygen, which this bounds from above in double precision (each rounding
        adds at most 2**-24 of the value). Every rounded operation of get_b is monotonic, so
        where the bound keeps f(h4h * rates) below `_Day.xmax`, get_b gives the value without
        consumption, `_Day.b0`, whatever the concentration of the iteration (as long as it
        stays below the solubility, which the solver checks). Elsewhere get_b is computed.
        """
        day = self._day
        g = day.g
        rr = day.rr[O2]
        xmax = day.xmax
        h4h = day.h4h * (1.0 + 1.0e-6)
        return [
            i for i in range(2, STEPS + 1) if h4h * (g[i] * ch4[i] + 1.0e-30 + rr[i]) >= xmax[i]
        ]

    def _pseudo_o2(self, row: list[float], ch4: list[float]) -> tuple[list[float], float, float]:
        """Pseudo of oxygen; returns the new profile, its sum and that of the old one."""
        day = self._day
        r = _R
        a = day.a[O2]
        c = day.c[O2]
        vb = day.vb[O2]
        rr = day.rr[O2]
        h4h = day.h4h
        den = day.den
        alpha = ALPHA_G
        d = self._o2_d(row[1])
        # The soluble methane, and f(K(ch4,o2) + ys) and its square, at each depth
        consts: list[list[float]] = []

        def methane_terms() -> list[list[float]]:
            if not consts:
                ysc = [0.0] * (STEPS + 1)
                c3 = [0.0] * (STEPS + 1)
                c3sq = [0.0] * (STEPS + 1)
                for i in range(2, STEPS + 1):
                    r[0] = alpha * ch4[i]
                    t = r[0]
                    r[0] = t / den[i]
                    y = ysc[i] = r[0]
                    r[0] = K42 + y
                    k = c3[i] = r[0]
                    r[0] = k * k
                    c3sq[i] = r[0]
                consts.extend((ysc, c3, c3sq))
            return consts

        def general(row: list[float]) -> tuple[list[float], list[float]]:
            """get_b and the pivots of getNR_b, with every term."""
            ysc, c3, c3sq = methane_terms()
            gen = self._o2_general()
            a1, a2, a3, b1, ds, dys = gen.a1, gen.a2, gen.a3, gen.b1, gen.ds, self.dys[O2]
            ac = day.ac[O2]
            n = STEPS + 1
            b = [-1.0] * n
            mu = [-1.0] * n
            m = -1.0
            so = SOLUB[O2]
            for i in range(2, STEPS + 1):
                y = row[i]
                r[0] = alpha * y
                t = r[0]
                r[0] = t / den[i]
                ys = r[0]
                r[0] = K21 + ys
                k1 = r[0]
                r[0] = K24 + ys
                k2 = r[0]
                r[0] = a1[i] / k1
                t1_ = r[0]
                r[0] = a2[i] / k2
                t = r[0]
                r[0] = t * ysc[i]
                t = r[0]
                r[0] = t / c3[i]
                t = r[0]
                r[0] = t1_ + t
                q = r[0]
                if ys > so:
                    r[0] = ys - so
                    t = r[0]
                    r[0] = t / EBULLK
                    t = r[0]
                    r[0] = t / y
                    s = r[0]
                    dss = ds[i]
                else:
                    s = dss = 0.0
                r[0] = q + rr[i]
                t = r[0]
                r[0] = t + s
                t = r[0]
                r[0] = h4h * t
                t = r[0]
                r[0] = vb[i] - t
                b[i] = r[0]
                r[0] = a3[i] * ys
                t = r[0]
                r[0] = t / k2
                t = r[0]
                r[0] = t * K42
                t = r[0]
                r[0] = t / c3sq[i]
                t = r[0]
                r[0] = k1 * k1
                u = r[0]
                r[0] = u + t
                u = r[0]
                r[0] = b1[i] / u
                t = r[0]
                r[0] = t * dys[i]
                t = r[0]
                r[0] = t + rr[i]
                t = r[0]
                r[0] = t + dss
                t = r[0]
                r[0] = h4h * t
                t = r[0]
                r[0] = vb[i] - t
                nrb = r[0]
                r[0] = ac[i] / m
                t = r[0]
                r[0] = nrb - t
                m = r[0]
                if -TINY < m < TINY:
                    m = TINY if m > 0.0 else -TINY
                mu[i] = m
            return b, mu

        if not day.o2zero:
            return _pseudo_fast(day, O2, row, general, a, c, d, day.o2_dv)

        # A day without respiration: getNR_b is b0 and get_b too, but at the depths that
        # _o2_bounds cannot clear, where only get_b is computed, and where the concentration
        # may be above the solubility, where everything is.
        b0 = day.b0
        mu0 = day.mu0
        ythr = day.ythr
        minthr = day.minthr
        variable = self._o2_bounds(ch4)
        if variable:
            ysc, c3, _ = methane_terms()
            a1 = self._o2_general().a1
            a2 = day.a2

        def matrix(row: list[float]) -> tuple[list[float], list[float]]:
            if _above(row, minthr, ythr):
                return general(row)
            b = b0
            if variable:
                b = list(b0)
                for i in variable:
                    y = row[i]
                    r[0] = alpha * y
                    t = r[0]
                    r[0] = t / den[i]
                    ys = r[0]
                    r[0] = K21 + ys
                    k1 = r[0]
                    r[0] = K24 + ys
                    k2 = r[0]
                    r[0] = a1[i] / k1
                    t1_ = r[0]
                    r[0] = a2[i] / k2
                    t = r[0]
                    r[0] = t * ysc[i]
                    t = r[0]
                    r[0] = t / c3[i]
                    t = r[0]
                    r[0] = t1_ + t
                    t = r[0]
                    r[0] = t + rr[i]
                    t = r[0] + 0.0  # S_y is zero below the solubility
                    r[0] = h4h * t
                    t = r[0]
                    r[0] = vb[i] - t
                    b[i] = r[0]
            return b, mu0

        return _pseudo_fast(day, O2, row, matrix, a, c, d, day.o2_dv)

    def _pseudo_bb(self, row: list[float]) -> tuple[list[float], float, float]:
        """Pseudo of the buffer; returns the new profile, its sum and that of the old one.

        get_b depends on the concentration through the ebullition (S_y) only: it is computed
        again where S_y changes. getNR_b is one of two values, and the pivots of Thomas are
        computed again from the first depth where it changes.
        """
        day = self._day
        r = _R
        a = day.a[BB]
        c = day.c[BB]
        vb = day.vb[BB]
        ac = day.ac[BB]
        h4h = day.h4h
        theta = self.theta
        thpos = day.bb_thpos
        qr = day.bb_qr
        bz = day.bb_bz
        nrbe = day.bb_nrbe
        cache = day.bb_s
        b = day.bb_b
        nrb = day.bb_nrb
        mu = day.bb_mu
        d = day.bb_d
        d[1] = row[1]

        def matrix(row: list[float]) -> tuple[list[float], list[float]]:
            first = STEPS + 1
            for i in range(2, STEPS + 1):
                y = row[i]
                if thpos[i]:
                    r[0] = y / theta[i]
                    ys = r[0]
                else:
                    ys = 0.0
                if ys > 0.0:  # SOLUB of the buffer is zero
                    r[0] = ys / EBULLK
                    t = r[0]
                    r[0] = t / y
                    s = r[0]
                    if s != cache[i]:
                        cache[i] = s
                        r[0] = qr[i] + s
                        t = r[0]
                        r[0] = h4h * t
                        t = r[0]
                        r[0] = vb[i] - t
                        b[i] = r[0]
                    nb = nrbe[i]
                else:
                    cache[i] = None
                    b[i] = nb = bz[i]
                if nb is not nrb[i]:
                    nrb[i] = nb
                    first = min(first, i)
            if first <= STEPS:
                _pivots(nrb, ac, mu, first)
            return b, mu

        return _pseudo_fast(day, BB, row, matrix, a, c, d, 0)

    def _pseudo_ch4(
        self, row: list[float], o2: list[float], bb: list[float]
    ) -> tuple[list[float], float, float]:
        """Pseudo of methane; returns the new profile, its sum and that of the old one.

        get_b and getNR_b depend on the concentration through f(K(ch4,o2) + ys) and the
        ebullition only: below the solubility they are computed again where that sum changes.
        The pivots of Thomas are computed again from the first depth where getNR_b changes.
        """
        day = self._day
        r = _R
        a = day.a[CH4]
        c = day.c[CH4]
        vb = day.vb[CH4]
        rr = day.rr[CH4]
        ac = day.ac[CH4]
        h4h = day.h4h
        den = day.den
        dys = self.dys[CH4]
        theta = self.theta
        vv4 = self.vv[CH4]
        vvom = self.vv[OM]
        ll = self.ll[CH4]
        alpha = ALPHA_G
        kc = day.ch4_k
        lo = day.ch4_lo
        hi = day.ch4_hi
        v4 = day.ch4_v4
        vk = day.ch4_vk
        b = day.ch4_b
        nrb = day.ch4_nrb
        mu = day.ch4_mu
        d = day.ch4_d
        omzero = day.omzero
        y1 = row[1]
        r[0] = y1 / den[1]
        ya1 = r[0]
        d[1] = y1
        for i in range(2, STEPS + 1):
            # f(vv(ch4) ys(o2) / f(K(o2,ch4) + ys(o2))), of Q_y and dQ_dy
            r[0] = alpha * o2[i]
            t = r[0]
            r[0] = t / den[i]
            yso = r[0]
            r[0] = K24 + yso
            k = r[0]
            r[0] = vv4[i] * yso
            t = r[0]
            r[0] = t / k
            value = r[0]
            r[0] = value * dys[i]
            x = r[0]
            r[0] = value * K42
            xk = r[0]
            if x != v4[i] or xk != vk[i]:
                v4[i] = x
                vk[i] = xk
                kc[i] = None
                lo[i] = 1.0
                hi[i] = 0.0
            # get_d: OO + PP
            vo = vvom[i]
            if omzero or vo == 0.0:
                pp = vo  # f(II * 0.0), with II finite and positive
            else:
                ysb = 0.0
                if theta[i] > 0.0:
                    r[0] = bb[i] / theta[i]
                    ysb = r[0]
                r[0] = 400.0 * yso  # eta(o2,ch4)
                t = r[0]
                r[0] = 1.0 + t
                t = r[0]
                r[0] = 1.0 / t
                factor = r[0]
                r[0] = 200.0 * ysb  # eta(bb,ch4)
                t = r[0]
                r[0] = 1.0 + t
                t = r[0]
                r[0] = factor / t
                factor = r[0]
                r[0] = factor * vo
                pp = r[0]
            r[0] = ll[i] * ya1
            t = r[0]
            r[0] = t + pp
            t = r[0]
            r[0] = h4h * t
            d[i] = r[0]
        sc = SOLUB[CH4]

        def matrix(row: list[float]) -> tuple[list[float], list[float]]:
            first = STEPS + 1
            for i in range(2, STEPS + 1):
                y = row[i]
                if lo[i] < y < hi[i]:
                    continue  # The same f(K(ch4,o2) + ys) as kc[i], below the solubility
                r[0] = alpha * y
                t = r[0]
                r[0] = t / den[i]
                ys = r[0]
                r[0] = K42 + ys
                k = r[0]
                if ys > sc:
                    kc[i] = None
                    lo[i] = 1.0
                    hi[i] = 0.0
                    r[0] = ys - sc
                    t = r[0]
                    r[0] = t / EBULLK
                    t = r[0]
                    r[0] = t / y
                    s = r[0]
                    r[0] = dys[i] / EBULLK
                    dss = r[0]
                elif k == kc[i]:
                    continue
                else:
                    kc[i] = k
                    s = dss = 0.0
                    # The concentrations for which f(K(ch4,o2) + ys) is k and ys is below the
                    # solubility: the sums within 2.9E-8 k of k round to k (half the spacing of
                    # the REALs at k is at least 2**-25 k), and ys is within 2.1 2**-24 of
                    # alpha y / den (two roundings).
                    scale = den[i] / alpha
                    dk = k * 2.9e-8
                    top = (k - K42) + dk
                    bottom = (k - K42) - dk
                    hi[i] = min(top, sc) * scale * (1.0 - 3.0e-7)
                    lo[i] = bottom * scale * (1.0 + 3.0e-7) if bottom > 0.0 else -1.0
                r[0] = v4[i] / k
                t = r[0]
                r[0] = t + rr[i]
                t = r[0]
                r[0] = t + s
                t = r[0]
                r[0] = h4h * t
                t = r[0]
                r[0] = vb[i] - t
                b[i] = r[0]
                r[0] = k * k
                t = r[0]
                r[0] = vk[i] / t
                t = r[0]
                r[0] = t * dys[i]
                t = r[0]
                r[0] = t + rr[i]
                t = r[0]
                r[0] = t + dss
                t = r[0]
                r[0] = h4h * t
                t = r[0]
                r[0] = vb[i] - t
                nb = r[0]
                if nb != nrb[i] or nb == 0.0:
                    nrb[i] = nb
                    first = min(first, i)
            if first <= STEPS:
                _pivots(nrb, ac, mu, first)
            return b, mu

        return _pseudo_fast(day, CH4, row, matrix, a, c, d, _bits(d, STEPS))


def _pseudo_fast(day: "_Day", s: int, row: list[float], matrix, a, c, d, dkey) -> tuple:
    """Pseudo of substance ``s`` from ``row``; returns the new profile, its sum and the old one's.

    ``matrix(row)`` gives get_b and the pivots of Thomas for getNR_b at a profile; ``a``,
    ``c`` and ``d`` are get_a, get_c and get_d, and ``dkey`` identifies get_d.

    A Pseudo often ends with a step that it rejects, keeping the profile the step started
    from; the next Pseudo of that substance (in the next iteration of SteadyState) starts from
    that profile. If its equations at that profile are the same (the same get_b, pivots and
    get_d), its first step is the rejected one, whose result is kept (`_Day.reuse`).
    """
    last = day.reuse[s]
    first = pending = None
    if last is not None and last[0] is row and last[1] == dkey:
        b, mu = matrix(row)
        if _bits(b, STEPS) == last[2] and _bits(mu, STEPS) == last[3]:
            first = last[4]
        else:
            pending = (row, b, mu)
    used: list = [None, None]

    def step(row: list[float]) -> tuple[list[float], float, float]:
        nonlocal pending
        if pending is not None and pending[0] is row:
            _, b, mu = pending
        else:
            b, mu = matrix(row)
        pending = None
        used[0] = b
        used[1] = mu
        return _core(row, a, b, c, d, mu)

    new, total, old_total, rejected = _iterate(row, step, first)
    if rejected is None:
        day.reuse[s] = None
    elif rejected is first:
        day.reuse[s] = (new, dkey, last[2], last[3], rejected)
    else:
        day.reuse[s] = (new, dkey, _bits(used[0], STEPS), _bits(used[1], STEPS), rejected)
    return new, total, old_total


def _above(row: list[float], minthr: float, ythr: list[float]) -> bool:
    """Whether a profile of oxygen may be above the solubility somewhere (see `_Day.ythr`)."""
    if max(row) <= minthr:
        return False
    for i in range(2, STEPS + 1):
        if row[i] > ythr[i]:
            return True
    return False


class _Day:
    """What the faster solver of `ArahModel` keeps during a day (see `ArahModel._prepare`)."""

    def __init__(self) -> None:
        self.ok = False  # The coefficients are finite: the faster solver may be used
        self.den: list[float] = []  # epsilon + alpha theta, of oxygen and methane
        self.h4h = 0.0
        # get_a, get_c, the part of get_b without the rates, R_y and f(a(i) c(i-1)), by
        # substance
        self.a: list[list[float]] = [[], [], [], [], []]
        self.c: list[list[float]] = [[], [], [], [], []]
        self.vb: list[list[float]] = [[], [], [], [], []]
        self.rr: list[list[float]] = [[], [], [], [], []]
        self.ac: list[list[float]] = [[], [], [], [], []]
        # Oxygen: f(f(2 vv(ch4)) dys); without respiration, getNR_b (b0), its pivots, the
        # bounds of _o2_bounds and the concentrations below the solubility
        self.a2: list[float] = []
        self.o2zero = False
        self.b0: list[float] = []
        self.mu0: list[float] = []
        self.a2k: list[float] = []
        self.g: list[float] = []
        self.xmax: list[float] = []
        self.ythr: list[float] = []
        self.minthr = 0.0
        self.a1: list[float] | None = None  # The terms with respiration (_o2_general)
        self.a3: list[float] = []
        self.b1: list[float] = []
        self.ds: list[float] = []
        self.o2_d: list[float] | None = None  # get_d of oxygen, for o2_y1 at the top
        self.o2_y1 = 0.0
        self.o2_dv = 0  # The version of o2_d
        # By substance, the step that ended the last Pseudo of the day, rejected, and what it
        # was computed from (see _pseudo_o2)
        self.reuse: list[tuple | None] = [None] * 5
        # The buffer: f(Q_y + R_y), get_b without ebullition, getNR_b with it, get_d; and the
        # state of the iterations: S_y, get_b, getNR_b and the pivots of the last one
        self.bb_qr: list[float] = []
        self.bb_bz: list[float] = []
        self.bb_nrbe: list[float] = []
        self.bb_d: list[float] = []
        self.bb_thpos: list[bool] = []
        self.bb_s: list[float | None] = []
        self.bb_b: list[float] = []
        self.bb_nrb: list[float | None] = []
        self.bb_mu: list[float] = []
        # Methane: f(K(ch4,o2) + ys) of the last iteration, the coefficients of Q_y and dQ_dy
        # (from the oxygen), get_b, getNR_b, its pivots and get_d
        self.ch4_k: list[float | None] = []
        self.ch4_lo: list[float] = []  # The concentrations between which ch4_k holds
        self.ch4_hi: list[float] = []
        self.ch4_v4: list[float] = []
        self.ch4_vk: list[float] = []
        self.ch4_b: list[float] = []
        self.ch4_nrb: list[float | None] = []
        self.ch4_mu: list[float] = []
        self.ch4_d: list[float] = []
        self.omzero = False  # No methanogenesis anywhere (VV(om) is zero): PP is zero


class _Plan:
    """The interpolation of a profile of layers to the 51 depths (``interpolate_steps``).

    For each depth from 2 to 50, the layers above and below it and the weights of the
    interpolation depend only on the depths of the layers, which change only with the flood.
    """

    def __init__(self, j: int, z: Sequence[float]) -> None:
        h = f(f(z[j] - z[1]) / (STEPS - 1))
        steps = []
        upper = lower = 1
        for i in range(2, STEPS):
            target = f(z[1] + f((i - 1) * h))
            for a in range(j, 0, -1):
                if z[a] >= target:
                    upper = a
            for a in range(1, j + 1):
                if z[a] <= target:
                    lower = a
            if upper == lower:
                steps.append((i, lower, upper, 0.0, 0.0, 0.0))
            else:
                zu = f(z[upper] - target)
                zl = f(target - z[lower])
                steps.append((i, lower, upper, zu, zl, f(z[upper] - z[lower])))
        self.h = h
        self.h2 = f(2.0 * h)
        self.h4h = f(f(4.0 * h) * h)
        self.grid = [0.0] + [f(z[1] + f((i - 1) * h)) for i in range(1, STEPS + 1)]
        self.steps = steps
        self.memo: dict[str, tuple[bytes, list[float]]] = {}

    def interpolate(self, j: int, v: list[float], name: str, key: bytes | None = None) -> None:
        """Interpolate ``v`` in place, or copy the result of the last values of ``name`` if
        they were the same (``key``: their bits)."""
        if key is None:
            key = _bits(v, j)
        last = self.memo.get(name)
        if last is not None and last[0] == key:
            v[1:] = last[1]
            return
        _interpolate(self, j, v)
        self.memo[name] = (key, v[1:])


def _bits(v: Sequence[float], j: int) -> bytes:
    """The bits of v(1..j): equal bits, equal results (``==`` takes -0.0 for 0.0)."""
    return array("d", v[1 : j + 1]).tobytes()


def _interpolate(plan: _Plan, j: int, v: list[float]) -> None:
    """`_interpolate_steps` with the depths of ``plan``."""
    r = _R
    oldv = v[: j + 1]
    for i, lower, upper, zu, zl, span in plan.steps:
        if lower == upper:
            v[i] = oldv[upper]
        else:
            r[0] = oldv[lower] * zu
            t = r[0]
            r[0] = t / span
            t = r[0]
            r[0] = oldv[upper] * zl
            u = r[0]
            r[0] = u / span
            u = r[0]
            r[0] = t + u
            v[i] = r[0]
    v[STEPS] = oldv[j]


def _coefficients(
    dd: list[float], pl: list[float], pd: list[float], ll: list[float], dya: list[float]
) -> tuple[list[float], list[float], list[float], list[float], list[float]]:
    """get_a, get_c, the part of get_b without the rates, R_y and f(a(i) c(i-1)) of Thomas.

    ``pl`` and ``pd`` are f(f(h2 L(i)) dys) and f(f(h2 f(L(i+1) - L(i-1))) dys).
    """
    r = _R
    n = STEPS + 1
    a = [0.0] * n
    c = [0.0] * n
    vb = [0.0] * n
    rr = [0.0] * n
    ac = [0.0] * n
    for i in range(2, STEPS):
        r[0] = 4.0 * dd[i]
        d4 = r[0]
        r[0] = dd[i - 1] + d4
        t = r[0]
        r[0] = t - dd[i + 1]
        t = r[0]
        r[0] = t + pl[i]
        a[i] = r[0]
        r[0] = dd[i + 1] + d4
        t = r[0]
        r[0] = t - dd[i - 1]
        t = r[0]
        r[0] = t - pl[i]
        c[i] = r[0]
    r[0] = 8.0 * dd[STEPS]
    a[STEPS] = r[0]
    for i in range(2, STEPS + 1):
        r[0] = 8.0 * dd[i]
        t = r[0]
        r[0] = -t - pd[i]
        vb[i] = r[0]
        r[0] = ll[i] * dya[i]
        rr[i] = r[0]
        r[0] = a[i] * c[i - 1]
        ac[i] = r[0]
    return a, c, vb, rr, ac


def _pivots(nrb: list, ac: list[float], mu: list[float], first: int) -> None:
    """The pivots ``mu`` of Thomas for the diagonal ``nrb``, again from depth ``first``."""
    r = _R
    m = mu[first - 1]
    for i in range(first, STEPS + 1):
        r[0] = ac[i] / m
        t = r[0]
        r[0] = nrb[i] - t
        m = r[0]
        if -TINY < m < TINY:
            m = TINY if m > 0.0 else -TINY
        mu[i] = m


class _Change:
    """The change between profiles that assess (Pseudo) or compare (SteadyState) gives.

    These values only decide when the iterations stop; nothing keeps them. They are computed
    in double precision, and in single precision, as assess and compare compute them, only when
    a comparison is too close to tell. In single precision assess adds 51 non-negative values,
    each with a relative error of at most 2**-24, and so do its sums of the profiles: its
    result is within 105 2**-24 (6.3E-6) of the double-precision one, and compare adds 5
    2**-24 to that; where a value is below 2**-126 (no profile adds to less than 1E-30 here)
    the error is absolute and below 1E-12 of the result. The bounds here are twice as wide.
    """

    __slots__ = ("exact", "hi", "lo", "pairs")
    REL = 2.0e-5
    ABS = 2.0e-12

    def __init__(self, pairs: tuple, value: float | None) -> None:
        # pairs: one (new, old) pair of profiles for assess, three for compare
        self.pairs = pairs
        if value is None:
            self.exact = self.lo = self.hi = self._exact()
        else:
            self.exact = None
            slack = value * self.REL + self.ABS
            self.lo = value - slack
            self.hi = value + slack

    def _exact(self) -> float:
        if len(self.pairs) == 1:
            return _assess(*self.pairs[0])
        e = 0.0
        for new, old in self.pairs:
            e = f(e + _assess(new, old))
        return f(e / len(self.pairs))

    def value(self) -> float:
        """The value of assess or compare, in single precision."""
        if self.exact is None:
            self.exact = self._exact()
        return self.exact

    def at_least(self, other: "_Change") -> bool:
        """``self >= other``."""
        if self.lo > other.hi:
            return True
        if self.hi < other.lo:
            return False
        return self.value() >= other.value()

    def at_most(self, x: float) -> bool:
        """``self <= x``."""
        if self.hi < x:
            return True
        if self.lo > x:
            return False
        return self.value() <= x

    def above_half(self, other: "_Change") -> bool:
        """``self > f(other / 2.0)``: f(other / 2) is within 2**-150 of other / 2."""
        if self.lo > other.hi * 0.5 + 1.0e-44:
            return True
        if self.hi < other.lo * 0.5 - 1.0e-44:
            return False
        return self.value() > f(other.value() / 2.0)


_LARGE = _Change((), LARGE)
_LARGE.lo = _LARGE.hi = _LARGE.exact = LARGE


def _approx(e: float, t1: float, t2: float) -> float | None:
    """assess in double precision, from the sum of the changes ``e`` and those of the profiles;
    None where the profiles add to less than 1E-30."""
    tt = t1 + t2
    if tt >= 1.0e-30:
        return 2.0 * e / tt
    if tt == 0.0:
        return e
    return None


def _iterate(row: list[float], step, first: tuple | None = None) -> tuple:
    """Pseudo: Newton-Raphson steps (``step``) until the change stops decreasing.

    ``first``, if given, is the result of the first step, already known. Returns the new
    profile, its sum, the sum of the old one (in double precision, see `_Change`) and, if the
    last step was rejected, its result: the new profile is then the one it started from.
    """
    t1 = t0 = fsum(row)
    olderror = _LARGE
    while True:
        if first is None:
            result = step(row)
        else:
            result = first
            first = None
        w, e, t2 = result
        error = _Change(((row, w),), _approx(e, t1, t2))
        if error.above_half(olderror):
            w, e, t2 = _average(row, w)
            error = _Change(((row, w),), _approx(e, t1, t2))
        if error.at_least(olderror):
            return row, t1, t0, result
        if error.at_most(SMALL):
            return w, t2, t0, None
        row = w
        t1 = t2
        olderror = error


def _core(
    row: list[float],
    a: list[float],
    b: list[float],
    c: list[float],
    d: list[float],
    mu: list[float],
) -> tuple[list[float], float, float]:
    """One step of Pseudo from ``row``: NewtonRaphson, add and squash.

    ``a``, ``b``, ``c`` and ``d`` are get_a, get_b, get_c and get_d at ``row``, and ``mu`` the
    pivots of Thomas for getNR_b; getNR_d and the rest of Thomas are computed here. Returns the
    new profile, and the sum of its changes and its sum, which assess needs (see `_Change`).
    """
    r = _R
    nu = [0.0] * (STEPS + 1)
    # getNR_d and the forward sweep of Thomas
    y0 = row[1]
    y1 = row[2]
    r[0] = b[1] * y0
    p = r[0]
    r[0] = c[1] * y1
    q = r[0]
    r[0] = p + q
    p = r[0]
    r[0] = p + d[1]
    n = nu[1] = -r[0]
    for i in range(2, STEPS):
        y2 = row[i + 1]
        ai = a[i]
        r[0] = ai * y0
        p = r[0]
        r[0] = b[i] * y1
        q = r[0]
        r[0] = p + q
        p = r[0]
        r[0] = c[i] * y2
        q = r[0]
        r[0] = p + q
        p = r[0]
        r[0] = p + d[i]
        p = r[0]
        r[0] = ai * n
        q = r[0]
        r[0] = q / mu[i - 1]
        q = r[0]
        r[0] = -p - q
        n = nu[i] = r[0]
        y0 = y1
        y1 = y2
    ai = a[STEPS]
    r[0] = ai * y0
    p = r[0]
    r[0] = b[STEPS] * y1
    q = r[0]
    r[0] = p + q
    p = r[0]
    r[0] = p + d[STEPS]
    p = r[0]
    r[0] = ai * n
    q = r[0]
    r[0] = q / mu[STEPS - 1]
    q = r[0]
    r[0] = -p - q
    n = r[0]
    # The backward sweep, add and the first part of squash
    m = mu[STEPS]
    if abs(n) < TINY:
        e = 0.0
    elif abs(m) > TINY:
        r[0] = n / m
        e = r[0]
    else:
        raise _NullPivotError
    # ``0.0 if v < 0.0 else v`` is max(v, 0.0) of squash (even for -0.0 and NaN) without the
    # cost of a call, in the loop that runs most.
    w = [0.0] * (STEPS + 1)
    r[0] = row[STEPS] + e
    v = r[0]
    w[STEPS] = 0.0 if v < 0.0 else v  # noqa: FURB136
    for i in range(STEPS - 1, 0, -1):
        r[0] = c[i] * e
        q = r[0]
        r[0] = nu[i] - q
        q = r[0]
        r[0] = q / mu[i]
        e = r[0]
        r[0] = row[i] + e
        v = r[0]
        w[i] = 0.0 if v < 0.0 else v  # noqa: FURB136
    # The rest of squash, and the sums of assess (in double precision, see _Change)
    x = w[1]
    e = row[1] - x
    if e < 0.0:
        e = -e
    t2 = x
    prev = x
    x = w[2]
    for i in range(2, STEPS):
        nxt = w[i + 1]
        if prev > x and nxt > x:
            r[0] = 2.0 * x
            q = r[0]
            r[0] = prev + q
            q = r[0]
            r[0] = q + nxt
            q = r[0]
            r[0] = q / 4.0
            x = w[i] = r[0]
        q = row[i] - x
        if q < 0.0:
            q = -q
        e += q
        t2 += x
        prev = x
        x = nxt
    q = row[STEPS] - x
    if q < 0.0:
        q = -q
    return w, e + q, t2 + x


def _average(row: list[float], w: list[float]) -> tuple[list[float], float, float]:
    """average of Pseudo (the new profile and the old one), and the sums of assess."""
    r = _R
    x = [0.0] * (STEPS + 1)
    e = 0.0
    t2 = 0.0
    for i in range(1, STEPS + 1):
        old = row[i]
        r[0] = w[i] + old
        t = r[0]
        r[0] = t / 2.0
        v = x[i] = r[0]
        q = old - v
        if q < 0.0:
            q = -q
        e += q
        t2 += v
    return x, e, t2


def _change(v: list[float], w: list[float], t1: float, t2: float) -> float | None:
    """assess of compare in double precision (see `_Change`), with the sums of the two
    profiles (``t1``, ``t2``) already added."""
    if v is w:
        return 0.0
    e = 0.0
    for i in range(1, STEPS + 1):
        q = v[i] - w[i]
        if q < 0.0:
            q = -q
        e += q
    return _approx(e, t1, t2)


def _compared(pairs: tuple, values: tuple) -> _Change:
    """compare of the three substances, from their assess in double precision."""
    if None in values:
        return _Change(pairs, None)
    total = 0.0
    for value in values:
        total += value
    return _Change(pairs, total / len(values))


def _interpolate_steps(j: int, v: list[float], h: float, z: Sequence[float]) -> None:
    """Interpolate the values of ``j`` depths to the 51 depths of the model, in place."""
    oldv = list(v)
    upper = lower = 1
    for i in range(2, STEPS):
        target = f(z[1] + f((i - 1) * h))
        for a in range(j, 0, -1):
            if z[a] >= target:
                upper = a
        for a in range(1, j + 1):
            if z[a] <= target:
                lower = a
        if upper == lower:
            v[i] = oldv[upper]
        else:
            span = f(z[upper] - z[lower])
            term1 = f(f(oldv[lower] * f(z[upper] - target)) / span)
            term2 = f(f(oldv[upper] * f(target - z[lower])) / span)
            v[i] = f(term1 + term2)
    v[STEPS] = oldv[j]


def _store(yy: list[list[float]]) -> list[list[float]]:
    return [list(row) for row in yy]


def _assess(v: Sequence[float], w: Sequence[float]) -> float:
    """The relative change between two profiles of a substance (``assess``)."""
    e = 0.0
    t1 = 0.0
    t2 = 0.0
    for i in range(1, STEPS + 1):
        e = f(e + abs(f(v[i] - w[i])))
        t1 = f(t1 + v[i])
        t2 = f(t2 + w[i])
    if f(t1 + t2) > 0.0:
        e = f(f(e * 2.0) / f(t1 + t2))
    return e


def _compare(x: list[list[float]], y: list[list[float]]) -> float:
    """The mean relative change of the three substances (``compare``)."""
    e = 0.0
    c = 0
    for s in (O2, BB, CH4):
        e = f(e + _assess(x[s], y[s]))
        c = c + 1
    return f(e / c)


def _squash(w: list[float]) -> None:
    """Set negative concentrations to zero and smooth single minima (``squash``)."""
    for i in range(1, STEPS + 1):
        w[i] = max(w[i], 0.0)
    for i in range(2, STEPS):
        if w[i - 1] > w[i] and w[i + 1] > w[i]:
            w[i] = f(f(f(w[i - 1] + f(2.0 * w[i])) + w[i + 1]) / 4.0)


def _thomas(a: list[float], b: list[float], c: list[float], d: list[float], e: list[float]) -> None:
    """Solve a tridiagonal system (the Thomas algorithm), with DSSAT-CSM's zero-divide checks.

    The solution is left in ``e``. With a null pivot at the last depth DSSAT-CSM gives it the
    value of the depth above before computing that one: what ``e`` had when it was called.
    """
    size = STEPS + 1
    mu = [0.0] * size
    nu = [0.0] * size
    tiny = f(1.0e-30)
    for i in range(1, STEPS + 1):
        if i == 1:
            mu[1] = b[1]
            nu[1] = -d[1]
        else:
            mu[i] = f(b[i] - f(f(a[i] * c[i - 1]) / mu[i - 1]))
            nu[i] = f(-d[i] - f(f(a[i] * nu[i - 1]) / mu[i - 1]))
        if abs(mu[i]) < tiny:
            mu[i] = tiny if mu[i] > 0.0 else -tiny
    if abs(nu[STEPS]) < tiny:
        e[STEPS] = 0.0
    elif abs(mu[STEPS]) > tiny:
        e[STEPS] = f(nu[STEPS] / mu[STEPS])
    else:
        e[STEPS] = e[STEPS - 1]
        mu[STEPS] = mu[STEPS - 1]
    for i in range(STEPS - 1, 0, -1):
        e[i] = f(f(nu[i] - f(c[i] * e[i + 1])) / mu[i])


# The variables of MethaneDynamics that a run without nitrogen leaves as the run before had them
_STALE = (
    "co2emission",
    "ch4emission",
    "ch4leaching",
    "ch4consumption",
    "ch4stored",
    "cumco2emission",
    "cumch4leaching",
    "cumch4consumpt",
)


class Methane:
    """The methane module: one method per phase (``MethaneDynamics``).

    ``first_run`` is false for a run that DSSAT-CSM makes after others in the same session (see
    `ArahModel`). Its values are single-precision numbers, as in DSSAT-CSM.
    """

    def __init__(self, soilprop, iswnit: str, first_run: bool = True) -> None:
        self.soilprop = soilprop
        self.iswnit = iswnit
        self.first_run = first_run
        self.model = ArahModel(first_run)
        # The days of the steady-state model not solved yet: what each one sets of it
        self.pending: list[tuple] = []
        self.buffer = [[0.0] * (NL + 1) for _ in range(3)]  # Oxidized [1] and reduced [2]
        self.flood = 0.0
        self.newco2tot = 0.0  # Carbon of the CO2 of the decomposition, kg[C]/ha/d
        self.co2emission = 0.0
        self.tch4substrate = 0.0
        self.storageflux = 0.0
        self.ch4stored = 0.0
        self.ch4stored_y = 0.0
        self.ch4production = 0.0
        self.ch4consumption = 0.0
        self.ch4leaching = 0.0
        self.ch4emission = 0.0
        self.ch4plantflux = 0.0
        self.ch4ebullition = 0.0
        self.ch4diffusion = 0.0
        self.ch4_balance = 0.0
        self.cumnewco2 = 0.0
        self.cumco2emission = 0.0
        self.cumch4emission = 0.0
        self.cumch4consumpt = 0.0
        self.cumch4leaching = 0.0
        self.cum_ch4_bal = 0.0
        # Without the nitrogen balance the routine computes nothing, and its output phase
        # hands SOILCBAL the variables that the last run with nitrogen left (zero if none).
        self.stale = dict.fromkeys(_STALE, 0.0)
        # The methane stored at the end of the run before, which SoilOrg still has when it calls
        # SOILCBAL at the start of a season: it calls the initialization of this module later.
        self.ch4stored_before = 0.0

    def inherit(self, previous: "Methane") -> None:
        """Take what the routine keeps (``SAVE``) from the run before of the session."""
        if previous.pending or previous.model.ya0[BB] == 0.0:
            self.model.setup_was_called()
        if self.iswnit == "N":
            if previous.iswnit == "N":
                self.stale = dict(previous.stale)
            else:
                self.stale = {name: getattr(previous, name) for name in _STALE}

    def seasinit(self, carry: bool = False) -> None:
        """Start a season (the ``INIT`` phase): the buffer of every layer, from ``SAEA``.

        ``carry`` is a run of a sequence after the first: the buffers, the methane stored the
        day before and the transmissivity of the roots go on from the run before.
        """
        self.model.firsttime = True
        self.ch4stored_before = self.ch4stored
        if self.pending:  # DSSAT-CSM solved the days that ended the season before
            self.model.setup_was_called()
        self.pending = []
        if self.iswnit == "N":
            for name in [
                "co2emission",
                "ch4emission",
                "ch4consumption",
                "ch4leaching",
                "cumco2emission",
                "cumch4emission",
                "cumch4consumpt",
                "cumch4leaching",
            ]:
                setattr(self, name, -99.0)
            # But for the methane stored: SOILCBAL finds that of the run before.
            self.ch4stored = self.stale["ch4stored"]
            return
        self.newco2tot = 0.0
        self.co2emission = 0.0
        self.ch4emission = 0.0
        self.ch4consumption = 0.0
        self.ch4leaching = 0.0
        self.ch4stored = 0.0
        self.cumco2emission = 0.0
        self.cumch4emission = 0.0
        self.cumch4consumpt = 0.0
        self.cumch4leaching = 0.0
        self.cumnewco2 = 0.0

        self.ch4stored = 0.0
        if carry:
            return
        self.ch4stored_y = 0.0
        s = self.soilprop
        for i in range(1, s.nlayr + 1):
            # The alternative electron acceptors of the layer, from mol Ceq/m3 to kg Ceq/ha
            buffer = f(f(f(s.saea[i]) * 12.0) * f(f(s.dlayr[i]) / 100.0))
            self.buffer[1][i] = f(buffer * 10.0)
            self.buffer[2][i] = 0.0
        self.model.lamda_rho = LAMDA_RHO

    def rate(
        self,
        sw: Sequence[float],
        rlv: Sequence[float],
        newco2: Sequence[float],
        drain: float,
        flood: float,
        addbuffer: Sequence[float],
    ) -> None:
        """Compute today's methane fluxes.

        ``newco2`` is the carbon released by the decomposition in each layer (index 0: the
        surface), kg[C]/ha; ``drain`` the drainage out of the profile (mm), ``flood`` the depth
        of the flood water (mm) and ``addbuffer`` the alternative electron acceptors that
        today's fertilizer adds to each layer, kg[C]/ha.
        """
        if self.iswnit == "N":
            return
        s = self.soilprop
        nlayr = s.nlayr
        m = self.model
        buffer = self.buffer

        self.co2emission = 0.0
        self.ch4emission = 0.0
        self.ch4consumption = 0.0
        self.ch4leaching = 0.0
        self.ch4production = 0.0
        self.ch4plantflux = 0.0
        self.ch4ebullition = 0.0
        self.ch4diffusion = 0.0

        # The CO2 of the decomposition of the organic matter is the substrate of each layer.
        csubstrate = [0.0] * (NL + 1)
        self.newco2tot = 0.0
        for i in range(1, nlayr + 1):
            if i == 1:
                self.newco2tot = f(f(newco2[0]) + f(newco2[1]))
                csubstrate[1] = self.newco2tot
            else:
                csubstrate[i] = f(newco2[i])
                self.newco2tot = f(self.newco2tot + csubstrate[i])

        flood = f(flood)
        self.flood = flood
        n1 = 2
        # The flood water, between the top of the bund and the soil
        m.z[1] = f(f(REFHEIGHT - flood) / 1000.0)
        m.z[n1] = f(REFHEIGHT / 1000.0)
        for i in range(1, n1 + 1):
            m.theta[i] = 1.0
            m.epsilon[i] = 0.0
            m.lamda[i] = 0.0
            m.vv[OM][i] = 0.0
            m.vv[O2][i] = 0.0
            m.vv[CH4][i] = f(1.5e-5)

        # The soil layers
        self.tch4substrate = 0.0
        self.co2emission = 0.0
        afp = [0.0] * (NL + 1)
        for i in range(1, nlayr + 1):
            bd = f(s.bd[i])
            dlayr = f(s.dlayr[i])
            swi = f(sw[i])
            # Air-filled porosity
            if flood > 0.0:
                afp[i] = 0.0
            else:
                afp[i] = max(0.0, f(f(1.0 - f(bd / f(2.65))) - swi))
            afpmax = f(1.0 - f(bd / f(2.65)))

            # The buffer gains what today's fertilizer adds.
            buffer[1][i] = f(buffer[1][i] + f(addbuffer[i]))
            buffconc = f(f(f(buffer[1][i] / 10.0) / 12.0) / f(dlayr / 100.0))  # mol Ceq/m3

            if afp[i] > f(FRAC_AFPMAX * afpmax):
                # An aerated soil: no methane, aerobic respiration, and the reduced buffer is
                # oxidized again.
                rch4 = 0.0
                rco2 = csubstrate[i]
                regen = f(f(f(BUFFERREGENRATE * afp[i]) / afpmax) * buffer[2][i])
                rbuff = -min(regen, buffer[2][i])
            else:
                # Methane production
                if buffconc > 0.0:
                    rch4 = f(f(0.3) * f(1.0 - f(buffconc / 24.0)))  # mol C/m3/d
                    rch4 = f(f(f(f(rch4 * dlayr) / 100.0) * 12.0) * 10.0)  # kg C/ha/d
                else:
                    rch4 = f(csubstrate[i] / 2.0)
                rch4 = max(0.0, min(rch4, f(csubstrate[i] / 2.0)))
                rco2 = f(csubstrate[i] - f(2.0 * rch4))
                if rco2 > buffer[1][i]:
                    rco2 = buffer[1][i]
                    rch4 = f(f(csubstrate[i] - rco2) / 2.0)
                rbuff = rco2
            buffer[1][i] = f(buffer[1][i] - rbuff)  # Oxidized buffer
            buffer[2][i] = f(buffer[2][i] + rbuff)  # Reduced buffer

            self.tch4substrate = f(self.tch4substrate + rch4)

            # The layer in the steady-state model
            j = i + n1
            m.z[j] = f(m.z[j - 1] + f(dlayr / 100.0))
            m.theta[j] = swi
            m.epsilon[j] = afp[i]
            m.lamda[j] = f(f(rlv[i]) * m.lamda_rho)
            # Methanogenesis and aerobic respiration, from kgC/ha/d to mol/m3/s
            vv = f(f(f(f(rch4 / 10.0) / 12.0) / f(dlayr / 100.0)) / SPD)
            m.vv[OM][j] = vv
            m.vv[O2][j] = vv
            m.vv[CH4][j] = f(1.5e-5)

        # Leaching rate, from mm/d to m3/m2/s
        m.lz = f(f(f(drain) * f(1.0e-3)) / SPD)

        # The steady-state model: its solution of a day starts from that of the day before.
        # It changes no result on a day without methane production in a field that is not
        # flooded (the fluxes are fractions of a substrate of zero, and nothing is stored), so
        # its days are kept and solved, in order, when a day needs the solution: the results
        # are those of solving it every day, and most upland seasons never need it.
        nlayrs = nlayr + n1
        self.pending.append(
            (
                nlayrs,
                m.z[1 : nlayrs + 1],
                m.theta[1 : nlayrs + 1],
                m.epsilon[1 : nlayrs + 1],
                m.lamda[1 : nlayrs + 1],
                [m.vv[sub][1 : nlayrs + 1] for sub in (OM, O2, CH4)],
                m.lz,
            )
        )
        if self.tch4substrate == 0.0 and flood <= 0.0:
            self.ch4production = 0.0
            self.ch4consumption = 0.0
            self.ch4plantflux = 0.0
            self.ch4ebullition = 0.0
            self.ch4diffusion = 0.0
            self.ch4leaching = 0.0
            self.ch4emission = 0.0
            return
        self._solve()

        meth = m.meth
        if m.tsubstrate > 0.0:
            productionfrac = f(meth.production / m.tsubstrate)
            consumptionfrac = f(meth.consumption / m.tsubstrate)
            plantfrac = f(meth.rootfluxout / m.tsubstrate)
            ebullitionfrac = f(meth.ebullition / m.tsubstrate)
            leachingfrac = f(meth.leaching / m.tsubstrate)
        else:
            productionfrac = consumptionfrac = plantfrac = 0.0
            ebullitionfrac = leachingfrac = 0.0
        emissionfrac = f(f(productionfrac - consumptionfrac) - leachingfrac)
        diffusionfrac = f(emissionfrac - f(plantfrac + ebullitionfrac))

        # The fluxes of the substrate, kgC/ha/d
        substrate = self.tch4substrate
        self.ch4production = f(substrate * productionfrac)
        self.ch4consumption = f(substrate * consumptionfrac)
        self.ch4plantflux = f(substrate * plantfrac)
        self.ch4ebullition = f(substrate * ebullitionfrac)
        self.ch4diffusion = f(substrate * diffusionfrac)
        self.ch4leaching = f(substrate * leachingfrac)
        self.ch4emission = f(substrate * emissionfrac)

    def _solve(self) -> None:
        """Solve the steady-state model for the days kept, in order (``Setup``, ``SteadyState``).

        The fluxes are computed for the last day only: those of the days before it would be
        replaced without being read.
        """
        m = self.model
        last = len(self.pending) - 1
        for k, (nlayrs, z, theta, epsilon, lamda, vv, lz) in enumerate(self.pending):
            m.z[1 : nlayrs + 1] = z
            m.theta[1 : nlayrs + 1] = theta
            m.epsilon[1 : nlayrs + 1] = epsilon
            m.lamda[1 : nlayrs + 1] = lamda
            for sub, values in zip((OM, O2, CH4), vv, strict=True):
                m.vv[sub][1 : nlayrs + 1] = values
            m.lz = lz
            m.setup(nlayrs)
            m.steady_state(totals=k == last)
        self.pending = []

    def integr(self) -> None:
        """Integrate: the methane stored, and the totals of the season."""
        if self.iswnit == "N":
            return
        if self.flood > 0.0:
            # The concentration of the model over the profile, in mol/m2, which DSSAT-CSM
            # keeps as if it were kg[C]/ha.
            self.ch4stored = self.model.meth.storage
        else:
            # Half of the methane stored escapes each day.
            x = f(self.ch4stored * 0.5)
            self.ch4emission = f(self.ch4emission + x)
            self.ch4stored = f(self.ch4stored - x)

        self.storageflux = f(self.ch4stored - self.ch4stored_y)
        self.ch4stored_y = self.ch4stored

        self.co2emission = f(f(self.newco2tot - self.ch4production) - self.storageflux)
        self.co2emission = min(self.co2emission, self.newco2tot)

        self.cumnewco2 = f(self.cumnewco2 + self.newco2tot)
        self.cumch4emission = f(self.cumch4emission + self.ch4emission)
        self.cumch4consumpt = f(self.cumch4consumpt + self.ch4consumption)
        self.cumch4leaching = f(self.cumch4leaching + self.ch4leaching)
        self.cumco2emission = f(self.cumco2emission + self.co2emission)

        total = f(f(self.co2emission + self.ch4emission) + self.storageflux)
        total = f(f(total + self.ch4leaching) + self.ch4consumption)
        self.ch4_balance = f(self.newco2tot - total)
        total = f(f(self.cumco2emission + self.cumch4emission) + self.ch4stored)
        total = f(f(total + self.cumch4leaching) + self.cumch4consumpt)
        self.cum_ch4_bal = f(self.cumnewco2 - total)

    def daily_output(self) -> dict[str, float]:
        """Return today's values of the variables DSSAT writes to ``Methane.OUT``, kg[C]/ha."""
        return {
            "CO2TD": self.newco2tot,
            "CO2ED": self.co2emission,
            "CH4SBD": self.tch4substrate,
            "CH4SFD": self.storageflux,
            "CH4STD": self.ch4stored,
            "CH4PRD": self.ch4production,
            "CH4COD": self.ch4consumption,
            "CH4LCD": self.ch4leaching,
            "CH4ED": self.ch4emission,
            "CH4PLD": self.ch4plantflux,
            "CH4EBD": self.ch4ebullition,
            "CH4DID": self.ch4diffusion,
            "CH4BLD": self.ch4_balance,
            "CO2TC": self.cumnewco2,
            "CO2EC": self.cumco2emission,
            "CH4EC": self.cumch4emission,
            "CH4COC": self.cumch4consumpt,
            "CH4LCC": self.cumch4leaching,
            "CH4BLC": self.cum_ch4_bal,
        }


def ghg_output(
    methane: Methane, n2o_emitted: float, cn2o_emitted: float, co2enc: float, co2enc_y: float
) -> dict[str, float]:
    """Return today's values of the variables DSSAT writes to ``GHG.OUT`` (``OpGHG``).

    Daily values in g/ha (``...GED``), cumulative ones in kg/ha (``...EC``) and the cumulative
    emissions as kg of CO2 equivalent per ha (``...CEQC``): CO2 from the net CO2 emitted
    (``co2enc``, estimated from the carbon of the humus, and that of the day before), N2O
    times 298 and CH4 times 25.
    """
    # OpGHG uses REAL for both the emission factors and the conversions.
    co2end = f(f(co2enc - co2enc_y) * 1000.0)
    cceqc = f(co2enc * f(3.67))  # CO2: from C to CO2
    nceqc = f(f(cn2o_emitted * f(1.571)) * 298.0)  # N2O: from N to N2O, times 298
    mceqc = f(f(methane.cumch4emission * f(1.33)) * 25.0)  # CH4: from C to CH4, times 25
    return {
        "CO2GED": f(methane.co2emission * 1000.0),
        "CO2END": co2end,
        "N2OGED": f(n2o_emitted * 1000.0),
        "CH4GED": f(methane.ch4emission * 1000.0),
        "CO2EC": methane.cumco2emission,
        "CO2ENC": co2enc,
        "N2OEC": cn2o_emitted,
        "CH4EC": methane.cumch4emission,
        "CCEQC": cceqc,
        "NCEQC": nceqc,
        "MCEQC": mceqc,
        "TCEQC": f(f(cceqc + nceqc) + mceqc),
    }
