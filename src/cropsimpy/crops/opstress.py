"""Environment and stress of the crop in each phase, and resource productivity (``OPSTRESS``).

The crop models of the CERES and CROPGRO families report, at the end of the season, the mean
weather, the water used and the mean stresses between planting and harvest and in each
development phase, and the dry matter and the yield produced per unit of rain,
evapotranspiration, transpiration, irrigation and nitrogen. (The CROPSIM models, CSCER among
them, compute these themselves.) The values from planting to harvest (phase 0) go to
``Summary.OUT``; all the phases go to ``EnvSum.OUT`` and to the tables of ``OVERVIEW.OUT``
("Environmental and stress factors", "Resource productivity").

The crop model tells, every day, which phases are active and its stresses (`PlantStres`, the
``PlStresType`` of DSSAT); the weather and the water use come from the other modules.

Fortran source: ``Utilities/OPSTRESS.for`` (``OPSTRESS``), with ``EnvSumDat`` of
``Utilities/OPSUM.for``.
"""

from dataclasses import dataclass, field

from cropsimpy.core.fortran import f_fmt, fit, i_fmt, nint
from cropsimpy.core.fortran import single as sgl
from cropsimpy.core.messages import current_control

MAXSTAG = 5  # Most development phases reported (MaxStag of ModuleDefs)


@dataclass
class PlantStres:
    """What a crop model tells ``OPSTRESS`` every day (``PlStresType``)."""

    nstages: int = 0  # Development phases reported
    stage_name: list[str] = field(default_factory=lambda: [" " * 23] * (MAXSTAG + 1))  # 0: season
    active: list[bool] = field(
        default_factory=lambda: [False] * (MAXSTAG + 1)
    )  # Phase active today
    w_grow: float = 1.0  # Water stress factor of expansion (1: none)
    w_phot: float = 1.0  # Water stress factor of photosynthesis
    n_grow: float = 1.0  # Nitrogen stress factor of expansion
    n_phot: float = 1.0  # Nitrogen stress factor of photosynthesis
    p_grow: float = 1.0  # Phosphorus stress factor of expansion
    p_phot: float = 1.0  # Phosphorus stress factor of photosynthesis


def _zeros() -> list[float]:
    return [0.0] * (MAXSTAG + 1)


class OpStress:
    """Sums of the daily weather, water use and stresses of each phase of the crop.

    ``phases`` asks for every phase and for the values that only ``EnvSum.OUT`` and
    ``OVERVIEW.OUT`` report; without it only the season (phase 0) is summed, as much as
    ``Summary.OUT`` needs.
    """

    def __init__(self, phases: bool = True) -> None:
        self.phases = phases
        self.lines: list[str] = []  # What OPSTRESS writes to OVERVIEW.OUT at the end
        self.env: dict = {}  # The values that OPSUM writes to EnvSum.OUT (ESData)
        self.env_sent = False  # Whether OPSTRESS sent them (EnvSumDat)
        # The weather of a day that ended in WEATHR, which did not give it to OPSTRESS: that of
        # the last day it gave, maybe of an earlier season (`Weathr.last_weather`)
        self.weather: tuple[float, float, float, float, float, float] | None = None
        self.seasinit()

    def seasinit(self, plantstres: PlantStres | None = None, ideto: str = "N") -> None:
        """Start the season (``SEASINIT``): the phases of the crop model and empty sums."""
        self.ideto_save = ideto
        if plantstres is not None:
            self.sttot = plantstres.nstages
            self.stag = list(plantstres.stage_name)
        else:
            self.sttot = 0
            self.stag = [" " * 23] * (MAXSTAG + 1)
        self.tmaxr = _zeros()
        self.tminr = _zeros()
        self.tmeanr = _zeros()
        self.rainr = _zeros()
        self.daylr = _zeros()
        self.radr = _zeros()
        self.co2r = _zeros()
        self.cetr = _zeros()
        self.cepr = _zeros()
        self.ceor = _zeros()
        self.cevapr = _zeros()
        self.w_growr = _zeros()
        self.w_photr = _zeros()
        self.n_growr = _zeros()
        self.n_photr = _zeros()
        self.p_growr = _zeros()
        self.p_photr = _zeros()
        self.nnr = [0] * (MAXSTAG + 1)
        self.ndays_rain = [0] * (MAXSTAG + 1)
        self.ndays_lt0 = [0] * (MAXSTAG + 1)
        self.ndays_lt2 = [0] * (MAXSTAG + 1)
        self.ndays_gt30 = [0] * (MAXSTAG + 1)
        self.ndays_gt32 = [0] * (MAXSTAG + 1)
        self.ndays_gt34 = [0] * (MAXSTAG + 1)
        self.lines = []
        # EnvSumDat is not called when the season has no day in the field: ESData keeps the
        # values of OPSUM's SEASINIT.
        self.env = missing_env()
        self.env_sent = False

    def output(
        self,
        plantstres: PlantStres,
        tmax: float,
        tmin: float,
        rain: float,
        dayl: float,
        srad: float,
        co2: float,
        et: float,
        ep: float,
        eo: float,
        evap: float,
    ) -> None:
        """Add today's values to the active phases (the ``OUTPUT`` phase).

        The sums are kept in single precision, as DSSAT keeps them: a mean that falls on a
        tie of the decimal printed (23.95 for one decimal) prints as DSSAT prints it.
        """
        if not plantstres.active[0] and not (self.phases and any(plantstres.active)):
            return
        if self.weather is not None:
            tmax, tmin, rain, dayl, srad, co2 = self.weather
        tmax, tmin, rain, dayl, srad = sgl(tmax), sgl(tmin), sgl(rain), sgl(dayl), sgl(srad)
        co2, et, ep, eo, evap = sgl(co2), sgl(et), sgl(ep), sgl(eo), sgl(evap)
        w_grow = plantstres.w_grow
        w_phot = plantstres.w_phot
        n_grow = plantstres.n_grow
        n_phot = plantstres.n_phot
        p_grow = plantstres.p_grow
        p_phot = plantstres.p_phot
        last = plantstres.nstages if self.phases else 0
        for i in range(last + 1):
            if not plantstres.active[i]:
                continue
            self.nnr[i] = self.nnr[i] + 1
            self.tmaxr[i] = sgl(self.tmaxr[i] + tmax)
            self.tminr[i] = sgl(self.tminr[i] + tmin)
            self.rainr[i] = sgl(self.rainr[i] + rain)
            self.daylr[i] = sgl(self.daylr[i] + dayl)
            self.radr[i] = sgl(self.radr[i] + srad)
            self.co2r[i] = sgl(self.co2r[i] + co2)
            self.cetr[i] = sgl(self.cetr[i] + et)
            self.cepr[i] = sgl(self.cepr[i] + ep)
            self.cevapr[i] = sgl(self.cevapr[i] + evap)
            if not self.phases:
                continue
            self.tmeanr[i] = sgl(self.tmeanr[i] + sgl(sgl(tmax + tmin) / 2.0))
            self.ceor[i] = sgl(self.ceor[i] + eo)
            self.w_growr[i] = sgl(self.w_growr[i] + w_grow)
            self.w_photr[i] = sgl(self.w_photr[i] + w_phot)
            self.n_growr[i] = sgl(self.n_growr[i] + n_grow)
            self.n_photr[i] = sgl(self.n_photr[i] + n_phot)
            self.p_growr[i] = sgl(self.p_growr[i] + p_grow)
            self.p_photr[i] = sgl(self.p_photr[i] + p_phot)
            if rain > 0.0:
                self.ndays_rain[i] = self.ndays_rain[i] + 1
            if tmin < 0.0:
                self.ndays_lt0[i] = self.ndays_lt0[i] + 1
            if tmin < 2.0:
                self.ndays_lt2[i] = self.ndays_lt2[i] + 1
            if tmax > 30.0:
                self.ndays_gt30[i] = self.ndays_gt30[i] + 1
            if tmax > 32.0:
                self.ndays_gt32[i] = self.ndays_gt32[i] + 1
            if tmax > 34.0:
                self.ndays_gt34[i] = self.ndays_gt34[i] + 1

    def seasend(
        self,
        yield_: float,
        biomas: float,
        totir: float,
        cep: float,
        cumnit: float,
        nucm: float,
        iswnit: str,
        iswwat: str = "Y",
        crop: str = "",
        errcode: int = 0,
    ) -> dict[str, float]:
        """Return the values that go to ``Summary.OUT``, by column code (``SEASEND``).

        ``yield_`` and ``biomas`` are the yield and the dry matter of the tops (kg/ha),
        ``totir`` the irrigation applied (mm), ``cep`` the transpiration of the whole
        simulation (mm), ``cumnit`` the N applied (kg/ha) and ``nucm`` the N taken up by the
        crop (kg/ha), as OPSUM keeps it. The lines that OPSTRESS writes to ``OVERVIEW.OUT``
        are left in `lines`, and the values of ``EnvSum.OUT`` in `env`.
        """
        if errcode == 0:
            # CONTROL % ErrCode: a run that a module ended with an error code (ErrorCode)
            control = current_control()
            errcode = control.errcode if control is not None else 0
        missing = -99.0
        dmp_rain = grp_rain = dmp_et = grp_et = dmp_ep = grp_ep = missing
        dmp_irr = grp_irr = dmp_napp = grp_napp = dmp_nupt = grp_nupt = missing
        # The yield reaches OPSTRESS as a whole number of kg/ha (an INTEGER argument).
        yield_ = nint(yield_)
        nnr = self.nnr
        stag = self.stag
        lines = self.lines
        table = self.ideto_save == "Y" and self.sttot > 0 and errcode == 0
        if table:
            lines.extend(_TABLE_HEAD)

        for i in range(MAXSTAG + 1):
            if nnr[i] > 0:
                self.tmaxr[i] = sgl(self.tmaxr[i] / nnr[i])
                self.tminr[i] = sgl(self.tminr[i] / nnr[i])
                self.tmeanr[i] = sgl(self.tmeanr[i] / nnr[i])
                self.daylr[i] = sgl(self.daylr[i] / nnr[i])
                self.radr[i] = sgl(self.radr[i] / nnr[i])
                self.co2r[i] = sgl(self.co2r[i] / nnr[i])
                self.w_growr[i] = sgl(1.0 - sgl(self.w_growr[i] / nnr[i]))
                self.w_photr[i] = sgl(1.0 - sgl(self.w_photr[i] / nnr[i]))
                self.n_growr[i] = sgl(1.0 - sgl(self.n_growr[i] / nnr[i]))
                self.n_photr[i] = sgl(1.0 - min(1.0, sgl(self.n_photr[i] / nnr[i])))
                self.p_growr[i] = sgl(1.0 - sgl(self.p_growr[i] / nnr[i]))
                self.p_photr[i] = sgl(1.0 - sgl(self.p_photr[i] / nnr[i]))
            else:
                nnr[i] = -99
                self.tmaxr[i] = missing
                self.tminr[i] = missing
                self.tmeanr[i] = missing
                self.daylr[i] = missing
                self.radr[i] = missing
                self.co2r[i] = missing
                self.rainr[i] = missing
                self.cetr[i] = missing
                self.cevapr[i] = missing
                self.cepr[i] = missing
                self.ceor[i] = missing
            if i == 0 or nnr[i] <= 0:
                continue
            if table:
                lines.append(self._phase_line(i))

        if table:
            lines.append("   ")
            lines.append(self._phase_line(0))
            lines.append("-" * 160)

        # Resource productivity
        if errcode == 0 and nnr[0] > 0:
            if crop != "FA":
                # OPSTRESS stores every ratio in REAL before it prints it: a ratio such as
                # 76.55 can straddle the tie of its last printed digit.
                if self.rainr[0] > 1.0e-3:
                    dmp_rain = sgl(sgl(biomas) / sgl(self.rainr[0]))
                    grp_rain = sgl(sgl(yield_) / sgl(self.rainr[0]))
                if totir > 1.0e-3:
                    dmp_irr = sgl(sgl(biomas) / sgl(totir))
                    grp_irr = sgl(sgl(yield_) / sgl(totir))
                if self.cetr[0] > 1.0e-3:
                    dmp_et = sgl(sgl(biomas) / sgl(self.cetr[0]))
                    grp_et = sgl(sgl(yield_) / sgl(self.cetr[0]))
                # The transpiration is that of the whole simulation, not from planting.
                self.cepr[0] = cep
                if self.cepr[0] > 1.0e-3:
                    dmp_ep = sgl(sgl(biomas) / sgl(self.cepr[0]))
                    grp_ep = sgl(sgl(yield_) / sgl(self.cepr[0]))
                # OPSTRESS also sends the environment of the season (NDCH, TMINA...) to
                # SUMVALS, which ignores them: OPSUM takes them from EnvSumDat (ESData).

            if self.ideto_save == "Y" and iswwat == "Y":
                lines.extend(
                    _productivity(
                        nnr[0],
                        [
                            (self.rainr[0], dmp_rain, grp_rain, "rain", "Precipitation"),
                            (self.cetr[0], dmp_et, grp_et, "ET", "Evapotranspiration"),
                            (self.cepr[0], dmp_ep, grp_ep, "EP", "Transpiration"),
                        ],
                    )
                )
                if totir > 1.0e-3:
                    lines.extend(_irrigation(totir, dmp_irr, grp_irr))

            if iswnit == "Y":
                if cumnit > 1.0e-3:
                    dmp_napp = sgl(sgl(biomas) / sgl(cumnit))
                    grp_napp = sgl(yield_ / sgl(cumnit))
                    if self.ideto_save == "Y":
                        lines.extend(
                            [
                                "",
                                (
                                    f"{' N applied during growing season':41s}{f_fmt(cumnit, 7, 0)}"
                                    " kg[N applied]/ha"
                                ),
                                (
                                    f"{'   Dry Matter Productivity':41s}{f_fmt(dmp_napp, 7, 1)}"
                                    " kg[DM]/kg[N applied]"
                                ),
                                (
                                    f"{'   Yield Productivity':41s}{f_fmt(grp_napp, 7, 1)}"
                                    " kg[yield]/kg[N applied]"
                                ),
                            ]
                        )
                # OPSUM keeps the N uptake as a whole number of kg/ha.
                nucm = nint(nucm)
                if nucm > 1.0e-3:
                    # OPSTRESS stores both ratios in REAL before PrintText
                    # uses F9.1. A ratio such as 3414 / 120 can straddle a tie.
                    dmp_nupt = sgl(sgl(biomas) / float(nucm))
                    grp_nupt = sgl(yield_ / float(nucm))
                    if self.ideto_save == "Y":
                        lines.extend(
                            [
                                "",
                                (
                                    f"{' N uptake during growing season':41s}{i_fmt(nucm, 7)}"
                                    " kg[N uptake]/ha"
                                ),
                                (
                                    f"{'   Dry Matter Productivity':41s}{f_fmt(dmp_nupt, 7, 1)}"
                                    " kg[DM]/kg[N uptake]"
                                ),
                                (
                                    f"{'   Yield Productivity':41s}{f_fmt(grp_nupt, 7, 1)}"
                                    " kg[yield]/kg[N uptake]"
                                ),
                            ]
                        )

            # EnvSumDat: the values of every phase, for EnvSum.OUT
            self.env = {
                "phasecount": self.sttot,
                "phasename": list(stag),
                "ndch": list(nnr),
                "co2a": list(self.co2r),
                "dayla": list(self.daylr),
                "tmaxa": list(self.tmaxr),
                "tmina": list(self.tminr),
                "tavga": list(self.tmeanr),
                "srada": list(self.radr),
                "prcp": list(self.rainr),
                "etcp": list(self.cetr),
                "escp": list(self.cevapr),
                "epcp": list(self.cepr),
                "petp": list(self.ceor),
                "wsga": list(self.w_growr),
                "nsta": list(self.n_growr),
            }
            self.env_sent = True

        if errcode > 0:
            # SUMVALS: the values of a run that ended abnormally are meaningless.
            dmp_rain = grp_rain = dmp_et = grp_et = dmp_ep = grp_ep = missing
            dmp_irr = grp_irr = dmp_napp = grp_napp = dmp_nupt = grp_nupt = missing

        # Summary.OUT shows -99 for a value that is not positive (``PrintText`` of ``OPSUM``),
        # but for the mean temperatures. OPSUM takes the environment of the season from
        # EnvSumDat (ESData), not from these values.
        def shown(value: float) -> float:
            return value if value > 0.0 else missing

        env = self.env
        # The values as SUMVALS sends them, which summary.csv writes (cropsimpy.io.csvout)
        self.productivity = {
            "DMPPM": dmp_rain, "YPPM": grp_rain, "DMPEM": dmp_et, "YPEM": grp_et,
            "DMPTM": dmp_ep, "YPTM": grp_ep, "DMPIM": dmp_irr, "YPIM": grp_irr,
            "DPNAM": dmp_napp, "YPNAM": grp_napp, "DPNUM": dmp_nupt, "YPNUM": grp_nupt,
        }  # fmt: skip
        return {
            "DMPPM": shown(dmp_rain),
            "YPPM": shown(grp_rain),
            "DMPEM": shown(dmp_et),
            "YPEM": shown(grp_et),
            "DMPTM": shown(dmp_ep),
            "YPTM": shown(grp_ep),
            "DMPIM": shown(dmp_irr),
            "YPIM": shown(grp_irr),
            "DPNAM": shown(dmp_napp),
            "YPNAM": shown(grp_napp),
            "DPNUM": shown(dmp_nupt),
            "YPNUM": shown(grp_nupt),
            "NDCH": env["ndch"][0],
            "TMINA": env["tmina"][0],
            "TMAXA": env["tmaxa"][0],
            "SRADA": shown(env["srada"][0]),
            "DAYLA": shown(env["dayla"][0]),
            "CO2A": shown(env["co2a"][0]),
            "PRCP": shown(env["prcp"][0]),
            "ETCP": shown(env["etcp"][0]),
            "ESCP": shown(env["escp"][0]),
            "EPCP": shown(env["epcp"][0]),
        }

    def _phase_line(self, i: int) -> str:
        """Return the line of a phase in the table of ``OVERVIEW.OUT`` (formats 600 and 610)."""
        text = " " + fit(self.stag[i], 23) + i_fmt(self.nnr[i], 5)
        for value in (self.tmaxr[i], self.tminr[i], self.tmeanr[i], self.radr[i]):
            text = text + f_fmt(value, 6, 1)
        text = text + f_fmt(self.daylr[i], 7, 2) + f_fmt(self.co2r[i], 7, 1)
        if self.rainr[i] < 1000.0:
            for value in (self.rainr[i], self.cetr[i], self.ceor[i]):
                text = text + f_fmt(value, 7, 1)
        else:
            for value in (self.rainr[i], self.cetr[i], self.ceor[i]):
                text = text + i_fmt(nint(value), 7)
        for count in (
            self.ndays_lt0[i],
            self.ndays_lt2[i],
            self.ndays_gt30[i],
            self.ndays_gt32[i],
            self.ndays_gt34[i],
            self.ndays_rain[i],
        ):
            text = text + i_fmt(count, 5)
        for value in (
            self.w_photr[i],
            self.w_growr[i],
            self.n_photr[i],
            self.n_growr[i],
            self.p_photr[i],
            self.p_growr[i],
        ):
            text = text + f_fmt(value, 7, 3)
        return text


def missing_env(value: int = -99) -> dict:
    """Return the values of ``EnvSum.OUT`` that OPSUM's SEASINIT gives (``ESData``).

    With ``value`` 0, those that ``ESData`` has before any SEASINIT: zero bytes, also in the
    names of the phases (which only ``EnvSum.csv`` shows for a run without phases).
    """
    missing = [float(value)] * (MAXSTAG + 1)
    return {
        "phasecount": value,
        "phasename": ["" if value else "\0" * 23] * (MAXSTAG + 1),
        "ndch": [value] * (MAXSTAG + 1),
        **{
            name: list(missing)
            for name in (
                [
                    "co2a",
                    "dayla",
                    "tmaxa",
                    "tmina",
                    "tavga",
                    "srada",
                    "prcp",
                    "etcp",
                    "escp",
                    "epcp",
                    "petp",
                    "wsga",
                    "nsta",
                ]
            )
        },
    }


# The head of the table of OVERVIEW.OUT (format 500 of OPSTRESS)
_TABLE_HEAD = [
    "",
    "",
    "*ENVIRONMENTAL AND STRESS FACTORS",
    "",
    " |-----Development Phase------|"
    + "-" * 38
    + "Environment"
    + "-" * 38
    + "|"
    + "-" * 17
    + "Stress"
    + "-" * 17
    + "|",
    " " * 30
    + "|"
    + "-" * 15
    + "Average"
    + "-" * 14
    + "|-----Cumulative-----|--------Count of days--------|"
    + " " * 10
    + "(0=Min, 1=Max Stress)"
    + " " * 9
    + "|",
    " " * 25
    + "Time  Temp  Temp  Temp Solar Photop"
    + " " * 16
    + "Evapo    Pot TMIN TMIN TMAX TMAX TMAX RAIN|----Water----|---Nitrogen--|-Phosphorus-|",
    " " * 25
    + "Span   Max   Min  Mean   Rad  [day]    CO2   Rain  Trans "
    + "    ET   <    <    >    >    >    >   Photo         Photo      "
    + "   Photo",
    " " * 25
    + "days     C     C     C MJ/m2     hr    ppm     mm     mm "
    + "   mm   0 C  2 C 30 C 32 C 34 C  0mm  synth Growth  synth "
    + "Growth  synth Growth",
    "-" * 160,
]


def _tab(text: str, column: int) -> str:
    """Move to a column (1-based) of a line, as the ``T`` edit descriptor does on output."""
    if len(text) >= column - 1:
        return text[: column - 1]
    return text.ljust(column - 1)


def _resource(name: str, amount: float, unit: str, dmp: float, grp: float) -> list[str]:
    """Return the three lines of a resource (formats 1200 and 1210 of OPSTRESS)."""
    first = _tab(name, 42) + f_fmt(amount, 7, 1) + f" mm[{unit}]"
    second = _tab("   Dry Matter Productivity", 42) + f_fmt(sgl(dmp * sgl(0.1)), 7, 2)
    second = _tab(second + f" kg[DM]/m3[{unit}]", 75) + "=" + f_fmt(dmp, 7, 1)
    second = second + f" kg[DM]/ha per mm[{unit}]"
    third = _tab("   Yield Productivity", 42) + f_fmt(sgl(grp * sgl(0.1)), 7, 2)
    third = _tab(third + f" kg[grain yield]/m3[{unit}]", 75) + "=" + f_fmt(grp, 7, 1)
    third = third + f" kg[yield]/ha per mm[{unit}]"
    return [first, second, third]


def _productivity(days: int, resources: list[tuple[float, float, float, str, str]]) -> list[str]:
    """Return the lines of the water productivity (format 1200 of OPSTRESS)."""
    lines = ["", "", "*Resource Productivity", f" Growing season length:{i_fmt(days, 4)} days "]
    for amount, dmp, grp, unit, what in resources:
        lines.append("")
        lines.extend(_resource(f" {what} during growing season", amount, unit, dmp, grp))
    return lines


def _irrigation(totir: float, dmp: float, grp: float) -> list[str]:
    """Return the lines of the irrigation productivity (format 1210 of OPSTRESS)."""
    return ["", *_resource(" Irrigation during growing season", totir, "irrig", dmp, grp)]
