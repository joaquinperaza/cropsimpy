"""The CERES wheat and barley model (DSSAT-CSM module ``CSCER``).

`Cscer` is what the simulation driver talks to. It follows the phase protocol of
DSSAT-CSM: it is initialized once, and then every day it is asked for its rates and, when all
modules have computed theirs, to integrate them.

Fortran source: ``Plant/CERES-Wheat_Barley/CSCER.for`` and ``CSCERES_Interface.for``, and the
daily and end-of-season values written by ``CER_Output.for``.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from cropsimpy.core.dates import cstimdif
from cropsimpy.core.fortran import one_based
from cropsimpy.crops.cscer.growth import growth
from cropsimpy.crops.cscer.init import Inputs, init
from cropsimpy.crops.cscer.integrate import integrate
from cropsimpy.crops.cscer.state import NOT_REACHED, State
from cropsimpy.crops.summary import Summary


@dataclass
class Environment:
    """What the other modules tell the crop on a given day.

    Per-layer values are lists with one item per soil layer, top layer first.
    """

    yeardoy: int
    srad: float  # Solar radiation, MJ m-2 d-1
    tmax: float  # deg C
    tmin: float  # deg C
    rain: float  # mm
    co2: float  # vpm
    daylt: float  # Day length including civil twilight, h
    snow: float = 0.0  # Snow on the ground, mm
    sw: Sequence[float] = ()  # Soil water, cm3/cm3
    st: Sequence[float] = ()  # Soil temperature, deg C
    no3: Sequence[float] = ()  # Nitrate, mg N per kg soil
    nh4: Sequence[float] = ()  # Ammonium, mg N per kg soil
    eo: float = 0.0  # Potential evapotranspiration, mm/d
    eop: float = 0.0  # Potential plant transpiration, mm/d
    ep: float = 0.0  # Plant transpiration, mm/d
    et: float = 0.0  # Evapotranspiration, mm/d
    trwup: float = 0.0  # Potential root water uptake, cm/d
    yrplt: int = -99  # Planting date decided by the management module


@dataclass
class SoilLayers:
    """Properties of the soil layers that the crop needs. One item per layer, top first."""

    dlayr: Sequence[float]  # Thickness, cm
    ll: Sequence[float]  # Lower limit, cm3/cm3
    dul: Sequence[float]  # Drained upper limit, cm3/cm3
    sat: Sequence[float]  # Saturation, cm3/cm3
    bd: Sequence[float]  # Bulk density, g/cm3
    shf: Sequence[float]  # Root growth (soil hospitality) factor, 0-1


class Cscer:
    """CERES wheat and barley."""

    def __init__(self, inputs: Inputs, soil: SoilLayers) -> None:
        self.state = s = State()
        init(s, inputs)
        s.nlayr = len(soil.dlayr)
        self.update_soil(soil)

    def update_soil(self, soil: SoilLayers) -> None:
        """Take the properties of the soil layers, which the soil module may change daily."""
        s = self.state
        s.dlayr = one_based(soil.dlayr)
        s.ll = one_based(soil.ll)
        s.dul = one_based(soil.dul)
        s.sat = one_based(soil.sat)
        s.bd = one_based(soil.bd)
        s.shf = one_based(soil.shf)
        s.depmax = sum(soil.dlayr)

    def rate(self, env: Environment) -> None:
        """Compute today's rates (the ``RATE`` phase)."""
        s = self.state
        s.yeardoy = env.yeardoy
        s.srad = env.srad
        s.tmax = env.tmax
        s.tmin = env.tmin
        s.rain = env.rain
        s.co2 = env.co2
        s.daylt = env.daylt
        s.snow = env.snow
        s.sw = one_based(env.sw)
        s.st = one_based(env.st)
        s.no3left = one_based(env.no3)
        s.nh4left = one_based(env.nh4)
        s.eo = env.eo
        s.eop = env.eop
        s.ep = env.ep
        s.et = env.et
        s.trwup = env.trwup
        s.yearpltcsm = env.yrplt
        growth(s)

    def integrate(self, sw: Sequence[float] | None = None, et: float | None = None) -> None:
        """Update the state with today's rates (the ``INTEGR`` phase).

        With a soil water balance, ``sw`` is the water content of the layers and ``et`` the
        evapotranspiration after the soil and the soil-plant-atmosphere modules have integrated
        today's rates: in DSSAT-CSM they do so before the crop, which then sees their new values.
        """
        s = self.state
        if sw is not None:
            s.sw = one_based(sw)
        if et is not None:
            s.et = et
        integrate(s)

    @property
    def planted(self) -> bool:
        return self.state.yearplt < NOT_REACHED

    @property
    def harvested(self) -> bool:
        """True from the day the crop is harvested, which ends the season."""
        return self.state.stgdoy[11] == self.state.yeardoy

    def daily_output(self) -> dict[str, float]:
        """Return today's values of the variables DSSAT writes to ``PlantGro.OUT``.

        The keys are DSSAT's output codes. Call it after `integrate`.
        """
        s = self.state
        year, doy = divmod(s.yeardoy, 1000)
        slaout = -99.0
        if s.lfwt > 1.0e-6 and s.sla > 0.0:
            slaout = (s.pla - s.senla) / (s.lfwt * (1.0 - s.lshfr) + s.llrswt)
        saidout = s.said + s.lshai
        return {
            "YEAR": year,
            "DOY": doy,
            "DAS": s.das,
            "DAP": s.dap,
            "TMEAN": s.tmean,
            "TKILL": s.tkill,
            "GSTD": s.zstage,
            "L#SD": s.lnumsd,
            "PARID": s.pari,
            "PARUD": s.parued,
            "AWAD": min(999.9, s.carboa),
            "LAID": s.lai,
            "SAID": saidout,
            "CAID": s.lai + saidout,
            "TWAD": s.twad,
            "SDWAD": s.sdwad,
            "RWAD": s.rwad,
            "CWAD": s.cwad,
            "LWAD": max(0.0, s.llwad + s.llrswad),
            "SWAD": max(0.0, s.stwad + s.strswad + s.lshwad + s.lshrswad),
            "HWAD": s.gwad,
            "HIAD": s.hiad,
            "CHWAD": max(0.0, s.chwad + s.chrswad),
            "EWAD": s.ewad,
            "RSWAD": s.rswad,
            "SNWPD": s.dwad,
            "SNWLD": s.senwal[0],
            "SNWSD": s.senwas,
            "RS%D": s.rscd * 100.0,
            "H#AD": s.grnumad,
            "HWUD": s.gwud,
            "T#AD": s.tnumad,
            "SLAD": slaout,
            "RDPD": s.rtdep / 100.0,
            "PTFD": s.ptf,
            "SWXD": s.h2oa,
            "WAVRD": min(99.9, s.wavr),
            "WUPRD": min(15.0, s.wupr),
            "WFTD": 1.0 - s.wft,
            "WFPD": 1.0 - s.wfp,
            "WFGD": 1.0 - s.wfg,
            "NFTD": 1.0 - s.nft,
            "NFPD": 1.0 - s.nfp,
            "NFGD": 1.0 - s.nfg,
            "NUPRD": min(2.0, s.nupr),
            "TFPD": 1.0 - s.tfp,
            "TFGD": 1.0 - s.tfg,
            "VRNFD": 1.0 - s.vf,
            "DYLFD": 1.0 - s.df,
        }

    def daily_output_n(self) -> dict[str, float]:
        """Return today's values of the variables DSSAT writes to ``PlantN.OUT``.

        The keys are DSSAT's output codes. Call it after `integrate`.
        """
        s = self.state
        year, doy = divmod(s.yeardoy, 1000)
        return {
            "YEAR": year,
            "DOY": doy,
            "DAS": s.das,
            "DAP": s.dap,
            "TMEAN": s.tmean,
            "GSTD": s.zstage,
            "NUAC": s.nuad,
            "TNAD": s.tnad,
            "SDNAD": s.sdnad,
            "RNAD": s.rnad,
            "CNAD": s.cnad,
            "LNAD": s.llnad,
            "SNAD": s.snad,
            "HNAD": s.gnad,
            "HIND": s.hind,
            "RSNAD": s.rsnad,
            "SNNPD": s.dnad,
            "SNN0D": s.sennal[0],
            "SNN1D": s.sennas,
            "RN%D": s.ranc * 100.0,
            "LN%D": s.lanc * 100.0,
            "SN%D": s.sanc * 100.0,
            "HN%D": s.grainanc * 100.0,
            "SDN%D": s.sdnc * 100.0,
            "VN%D": s.vanc * 100.0,
            "LN%RD": s.lcnf,
            "SN%RD": s.scnf,
            "RN%RD": s.rcnf,
            "VCN%": s.vcnc * 100.0,
            "VMN%": s.vmnc * 100.0,
            "NUPRD": min(2.0, s.nupr),
            "NDEMD": s.andem,
        }

    def summary(self, totir: float = 0.0) -> Summary:
        """Return the end-of-season results. Call it on the day the crop is harvested.

        ``totir`` is the irrigation applied during the season, mm.
        """
        s = self.state

        def date(yeardoy: int) -> int:
            return yeardoy if 0 < yeardoy < NOT_REACHED else -99

        def days_after_planting(yeardoy: int) -> int:
            if date(yeardoy) < 0:
                return -99
            return cstimdif(s.yearplt, yeardoy)

        vwam = s.vwad
        cwam = s.cwad
        gwam = s.gwad

        # Productivity of the resources: dry matter and yield per unit of rain,
        # evapotranspiration, transpiration, irrigation, N applied and N taken up.
        def per(resource: float) -> tuple[float, float]:
            if resource > 1.0e-3:
                return cwam / resource, gwam / resource
            return -99.0, -99.0

        dmp_rain, grp_rain = per(s.raincp[0])
        dmp_et, grp_et = per(s.etc[0])
        dmp_ep, grp_ep = per(s.epc[0])
        dmp_irr, grp_irr = per(totir)
        dmp_napp, grp_napp = per(s.amtnit) if s.iswnit != "N" else (-99.0, -99.0)
        dmp_nupt, grp_nupt = per(s.nuad) if s.iswnit != "N" else (-99.0, -99.0)
        return Summary(
            {
                "DMPPM": dmp_rain,
                "DMPEM": dmp_et,
                "DMPTM": dmp_ep,
                "DMPIM": dmp_irr,
                "DPNAM": dmp_napp,
                "DPNUM": dmp_nupt,
                "YPPM": grp_rain,
                "YPEM": grp_et,
                "YPTM": grp_ep,
                "YPIM": grp_irr,
                "YPNAM": grp_napp,
                "YPNUM": grp_nupt,
                "PDAT": date(s.yearplt),
                "EDAT": date(s.stgdoy[9]),
                "ADAT": date(s.adat),
                "MDAT": date(s.stgdoy[5]),
                "HDAT": date(s.stgdoy[11]),
                "EDAP": days_after_planting(s.stgdoy[9]),
                "ADAP": days_after_planting(s.adat),
                "MDAP": days_after_planting(s.stgdoy[5]),
                "CWAM": s.cwad,
                "HWAM": s.gwad,
                "HWAH": s.gwad * s.hpc / 100.0,
                "BWAH": vwam * s.hbpc / 100.0,
                "PWAM": s.gwad + s.chwad,
                "HWUM": s.gwud,
                "H#AM": s.grnumad,
                "H#UM": s.grnumad / s.tnumad if s.tnumad > 0.0 else -99.0,
                "T#AM": s.tnumad,
                "LAIX": s.laix,
                "HIAM": s.hiad,
                "RWAM": s.rwad,
                "L#SM": s.lnumsd,
                "NUCM": s.nuad,
                "CNAM": s.cnad,
                "GNAM": s.gnad,
            }
        )
