"""The seasonal nitrogen balance of the soil (DSSAT-CSM ``SoilNBalSum``).

At the end of the season DSSAT-CSM writes to ``SoilNBalSum.OUT`` the nitrogen of the soil when
the season started and when it ended, what was added to it and taken from it, and what is left
unexplained: the balance, which is zero if no nitrogen was created or lost by the model.

Fortran source: ``Soil/SoilUtilities/SoilNBalSum.for`` (``SoilNBalSum``), with the terms that
``Soil/Inorganic_N/SoilNiBal.for`` (``SoilNiBal``) and ``Soil/SoilUtilities/SoilNoPoBal.for``
(``SoilNoPoBal``) pass to it. The daily balances and the reports that those two routines write
(``SoilNiBal.OUT``, ``SoilNoBal.OUT``) are not translated.
"""

from cropsimpy.soil.mulch import Mulch
from cropsimpy.soil.organic import SoilOrg
from cropsimpy.soil.soilni import SoilNi


class SoilNBalSum:
    """The seasonal nitrogen balance: one method per phase."""

    def __init__(self) -> None:
        self.state_init: dict[str, float] = {}
        self.resleftei = 0.0  # N in the surface residues when the season starts, kg/ha

    @staticmethod
    def _state(soilorg: SoilOrg, soilni: SoilNi, mulch: Mulch) -> dict[str, float]:
        """Return the nitrogen in the soil, kg/ha, by pool (codes of ``SoilNBalSum.OUT``)."""
        return {
            "SN0D": mulch.mulchn,  # Surface residues
            "S1NTD": 0.0,  # Pools of the CENTURY method
            "S2NTD": soilorg.tsome,  # Humus
            "S3NTD": 0.0,
            "LNTD": soilorg.tlite,  # Fresh organic matter in the soil
            # Inorganic: nitrate, ammonium, urea and the gases held in the soil
            "NIAD": soilni.tno3 + soilni.tnh4 + soilni.turea + soilni.n2o.tngsoil,
        }

    def seasinit(self, soilorg: SoilOrg, soilni: SoilNi, mulch: Mulch) -> None:
        """Remember the nitrogen of the soil when the season starts."""
        self.state_init = self._state(soilorg, soilni, mulch)
        # SoilNoPoBal balances the organic N with the N of the initial surface residues
        # (RESLEFTEI), but the value it passes to SoilNBalSum comes from an array that it only
        # sets in the seasons of a sequence after the first (LITEi): it is zero here, in the
        # file and in the organic balance of the file, which is then off by that N.
        self.resleftei = self.state_init["SN0D"]
        self.state_init["SN0D"] = 0.0

    def seasend(
        self,
        soilorg: SoilOrg,
        soilni: SoilNi,
        mulch: Mulch,
        amtfer: float,
        cumresn: float = 0.0,
        unreleasedn: float = 0.0,
    ) -> dict[str, float]:
        """Return the values of the line of ``SoilNBalSum.OUT``.

        ``amtfer`` is the N applied as fertilizer, ``cumresn`` that of the residues and
        organic fertilizers applied and ``unreleasedn`` the N that slow-release fertilizers
        still hold, kg/ha.
        """
        state_init = self.state_init
        state = self._state(soilorg, soilni, mulch)
        state["NIAD"] = state["NIAD"] + unreleasedn
        n2o = soilni.n2o
        add = {
            "HRNH": 0.0,  # Harvest residues of a previous crop: single seasons have none
            "RESNC": cumresn,  # Organic matter applied
            "NICM": amtfer,  # Fertilizer
            "SNNTC": soilorg.cumsenn,  # Senesced by the crop
        }
        sub = {
            "NLCM": soilni.cleach,  # Leached
            "TDFC": soilni.cntiledr,  # To tile drains
            "NUCM": soilni.cnuptake,  # Taken up by the crop
            # Lost as gases: ammonia, and the N2O, N2 and NO emitted
            "NGasC": soilni.oxlayr.totaml + (n2o.cn2o_emitted + n2o.cn2_emitted + n2o.cno_emitted),
            "RNRO": 0.0,  # Lost with the flood water: there is none
        }
        miner = {"NMNC": soilni.cminern, "NIMC": soilni.cimmobn}

        bal_inorganic = (
            state["NIAD"]
            - state_init["NIAD"]  # Change of the state
            - (add["NICM"] + miner["NMNC"])  # Additions
            + (sum(sub.values()) + miner["NIMC"])  # Subtractions
        )
        bal_organic = (
            (sum(state.values()) - state["NIAD"])  # Final state
            - (sum(state_init.values()) - state_init["NIAD"])  # Initial state
            - (add["HRNH"] + add["RESNC"] + add["SNNTC"] + miner["NIMC"])  # Additions
            + miner["NMNC"]  # Subtractions
        )
        return {
            **{f"{code}i": value for code, value in state_init.items()},
            **state,
            **add,
            **sub,
            **miner,
            "InNBal": bal_inorganic,
            "OrgNBal": bal_organic,
            # The overall balance is the sum of the balances of SoilNoPoBal and SoilNiBal,
            # which do count the N of the initial surface residues.
            "SNBAL": (bal_organic - self.resleftei) + bal_inorganic,
        }
