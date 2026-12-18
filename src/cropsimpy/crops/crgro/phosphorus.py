"""CROPGRO's adapter for the generic plant P balance, from P_CGRO.for."""

from typing import TYPE_CHECKING

from cropsimpy.core.fortran import NL, single
from cropsimpy.core.messages import current_log
from cropsimpy.crops.plantp import PPlant, RootSoilVol

from .state import State

if TYPE_CHECKING:
    from cropsimpy.crops.plant import PlantSetup


class PCgro:
    """Translate the CROPGRO pools and physiological stages for P_PLANT."""

    def __init__(self, s: State, setup: "PlantSetup") -> None:
        self.pp = PPlant()
        self.soilprop = setup.soilprop
        self.rootsoilvol = setup.rootsoilvol or RootSoilVol()
        self.op = setup.plantp_outputs
        self.senesce_p = [0.0] * (NL + 1)
        # PLANT initializes the season of the crop after the soil modules: the notes of
        # RootSoilVol and P_PLANT come after theirs in INFO.OUT (`season_notes`), though the
        # crop is created before the soil starts its season here.
        log = current_log()
        first = len(log.messages) if log is not None else 0
        # IPGROW converts row spacing to metres. RootSoilVol reads centimetres.
        self.rootsoilvol.seasinit(s.iswpho, s.pltpop, s.pltpop, s.rowspc * 100.0, setup.species)
        self._inputs(s)
        self.pp.seasinit(s.iswpho, s.crop, setup.species)
        self._notes = log.messages[first:] if log is not None else []
        if log is not None:
            del log.messages[first:]
        if self.op is not None:
            self.op.seasinit(self.pp)

    def season_notes(self) -> None:
        """Write the notes of the season initialization, where PLANT's ``SEASINIT`` is."""
        log = current_log()
        if log is not None:
            log.messages.extend(self._notes)
        self._notes = []

    def _inputs(self, s: State) -> None:
        pp = self.pp
        # Crop masses are in g/m2. The generic plant P model uses kg/ha.
        pp.leaf_kg = single(s.wtlf * 10.0)
        pp.stem_kg = single(s.stmwt * 10.0)
        pp.root_kg = single(s.rtwt * 10.0)
        pp.shel_kg = single(s.shelwt * 10.0)
        pp.seed_kg = single(s.sdwt * 10.0)
        pp.phfrac1, pp.phfrac2 = s.vegfrac, s.seedfrac
        pp.shutmob, pp.rootmob, pp.shelmob = s.shutmob, s.rootmob, s.shelmob

    def emerg(self, s: State) -> None:
        self._inputs(s)
        self.pp.emerg()
        if self.op is not None:
            self.op.emerg(self.pp)

    def integr(self, s: State, spi_avail: list[float] | None) -> None:
        """P_CGRO runs after MOBIL, before the new tissue is allocated in GROW."""
        assert spi_avail is not None
        self._inputs(s)
        pp = self.pp
        # PLANT has already cleared the residues in RATE. GROW computes the
        # day's senescence later, so these P losses can be zero even on days
        # when biomass and N subsequently fall to the ground.
        self.senesce_p[0] = pp.sensurfp = single(s.senesce_reswt[0] * pp.pconc_shut)
        pp.sensoilp = 0.0
        for layer in range(1, s.nlayr + 1):
            self.senesce_p[layer] = single(s.senesce_reswt[layer] * pp.pconc_root)
            pp.sensoilp = single(pp.sensoilp + self.senesce_p[layer])
        self.rootsoilvol.grow(s.iswpho, s.dlayr, s.ds, s.nlayr, s.pltpop, s.rlv, s.rtdep)
        pp.integr(
            s.rlv,
            spi_avail,
            s.pcnveg,
            self.soilprop,
            single(single(s.wlidot + s.wsidot) * 10.0),
            single(s.wridot * 10.0),
            single(s.wshidt * 10.0),
            single(s.swidot * 10.0),
        )
        # The REAL outputs of P_CGRO feed today's partitioning in VEGGR
        # and tomorrow's photosynthesis in ETPhot.
        s.pstres1, s.pstres2 = single(pp.pstres1), single(pp.pstres2)

    def output(self, s: State, frop: int) -> None:
        self._inputs(s)
        if self.op is not None:
            self.op.output(self.pp, s.yrdoy, s.das, frop, s.yrplt, s.mdate)
        self.pp.after_output()

    def seasend(self, s: State) -> None:
        self._inputs(s)
        if self.op is not None:
            self.op.seasend(self.pp)
        self.pp.after_output()
