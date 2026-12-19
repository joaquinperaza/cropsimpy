"""Integrate the daily carbon and nitrogen budgets in CROPGRO order.

Fortran sources: Plant/CROPGRO/CROPGRO.for.
"""

from collections.abc import Callable
from typing import TYPE_CHECKING

from cropsimpy.core.fortran import single
from cropsimpy.core.phases import Phase

from .allocation import demand, mobil, respir
from .growth import freeze, grow, senes
from .poddet import poddet
from .reproductive import pods
from .root import nfix, nuptak, roots
from .state import State
from .vegetative import veggr

if TYPE_CHECKING:
    from .phosphorus import PCgro


def _carbon_supply(s: State, real: Callable[[float], float]) -> None:
    """CROPGRO carbon supply before DEMAND, in source order.

    Round each intermediate before subtracting respiration or pest losses.
    """
    reserves = real(real(s.wcrst) + real(s.wcrrt))
    reserves = real(reserves + real(s.wcrsh))
    reserves = real(reserves + real(s.wcrlf))
    rate = real(real(s.cmobmx) * real(real(s.dtx) + real(s.dxr57)))
    s.cminep = real(rate * reserves)
    s.pgavl = real(real(s.pg) + s.cminep)
    respir(s, real)
    s.pgavl = max(0.0, real(s.pgavl - s.mainr))
    if s.iswdis == "Y":
        s.pest.integrate(s)
        if single(s.asmdot) > single(1.0e-4):
            s.pgavl = max(0.0, real(s.pgavl - real(s.asmdot)))


def _reserve_nodule_carbon(s: State, real: Callable[[float], float]) -> None:
    """Charge the cost of mobilized N and allocate carbon before NFIX.

    CROPGRO first adds mobilized N to the available pool. Reassociating
    (NDMREP - NAVL) - NMINEA can hide a real deficit at the last bit.
    In particular, the sum entering the comparison is stored as REAL.
    """
    carbon, nitrogen = real(s.pgavl), real(s.navl)
    mined, fraction = real(s.nminea), real(0.16)
    cost = real(real(mined / fraction) * real(s.rpro))
    s.pgavl = real(carbon - cost) if carbon > cost else 0.0
    s.navl = real(nitrogen + mined)

    # Both uses of the demand difference have the same zero in REAL.
    demand = real(s.ndmrep)
    deficit = real(demand - s.navl)
    if single(demand) == single(s.navl):
        deficit = 0.0
    fix = real(s.rfixn)
    reproductive = real(real(deficit * fix) / fraction)
    s.ctonodr = min(max(0.0, reproductive), s.pgavl)
    s.cavveg = max(0.0, real(s.pgavl - real(s.cdmrep)))
    s.navlv = max(0.0, -deficit)
    shortfall = real(real(s.ndmveg) - s.navlv)
    s.cndfx = max(0.0, real(real(fix / fraction) * shortfall))
    s.ctonod = 0.0
    if single(s.cavveg) > single(1.0e-4) and single(s.cndfx) > single(1.0e-4):
        leaf = real(real(s.prolfi) * real(s.frlf))
        root = real(real(s.prorti) * real(s.frrt))
        stem = real(real(s.prosti) * real(s.frstm))
        s.proveg = real(real(leaf + root) + stem)
        credit = real(real(s.navlv * fix) / fraction)
        price = real(s.agrvg)
        demand_c = real(real(s.cavveg + credit) * price)
        total = real(price + real(s.proveg * fix))
        s.ctonod = real(s.cavveg - real(demand_c / total))

    s.cnodmn = 0.0
    if s.das < s.nr2:
        s.cnodmn = real(real(s.cavveg * real(s.frrt)) * real(s.frcnod))
    reserve = real(s.cnodmn + max(0.0, s.ctonod))
    s.ctonod = real(min(reserve, s.cavveg) + s.ctonodr)


def _pod_supply(s: State, real: Callable[[float], float]) -> None:
    """Charge the nodule carbon cost and credit fixed N once, before PODS."""
    if s.iswnit != "Y" or s.iswsym == "U":
        need = real(s.ndmrep + s.ndmveg)
        s.nfixn = max(0.0, real(need - s.navl))
        s.cnod = real(real(s.rfixn * s.nfixn) / real(0.16))
    s.pgavl = max(0.0, real(s.pgavl - s.cnod))
    s.navl = real(s.navl + s.nfixn)


def _vegetative_supply(s: State, real: Callable[[float], float]) -> None:
    """Pass the remaining carbon and N from PODS to VEGGR.

    CROPGRO compares with the sum of the two costs but subtracts the costs
    one at a time for carbon. Nitrogen uses one subtraction of the sum.
    Even a one-ULP remainder can permit extension of the root front.
    """
    s.cgrsd = single(real(s.wsddtn) * real(s.agrsd3))
    s.cgrsh = single(real(s.wshdtn) * real(s.agrsh1))
    if s.pgavl > single(s.cgrsd + s.cgrsh):
        s.pgavl = max(0.0, single(single(s.pgavl - s.cgrsd) - s.cgrsh))
    else:
        s.pgavl = 0.0
    s.navl = max(0.0, single(s.navl - single(real(s.ngrsd) + real(s.ngrsh))))
    s.csavev = real(real(real(s.cadpr1) * s.pgavl) * real(s.fracdn))
    s.pgavl = real(s.pgavl - s.csavev)


def balance(
    s: State,
    phosphorus: "PCgro | None" = None,
    spi_avail: list[float] | None = None,
) -> None:
    """Integrate the daily carbon and nitrogen budgets in CROPGRO order."""
    if s.das >= s.nveg0:
        s.navl = 0.0
        _carbon_supply(s, single)
        demand(s, Phase.INTEGR)
        if s.yrdoy == s.yrend:
            return
        if s.sdnpl > single(0.0001):
            s.navl = max(single(single(s.sdnpl * s.dtx) / 7.0), 0.0)
            s.sdnpl = single(s.sdnpl - s.navl)
        else:
            s.sdnpl = 0.0
            s.navl = 0.0
        if s.iswnit == "Y":
            nuptak(s, Phase.INTEGR)
            s.rspno3 = single(single(s.trno3u / single(0.16)) * s.rno3c)
            s.rspnh4 = single(single(s.trnh4u / single(0.16)) * s.rnh4c)
            if s.pgavl < single(s.rspno3 + s.rspnh4):
                s.pgavl = 0.0
            else:
                s.pgavl = single(s.pgavl - single(s.rspno3 + s.rspnh4))
            s.navl = single(s.navl + s.trnu)
        mobil(s, Phase.INTEGR)
        if phosphorus is not None:
            phosphorus.integr(s, spi_avail)
        _reserve_nodule_carbon(s, single)
        if s.iswnit == "Y" and s.iswsym == "Y" and single(s.vstage) > single(s.ttfix):
            nfix(s, Phase.INTEGR)
        _pod_supply(s, single)
        pods(s, Phase.INTEGR)
        if s.detach == "Y" and s.das >= s.nr1:
            poddet(s, Phase.INTEGR)
        _vegetative_supply(s, single)
        veggr(s, Phase.INTEGR)
        s.pgavl = single(s.pgavl - single(s.agrvg * single(single(s.wldotn + s.wsdotn) + s.wrdotn)))
        s.navl = single(s.navl - single(single(s.ngrlf + s.ngrst) + s.ngrrt))
        s.navl = single(s.navl - single(single(s.nadlf + s.nadst) + s.nadrt))
        s.pgavl = single(s.pgavl - single(single(s.cadst + s.cadlf) * s.pch2o))
        senes(s, Phase.INTEGR)
        if s.tmin < s.freez1:
            freeze(s)
        else:
            s.wlfdot = 0.0
        roots(s, Phase.INTEGR)
        if single(single(s.trnu + s.nfixn) + s.nminea) > single(0.0001):
            s.rproav = single(
                single(
                    single(
                        single(single(s.rspno3 + s.rspnh4) * single(0.16))
                        + single(s.nfixn * s.rfixn)
                    )
                    + single(s.nminea * s.rpro)
                )
                / single(single(s.trnu + s.nfixn) + s.nminea)
            )
        else:
            s.rproav = single(single(s.rno3c + s.rnh4c) / 2.0)
        s.agrsd2 = single(
            single(
                single(
                    single(
                        single(
                            single(single(s.fninsd * 6.25) * s.rproav) + single(s.pminsd * s.rmin)
                        )
                        + single(s.pligsd * s.rlig)
                    )
                    + single(s.poasd * s.roa)
                )
                + single(s.potlip * s.rlip)
            )
            + single(s.potcar * s.rch2o)
        )
        s.agrsh2 = single(
            single(
                single(
                    single(
                        single(single(s.proshi * s.rproav) + single(s.plipsh * s.rlip))
                        + single(s.pligsh * s.rlig)
                    )
                    + single(s.poash * s.roa)
                )
                + single(s.pminsh * s.rmin)
            )
            + single(s.pcarsh * s.rch2o)
        )
        s.agrvg2 = single(
            s.agrvg
            + single(
                single(
                    single(single(s.frlf * s.prolfi) + single(s.frrt * s.prorti))
                    + single(s.frstm * s.prosti)
                )
                * s.rproav
            )
        )
        grow(s, Phase.INTEGR)
        if single(s.wtlf + s.stmwt) > single(0.0001):
            s.pcnveg = single(single(single(s.wtnlf + s.wtnst) / single(s.wtlf + s.stmwt)) * 100.0)
        else:
            s.pcnveg = 0.0
