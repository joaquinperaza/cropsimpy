"""Integrate the daily carbon and nitrogen budgets in CROPGRO order.

Fortran sources: Plant/CROPGRO/CROPGRO.for.
"""

from typing import TYPE_CHECKING

from cropsimpy.core.fortran import single
from cropsimpy.core.phases import Phase

from .allocation import demand, mobil, respir
from .growth import freeze, grow, senes
from .reproductive import pods
from .root import nfix, nuptak, roots
from .state import State
from .vegetative import veggr

if TYPE_CHECKING:
    from .phosphorus import PCgro


def balance(
    s: State,
    phosphorus: "PCgro | None" = None,
    spi_avail: list[float] | None = None,
) -> None:
    """Integrate the daily carbon and nitrogen budgets in CROPGRO order."""
    if s.das >= s.nveg0:
        s.navl = 0.0
        s.pgavl = 0.0
        s.cminep = s.cmobmx * (s.dtx + s.dxr57) * (s.wcrst + s.wcrrt + s.wcrsh + s.wcrlf)
        s.pgavl = s.pg + s.cminep
        respir(s)
        if s.mainr > s.pgavl:
            s.pgavl = 0.0
        else:
            s.pgavl = s.pgavl - s.mainr
        if s.iswdis == "Y":
            s.pest.integrate(s)
            if s.asmdot > 1.0e-4:
                s.pgavl = s.pgavl - s.asmdot
                s.pgavl = max(0.0, s.pgavl)
        # DEMAND receives the carbon balance after maintenance as a REAL.
        # Preserve this boundary for PODS without changing the amount spent
        # on mineral uptake, remobilisation and symbiotic fixation.
        carbon_at_demand = s.pgavl
        demand(s, Phase.INTEGR)
        if s.yrdoy == s.yrend:
            return
        if s.sdnpl > 0.0001:
            s.navl = max(s.sdnpl * s.dtx / 7.0, 0.0)
            s.sdnpl = s.sdnpl - s.navl
        else:
            s.sdnpl = 0.0
            s.navl = 0.0
        if s.iswnit == "Y":
            nuptak(s, Phase.INTEGR)
            s.rspno3 = s.trno3u / 0.16 * s.rno3c
            s.rspnh4 = s.trnh4u / 0.16 * s.rnh4c
            if s.pgavl < (s.rspno3 + s.rspnh4):
                s.pgavl = 0.0
            else:
                s.pgavl = s.pgavl - (s.rspno3 + s.rspnh4)
            s.navl = s.navl + s.trnu
        mobil(s, Phase.INTEGR)
        if phosphorus is not None:
            phosphorus.integr(s, spi_avail)
        if s.pgavl > s.nminea / 0.16 * s.rpro:
            s.pgavl = s.pgavl - s.nminea / 0.16 * s.rpro
        else:
            s.pgavl = 0.0
        s.navl = s.navl + s.nminea
        # CROPGRO.for compares the same two REAL pools for both sinks.
        # If they are equal, the plant has neither a reproductive N deficit
        # nor excess N for vegetative growth. A double residue would give
        # NFIX a positive carbon budget even at exact satisfaction.
        deficit = s.ndmrep - s.navl
        if single(s.ndmrep) == single(s.navl):
            deficit = 0.0
        s.ctonodr = max(0.0, deficit * s.rfixn / 0.16)
        s.ctonodr = min(s.ctonodr, s.pgavl)
        s.ctonod = 0.0
        s.cavveg = max(0.0, (s.pgavl - s.cdmrep))
        s.navlv = max(0.0, -deficit)
        s.cndfx = max(0.0, (s.rfixn / 0.16) * (s.ndmveg - s.navlv))
        if s.cavveg > 1.0e-4 and s.cndfx > 1.0e-4:
            s.proveg = s.prolfi * s.frlf + s.prorti * s.frrt + s.prosti * s.frstm
            s.ctonod = s.cavveg - (s.cavveg + (s.navlv * s.rfixn / 0.16)) * s.agrvg / (
                s.agrvg + s.proveg * s.rfixn
            )
        if s.das < s.nr2:
            s.cnodmn = s.cavveg * s.frrt * s.frcnod
        else:
            s.cnodmn = 0.0
        s.ctonod = min(s.cnodmn + max(0.0, s.ctonod), s.cavveg) + s.ctonodr
        if s.iswnit == "Y" and s.iswsym == "Y" and single(s.vstage) > single(s.ttfix):
            nfix(s, Phase.INTEGR)
        if (s.iswnit == "Y") and (s.iswsym == "U") or (s.iswnit != "Y"):
            s.nfixn = max(0.0, s.ndmrep + s.ndmveg - s.navl)
            s.cnod = s.rfixn * s.nfixn / 0.16
        if s.pgavl > s.cnod:
            s.pgavl = s.pgavl - s.cnod
        else:
            s.pgavl = 0.0
        # For the seed-set decision PODS also needs the REAL sum before
        # and after adding fixed N, as computed in CROPGRO.for.
        navl_real = None
        if s.iswnit == "Y" and s.nfixn > 0.0:
            navl_real = single(single(s.navl) + single(s.nfixn))
        s.navl = s.navl + s.nfixn
        # PODS can consume all the available carbon or nitrogen. Keep the REAL
        # subtraction order here: even a tiny positive WRDOTN deepens the roots.
        carbon_cost = carbon_at_demand - s.pgavl
        pgavl_real = single(single(carbon_at_demand) - carbon_cost)
        s.pgavl = single(s.pgavl)
        s.navl = single(s.navl)
        pods(s, Phase.INTEGR, navl_real=navl_real, pgavl_real=pgavl_real)
        s.cgrsd = single(s.wsddtn * s.agrsd3)
        s.cgrsh = single(s.wshdtn * s.agrsh1)
        if s.pgavl > single(s.cgrsd + s.cgrsh):
            s.pgavl = single(single(s.pgavl - s.cgrsd) - s.cgrsh)
        else:
            s.pgavl = 0.0
        s.navl = single(s.navl - single(s.ngrsd + s.ngrsh))
        s.pgavl = max(0.0, s.pgavl)
        s.navl = max(0.0, s.navl)
        s.csavev = s.cadpr1 * s.pgavl * s.fracdn
        s.pgavl = s.pgavl - s.csavev
        veggr(s, Phase.INTEGR)
        s.pgavl = s.pgavl - s.agrvg * (s.wldotn + s.wsdotn + s.wrdotn)
        s.navl = s.navl - (s.ngrlf + s.ngrst + s.ngrrt)
        s.navl = s.navl - (s.nadlf + s.nadst + s.nadrt)
        s.pgavl = s.pgavl - (s.cadst + s.cadlf) * s.pch2o
        senes(s, Phase.INTEGR)
        if s.tmin < s.freez1:
            freeze(s)
        else:
            s.wlfdot = 0.0
        roots(s, Phase.INTEGR)
        if (s.trnu + s.nfixn + s.nminea) > 1.0e-4:
            s.rproav = ((s.rspno3 + s.rspnh4) * 0.16 + s.nfixn * s.rfixn + s.nminea * s.rpro) / (
                s.trnu + s.nfixn + s.nminea
            )
        else:
            s.rproav = (s.rno3c + s.rnh4c) / 2.0
        s.agrsd2 = (
            s.fninsd * 6.25 * s.rproav
            + s.pminsd * s.rmin
            + s.pligsd * s.rlig
            + s.poasd * s.roa
            + s.potlip * s.rlip
            + s.potcar * s.rch2o
        )
        s.agrsh2 = (
            s.proshi * s.rproav
            + s.plipsh * s.rlip
            + s.pligsh * s.rlig
            + s.poash * s.roa
            + s.pminsh * s.rmin
            + s.pcarsh * s.rch2o
        )
        s.agrvg2 = s.agrvg + (s.frlf * s.prolfi + s.frrt * s.prorti + s.frstm * s.prosti) * s.rproav
        grow(s, Phase.INTEGR)
        if (s.wtlf + s.stmwt) > 0.0001:
            s.pcnveg = (s.wtnlf + s.wtnst) / (s.wtlf + s.stmwt) * 100.0
        else:
            s.pcnveg = 0.0
