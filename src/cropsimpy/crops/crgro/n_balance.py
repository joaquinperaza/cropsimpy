"""Seasonal nitrogen in the CROPGRO plant, in kg N/ha.

Fortran sources: `Plant/CROPGRO/CROPGRO.for` (SEASEND) and `Plant/CROPGRO/PlantNBal.for`.
"""

from cropsimpy.core.fortran import single
from cropsimpy.core.outputs import OutputSwitches

from .state import State


def plant_n_balance(s: State, *, switches: OutputSwitches | None = None) -> dict[str, float]:
    """Return the 27 numbers of `PlantNBal.OUT`, or an empty record if output is disabled.

    ``switches`` are the output switches of the run as the input module sets them: ``VBOSE``
    A or D asks for the nitrogen outputs whatever ``NIOUT`` says.

    The first seven triples are the harvest, loss and cumulative nitrogen of each
    component and then of the whole plant. Keys use the Fortran variable names.
    The two lines labelled TOTAL N are `N_OUTPUT` (including leakage) and `N_INPUT`
    (seed, fixation and uptake). Their small difference is retained.
    """
    if s.iswnit != "Y" or (switches and (switches.idetl in ("N", "0") or switches.idetn == "N")):
        return {}

    # Keep the order of the REAL additions. The root precedes shell and seed in
    # the calculation, though it follows both in the printed table.
    def total(*values: float) -> float:
        result = 0.0
        for value in values:
            result = single(result + single(value))
        return result

    def kg_ha(value: float) -> float:
        return single(single(value) * 10.0)

    wtnall = total(s.wtnla, s.wtnsa, s.wtnra, s.wtnsha, s.wtnsda, s.wtnna)
    wtnhar = total(s.wtnlf, s.wtnst, s.wtnrt, s.wtnsh, s.wtnsd, s.wtnnod)
    wtnoff = total(s.wtnlo, s.wtnso, s.wtnro, s.wtnsho, s.wtnsdo, s.wtnno)
    return {
        "WTNLF": kg_ha(s.wtnlf),
        "WTNLO": kg_ha(s.wtnlo),
        "WTNLA": kg_ha(s.wtnla),
        "WTNST": kg_ha(s.wtnst),
        "WTNSO": kg_ha(s.wtnso),
        "WTNSA": kg_ha(s.wtnsa),
        "WTNSH": kg_ha(s.wtnsh),
        "WTNSHO": kg_ha(s.wtnsho),
        "WTNSHA": kg_ha(s.wtnsha),
        "WTNSD": kg_ha(s.wtnsd),
        "WTNSDO": kg_ha(s.wtnsdo),
        "WTNSDA": kg_ha(s.wtnsda),
        "WTNRT": kg_ha(s.wtnrt),
        "WTNRO": kg_ha(s.wtnro),
        "WTNRA": kg_ha(s.wtnra),
        "WTNNOD": kg_ha(s.wtnnod),
        "WTNNO": kg_ha(s.wtnno),
        "WTNNA": kg_ha(s.wtnna),
        "WTNHAR": kg_ha(wtnhar),
        "WTNOFF": kg_ha(wtnoff),
        "WTNALL": kg_ha(wtnall),
        "TNLEAK": kg_ha(s.tnleak),
        "N_OUTPUT": total(kg_ha(wtnall), kg_ha(s.tnleak)),
        "SEEDNI": kg_ha(s.seedni),
        "WTNFX": kg_ha(s.wtnfx),
        "WTNUP": kg_ha(s.wtnup),
        "N_INPUT": total(kg_ha(s.wtnup), kg_ha(s.seedni), kg_ha(s.wtnfx)),
    }
