"""The seasonal nitrogen balance of the soil (DSSAT-CSM ``SoilNBalSum``).

At the end of the season DSSAT-CSM writes to ``SoilNBalSum.OUT`` the nitrogen of the soil when
the season started and when it ended, what was added to it and taken from it, and what is left
unexplained: the balance, which is zero if no nitrogen was created or lost by the model.

In a field with bunds the N of the flood water and of its algae counts with the inorganic N of
the end of the season, and the N lost with the water over the bunds is a loss (``RNRO``). The
balances of a flooded field are not zero in DSSAT-CSM: the N of the algae that die goes to the
organic matter of the top layer without being counted as an addition to it, and the inorganic
balance misses it.

Those two routines also write reports of their own: `SoilNiBal` the balance of the inorganic N
(``SoilNiBal.OUT``) and `SoilNoPoBal` that of the organic N (``SoilNoBal.OUT``). Each has, when
the verbosity of the outputs (``VBOSE``) is ``A`` or ``D``, a daily table of the state, of what
was added and removed and of the balance of the day and its sum, and at the end of the season
a report of the seasonal balance. DSSAT-CSM writes them with the nitrogen balance, the
nitrogen outputs (``NIOUT``) and a verbosity that is not ``0`` or ``N``.

Fortran source: ``Soil/SoilUtilities/SoilNBalSum.for`` (``SoilNBalSum``), with the terms that
``Soil/Inorganic_N/SoilNiBal.for`` (``SoilNiBal``) and ``Soil/SoilUtilities/SoilNoPoBal.for``
(``SoilNoPoBal``, its nitrogen part) pass to it, and the reports of those two routines.
"""

from collections.abc import Sequence

from cropsimpy.core.dates import incdat, yr_doy
from cropsimpy.core.fortran import NL, f_fmt, i_fmt, tab
from cropsimpy.core.precision import add, soil_kernel
from cropsimpy.core.precision import rounded as r32
from cropsimpy.soil.formats import report_text
from cropsimpy.soil.mulch import Mulch
from cropsimpy.soil.organic import SoilOrg
from cropsimpy.soil.soilni import SoilNi


def _initial_litter_n(
    soilorg: SoilOrg, mulch: Mulch, harvres_n: Sequence[float]
) -> tuple[float, float, float]:
    """Separate last crop's harvest N from the starting litter, as in SoilNoPoBal."""
    surface = roots = 0.0
    if harvres_n:
        # SoilOrg_init has already incorporated both fractions. HARVRES includes
        # the previous crop's last day of senescence, also for roots.
        surface = harvres_n[0]
        for layer in range(1, soilorg.soilprop.nlayr + 1):
            roots = r32(roots + harvres_n[layer])
    return r32(mulch.mulchn - surface), max(0.0, r32(soilorg.tlite - roots)), r32(surface + roots)


class SoilNBalSum:
    """The seasonal nitrogen balance: one method per phase."""

    def __init__(self) -> None:
        self.state_init: dict[str, float] = {}
        self.torgei = self.tallni = 0.0
        self.harvrese = 0.0
        self.litei = 0.0  # LITEi(0,N) of SoilNoPoBal, kept from run to run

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
            "NIAD": add(soilni.tno3, soilni.tnh4, soilni.turea, soilni.n2o.tngsoil),
        }

    def seasinit(self, soilorg: SoilOrg, soilni: SoilNi, mulch: Mulch) -> None:
        """Remember the nitrogen of the soil when the season starts."""
        self.state_init = self._state(soilorg, soilni, mulch)
        surface, litter, self.harvrese = _initial_litter_n(
            soilorg, mulch, soilorg.harvres_n if soilorg.carry else ()
        )
        # In the first season SoilNoPoBal counts surface N in its own balance
        # but passes an unset LITEi(0,N) to SoilNBalSum. Later in a rotation,
        # LITEi contains the previous litter, excluding the new harvest input. The first run
        # of another replication does not set it either: it has that of the run before.
        if soilorg.carry:
            self.litei = surface
        self.state_init["SN0D"] = self.litei
        self.state_init["LNTD"] = litter
        self.torgei = add(soilorg.tsome, litter, surface)
        self.tallni = self.state_init["NIAD"]
        self.state_init["NIAD"] = _initial_inorganic(soilni)

    def seasend(
        self,
        soilorg: SoilOrg,
        soilni: SoilNi,
        mulch: Mulch,
        amtfer: float,
        cumresn: float = 0.0,
        unreleasedn: float = 0.0,
        lastsenes: float = 0.0,
    ) -> dict[str, float]:
        """Return the values of the line of ``SoilNBalSum.OUT``.

        ``amtfer`` is the N applied as fertilizer, ``cumresn`` that of the residues and
        organic fertilizers applied and ``unreleasedn`` the N that slow-release fertilizers
        still hold, kg/ha. ``lastsenes`` is the N that the crop senesced on the last day
        (``SENESCE % ResE`` at the end of the season).
        """
        state = self._state(soilorg, soilni, mulch)
        torge = add(soilorg.tsome, soilorg.tlite, mulch.mulchn)
        initial, final = _organic_totals(
            self.torgei,
            torge,
            cumresn,
            soilorg.cumsenn,
            self.harvrese,
            soilni.cimmobn,
            soilni.cminern,
            lastsenes,
        )
        return self._summary(
            state,
            soilni,
            amtfer,
            unreleasedn,
            cumresn,
            soilorg.cumsenn,
            self.harvrese,
            soilni.cminern,
            soilni.cimmobn,
            r32(final - initial),
        )

    def _summary(
        self,
        state: dict[str, float],
        soilni: SoilNi,
        amtfer: float,
        unreleasedn: float,
        cumresn: float,
        cumsenn: float,
        harvresn: float,
        cumminer: float,
        cumimmob: float,
        organic_balance: float,
    ) -> dict[str, float]:
        """Combine organic and inorganic terms in SoilNBalSum's order of operations."""
        state_init = self.state_init
        initial, final, state["NIAD"], gas = _inorganic_totals(
            soilni, self.tallni, amtfer, unreleasedn
        )
        additions = {"HRNH": harvresn, "RESNC": cumresn, "NICM": amtfer, "SNNTC": cumsenn}
        sub = {
            "NLCM": soilni.cleach,  # Leached
            "TDFC": soilni.cntiledr,  # To tile drains
            "NUCM": soilni.cnuptake,  # Taken up by the crop
            "NGasC": gas,  # Ammonia, N2O, N2 and NO emitted
            "RNRO": soilni.floodchem.cumfnro,  # Runoff over bunds
        }

        # SUM(State) includes inorganic N. Subtract it only after accumulating
        # all six pools: at the scale of the humus stock this changes the last bit.
        bal_inorganic = add(
            state["NIAD"],
            -state_init["NIAD"],
            -add(amtfer, cumminer),
            add(*sub.values(), cumimmob),
        )
        bal_organic = add(
            add(*state.values(), -state["NIAD"]),
            -add(*state_init.values(), -state_init["NIAD"]),
            -add(harvresn, cumresn, cumsenn, cumimmob),
            cumminer,
        )
        return {
            **{f"{code}i": value for code, value in state_init.items()},
            **state,
            **additions,
            **sub,
            "NMNC": cumminer,
            "NIMC": cumimmob,
            "InNBal": bal_inorganic,
            "OrgNBal": bal_organic,
            # Bal(1)+Bal(2) comes from the two full seasonal reports, including
            # initial surface N and excluding the last day's plant senescence.
            "SNBAL": add(organic_balance, r32(final - initial)),
        }


def _initial_inorganic(soilni: SoilNi) -> float:
    """SoilNiBal's TOTSTATY includes surface water and algae before soil gases."""
    chem = soilni.floodchem
    return add(
        soilni.tno3, soilni.tnh4, soilni.turea, chem.algfix, chem.totfloodn, soilni.n2o.tngsoil
    )


def _inorganic_totals(
    soilni: SoilNi, tallni: float, amtfer: float, unreleasedn: float
) -> tuple[float, float, float, float]:
    """SoilNiBal's two totals, final stock and total gaseous losses."""
    n2o = soilni.n2o
    chem = soilni.floodchem
    tallni = add(tallni, amtfer, soilni.cminern)
    staten = add(soilni.tno3, soilni.tnh4, soilni.turea, n2o.tngsoil, unreleasedn)
    emitted = add(n2o.cn2o_emitted, n2o.cn2_emitted, n2o.cno_emitted)
    totaml = soilni.oxlayr.totaml
    talln = add(
        staten, soilni.cimmobn, soilni.cleach, soilni.cntiledr, soilni.cnuptake, totaml, emitted
    )
    if soilni.nbund > 0:
        talln = add(talln, chem.totfloodn, chem.algfix, chem.cumfnro)
        staten = add(staten, chem.totfloodn, chem.algfix)
    return tallni, talln, staten, add(totaml, emitted)


def _organic_totals(
    initial: float,
    final: float,
    residues: float,
    senesced: float,
    harvest: float,
    immobilized: float,
    mineralized: float,
    last_senesced: float,
) -> tuple[float, float]:
    """Accumulate both sides in REAL before subtracting, as in SoilNoPoBal."""
    return (
        add(initial, residues, senesced, immobilized, harvest, -last_senesced),
        add(final, mineralized),
    )


class SoilNiBal:
    """The report of the inorganic N balance (``SoilNiBal.OUT``): one method per phase.

    ``daily`` is true when DSSAT-CSM writes the daily table (``VBOSE``, ``IDETL``, is ``A``
    or ``D``).
    """

    def __init__(self, daily: bool) -> None:
        self.daily_table = daily
        self.daily: list[dict[str, float]] = []  # The daily table of SoilNiBal.OUT
        self.tno3i = self.tnh4i = self.tureai = 0.0  # State when the season starts, kg N/ha
        self.tngsoili = 0.0
        self.tallni = 0.0
        self.totfloodni = 0.0
        self.algfixi = 0.0
        # Cumulative values of yesterday
        self.amtfery = self.cminery = self.cimmoby = self.cleachy = 0.0
        self.tntiledry = self.cnuptakey = self.cumfnroy = self.totamly = 0.0
        self.n2oy = self.n2y = self.noy = 0.0
        self.cumbal = 0.0
        self.daybal = 0.0
        self.totstaty = 0.0

    def seasinit(self, soilni: SoilNi, yrdoy: int, das: int) -> None:
        """Start a season (``SEASINIT``), with the inorganic N as SoilNi has it then."""
        chem = soilni.floodchem
        tno3, tnh4, turea = soilni.tno3, soilni.tnh4, soilni.turea
        totfloodn, algfix = chem.totfloodn, chem.algfix
        # Initial value for extractable N summed across all soil layers.
        self.tno3i = tno3
        self.tnh4i = tnh4
        self.tureai = turea
        tngsoil = soilni.n2o.tngsoil
        self.tngsoili = tngsoil
        # Sum the initial value of all abiotic N pools (soil, air)
        self.tallni = add(self.tno3i, self.tnh4i, turea, self.tngsoili)
        self.totfloodni = totfloodn
        self.algfixi = algfix
        self.daily = []
        if self.daily_table:
            self.amtfery = 0.0
            self.cminery = 0.0
            self.cimmoby = 0.0
            self.cleachy = 0.0
            self.tntiledry = 0.0
            self.cnuptakey = 0.0
            self.cumfnroy = 0.0
            self.totamly = 0.0
            self.n2oy = 0.0
            self.n2y = 0.0
            self.noy = 0.0
            self.cumbal = 0.0
            self.daybal = 0.0
            # The initial conditions are dated the day before the season starts.
            year, doy = yr_doy(incdat(yrdoy, -1))
            record: dict[str, float] = {"YEAR": year, "DOY": doy, "DAS": 0}
            record.update(
                {
                    "NO3": tno3,
                    "NH4": tnh4,
                    "TUREA": turea,
                    "TNGAS": tngsoil,
                    "FLOODN": totfloodn,
                    "ALGFIX": algfix,
                }
            )
            for code in _NI_FLUXES:
                record[code] = 0.0
            self.daily.append(record)
        self.totstaty = _initial_inorganic(soilni)

    @soil_kernel
    def output(self, soilni: SoilNi, amtfer: float, unreleasedn: float, yrdoy: int, das: int):
        """Add today's line of the daily table (``OUTPUT``), when DSSAT-CSM writes one.

        ``amtfer`` is the fertilizer N applied since the start of the season and
        ``unreleasedn`` the N that slow-release fertilizers still hold, kg/ha.
        """
        if not self.daily_table:
            return
        chem = soilni.floodchem
        n2o = soilni.n2o
        totaml = soilni.oxlayr.totaml
        # Additions:
        amtfertoday = r32(amtfer - self.amtfery)
        minertoday = r32(soilni.cminern - self.cminery)
        # Subtractions:
        immobtoday = r32(soilni.cimmobn - self.cimmoby)
        lchtoday = r32(soilni.cleach - self.cleachy)
        ntiledrtoday = r32(soilni.cntiledr - self.tntiledry)
        cnuptaketoday = r32(soilni.cnuptake - self.cnuptakey)
        fnrotoday = r32(chem.cumfnro - self.cumfnroy)
        amltoday = r32(totaml - self.totamly)

        tngsoil = n2o.tngsoil
        n2otoday = r32(n2o.cn2o_emitted - self.n2oy)
        n2today = r32(n2o.cn2_emitted - self.n2y)
        notoday = r32(n2o.cno_emitted - self.noy)

        # SoilNiBal computes each subtotal separately in REAL. The stock
        # saved for tomorrow is the rounded total, not a sum in double.
        totstate = add(
            soilni.tno3,
            soilni.tnh4,
            soilni.turea,
            chem.algfix,
            chem.totfloodn,
            tngsoil,
            unreleasedn,
        )
        totadd = r32(amtfertoday + minertoday)
        totsub = add(
            immobtoday,
            lchtoday,
            cnuptaketoday,
            fnrotoday,
            amltoday,
            n2otoday,
            n2today,
            notoday,
            ntiledrtoday,
        )
        self.daybal = add(totstate, -self.totstaty, -totadd, totsub)
        self.cumbal = r32(self.cumbal + self.daybal)

        year, doy = yr_doy(yrdoy)
        self.daily.append(
            {
                "YEAR": year,
                "DOY": doy,
                "DAS": das,
                "NO3": soilni.tno3,
                "NH4": soilni.tnh4,
                "TUREA": soilni.turea,
                "TNGAS": tngsoil,
                "FLOODN": chem.totfloodn,
                "ALGFIX": chem.algfix,
                "UNFERT": unreleasedn,
                "AFERT": amtfertoday,
                "AMINER": minertoday,
                "RIMMOB": immobtoday,
                "RLCH": lchtoday,
                "RLTD": ntiledrtoday,
                "RNUP": cnuptaketoday,
                "RNRO": fnrotoday,
                "RAML": amltoday,
                "N2OED": n2otoday,
                "N2ED": n2today,
                "NOED": notoday,
                "DBAL": self.daybal,
                "CBAL": self.cumbal,
            }
        )
        # Save today's cumulative values for use tomorrow
        self.amtfery = amtfer
        self.cminery = soilni.cminern
        self.cimmoby = soilni.cimmobn
        self.cleachy = soilni.cleach
        self.tntiledry = soilni.cntiledr
        self.cnuptakey = soilni.cnuptake
        self.cumfnroy = chem.cumfnro
        self.totamly = totaml
        self.n2oy = n2o.cn2o_emitted
        self.n2y = n2o.cn2_emitted
        self.noy = n2o.cno_emitted
        self.totstaty = totstate

    def seasend(
        self, soilni: SoilNi, amtfer: float, unreleasedn: float, yrsim: int, yrdoy: int
    ) -> str:
        """Return the seasonal report of ``SoilNiBal.OUT`` (``SEASEND``)."""
        chem = soilni.floodchem
        n2o = soilni.n2o
        totaml = soilni.oxlayr.totaml
        yri, doyi = yr_doy(yrsim)
        yr, doy = yr_doy(yrdoy)
        tallni, talln, _, _ = _inorganic_totals(soilni, self.tallni, amtfer, unreleasedn)
        tngsoil = n2o.tngsoil
        cn2o_emitted = n2o.cn2o_emitted
        cn2_emitted = n2o.cn2_emitted
        cno_emitted = n2o.cno_emitted

        def both(label: str, initial: float, final: float) -> str:
            return tab(tab("!   " + label, 48) + f_fmt(initial, 10, 2), 68) + f_fmt(final, 10, 2)

        def initial_only(label: str, value: float) -> str:
            return tab("!   " + label, 48) + f_fmt(value, 10, 2)

        def final_only(label: str, value: float, decimals: int = 2) -> str:
            return tab("!   " + label, 68) + f_fmt(value, 10, decimals)

        lines = [
            "",
            "",
            tab(tab("!SOIL INORGANIC N BALANCE", 51) + "Initial", 73) + "Final",
            tab(tab("!", 50) + "Year/Doy", 70) + "Year/Doy",
            tab(tab("!", 49) + i_fmt(yri, 5) + "/" + i_fmt(doyi, 3, 3), 69)
            + i_fmt(yr, 5)
            + "/"
            + i_fmt(doy, 3, 3),
            tab("!", 49) + "(kg[N]/ha)          (kg[N]/ha)",
            "! Soil N state variables:",
            both("Soil NO3", self.tno3i, soilni.tno3),
            both("Soil NH4", self.tnh4i, soilni.tnh4),
            both("Soil Urea", self.tureai, soilni.turea),
            both("Soil N gases", self.tngsoili, tngsoil),
            final_only("Unreleased fert N", unreleasedn),
        ]
        if soilni.nbund > 0:
            lines += [
                both("Flood water N", self.totfloodni, chem.totfloodn),
                both("Algae N", self.algfixi, chem.algfix),
            ]
        lines += [
            "",
            "! N additions:",
            initial_only("Fertilizer N", amtfer),
            initial_only("Mineralized N", soilni.cminern),
            "",
            "! N subtractions:",
            final_only("N immobilized", soilni.cimmobn),
            final_only("N leached", soilni.cleach),
            final_only("N loss to tile drainage", soilni.cntiledr),
            final_only("N Uptake From Soil", soilni.cnuptake),
            final_only("NH3 loss", totaml),
            final_only("N2O loss", cn2o_emitted),
            final_only("N2 loss", cn2_emitted),
            final_only("NO loss", cno_emitted),
        ]
        if soilni.nbund > 0:
            lines.append(final_only("N in runoff over bund", chem.cumfnro))
        lines += ["", both("Total N balance", tallni, talln)]
        balance = add(talln, -tallni)
        lines.append(final_only("Balance", balance, 3))
        return report_text(lines)


# The columns of the daily table of SoilNiBal.OUT after the state: zero on the first line
_NI_FLUXES = (
    "UNFERT",
    "AFERT",
    "AMINER",
    "RIMMOB",
    "RLCH",
    "RLTD",
    "RNUP",
    "RNRO",
    "RAML",
    "N2OED",
    "N2ED",
    "NOED",
    "DBAL",
    "CBAL",
)


class SoilNoPoBal:
    """The report of the organic N balance (``SoilNoBal.OUT``): one method per phase.

    ``daily`` is true when DSSAT-CSM writes the daily table (``VBOSE``, ``IDETL``, is ``A``
    or ``D``). The phosphorus part of the routine (``SoilPoBal.OUT``) comes with the
    phosphorus model.
    """

    def __init__(self, daily: bool) -> None:
        self.daily_table = daily
        self.daily: list[dict[str, float]] = []  # The daily table of SoilNoBal.OUT
        self.harvrese = 0.0  # N of the harvest residues of the previous crop, kg/ha
        self.resleftei = 0.0  # N of the surface residues when the season starts
        self.tlitei = 0.0  # N of the fresh organic matter of the soil, then
        self.tsomei = 0.0  # N of the humus, then
        self.torgei = 0.0  # Organic N, then
        self.torgey = 0.0  # Organic N, yesterday
        self.cumresey = self.cumseney = self.seneyest = 0.0
        self.daybal = self.cumbal = 0.0
        self.cumminer = self.cumimmob = 0.0  # Mineralization and immobilization, kg/ha

    def seasinit(
        self,
        soilorg: SoilOrg,
        mulch: Mulch,
        yrdoy: int,
        das: int,
        carries_over: bool = False,
        harvres_n: Sequence[float] = (),
    ) -> None:
        """Start a season (``SEASINIT``).

        ``carries_over`` is true in a run of a sequence after its first, whose soil holds the
        harvest residues of the previous crop: their N, by layer (``harvres_n``, index 0 the
        surface), is then reported apart.
        """
        mulchn = mulch.mulchn
        self.resleftei, self.tlitei, self.harvrese = _initial_litter_n(
            soilorg, mulch, harvres_n if carries_over else ()
        )
        self.tsomei = soilorg.tsome
        # Sum all the surface and soil organic N pools.
        self.torgei = r32(r32(self.tsomei + self.tlitei) + self.resleftei)
        self.daily = []
        if self.daily_table:
            self.cumresey = 0.0
            self.cumseney = 0.0
            self.daybal = 0.0
            self.cumbal = 0.0
            self.seneyest = 0.0
            # The initial conditions are dated the day before the season starts.
            year, doy = yr_doy(incdat(yrdoy, -1))
            record: dict[str, float] = {"YEAR": year, "DOY": doy, "DAS": das}
            record.update({"HUMN": soilorg.tsome, "FON": soilorg.tlite, "RESN": mulchn})
            for code in ("ARESN", "ASENN", "AIMMOBN", "RMINERP", "DBAL", "CBAL"):
                record[code] = 0.0
            self.daily.append(record)
        self.torgey = r32(self.torgei + self.harvrese)
        self.cumminer = 0.0
        self.cumimmob = 0.0

    @soil_kernel
    def output(self, soilorg: SoilOrg, mulch: Mulch, cumrese: float, yrdoy: int, das: int):
        """Add today's mineralization and immobilization and today's line (``OUTPUT``).

        ``cumrese`` is the N of the residues and organic fertilizers applied since the start
        of the season, kg/ha.
        """
        nlayr = soilorg.soilprop.nlayr
        mnr, imm = soilorg.mnr, soilorg.imm
        tminer = mnr[0]
        timmob = imm[0]
        # The profile sum includes the surface value.
        for layer in range(1, nlayr + 1):
            tminer = r32(tminer + mnr[layer])
            timmob = r32(timmob + imm[layer])
        # Accumulate immobilization and mineralization over time.
        self.cumminer = r32(self.cumminer + tminer)
        self.cumimmob = r32(self.cumimmob + timmob)

        if self.daily_table:
            cumsene = soilorg.cumsenn
            # Compute daily rates from cumulative values
            resetoday = r32(cumrese - self.cumresey)
            senetoday = r32(cumsene - self.cumseney)
            # Total surface and soil organic N
            torge = r32(r32(soilorg.tsome + soilorg.tlite) + mulch.mulchn)
            # Additions to and removals from the field.
            addtoday = r32(r32(resetoday + self.seneyest) + timmob)
            subtoday = tminer
            self.daybal = r32(r32(r32(torge - self.torgey) - addtoday) + subtoday)
            self.cumbal = r32(self.cumbal + self.daybal)
            year, doy = yr_doy(yrdoy)
            self.daily.append(
                {
                    "YEAR": year,
                    "DOY": doy,
                    "DAS": das,
                    "HUMN": soilorg.tsome,
                    "FON": soilorg.tlite,
                    "RESN": mulch.mulchn,
                    "ARESN": resetoday,
                    "ASENN": senetoday,
                    "AIMMOBN": timmob,
                    "RMINERP": tminer,
                    "DBAL": self.daybal,
                    "CBAL": self.cumbal,
                }
            )
            # Save today's cumulative values for use tomorrow
            self.cumresey = cumrese
            self.cumseney = cumsene
            self.torgey = torge
            self.seneyest = senetoday

    def seasend(
        self,
        soilorg: SoilOrg,
        mulch: Mulch,
        cumrese: float,
        senesce_n: Sequence[float],
        yrsim: int,
        yrdoy: int,
    ) -> str:
        """Return the seasonal report of ``SoilNoBal.OUT`` (``SEASEND``).

        ``senesce_n`` is the N that the crop senesced on the last day, by layer (index 0 the
        surface): the soil has not taken it yet, and the balance takes it out of the
        additions.
        """
        mulchn = mulch.mulchn
        cumsene = soilorg.cumsenn
        # Sum all the surface and soil organic N pools.
        torge = r32(r32(soilorg.tsome + soilorg.tlite) + mulchn)
        # The N senesced on the last day is not in the soil yet.
        totlastsenes = 0.0
        for layer in range(NL + 1):
            totlastsenes = r32(totlastsenes + senesce_n[layer])
        tallei, talle = _organic_totals(
            self.torgei,
            torge,
            cumrese,
            cumsene,
            self.harvrese,
            self.cumimmob,
            self.cumminer,
            totlastsenes,
        )

        yr1, doy1 = yr_doy(yrsim)
        yr2, doy2 = yr_doy(yrdoy)

        def both(label: str, initial: float, final: float) -> str:
            return tab(tab("!   " + label, 48) + f_fmt(initial, 10, 2), 68) + f_fmt(final, 10, 2)

        def initial_only(label: str, value: float) -> str:
            return tab("!   " + label, 48) + f_fmt(value, 10, 2)

        def final_only(label: str, value: float, decimals: int = 2) -> str:
            return tab("!   " + label, 68) + f_fmt(value, 10, decimals)

        balancen = r32(talle - tallei)
        lines = [
            "",
            "",
            tab(tab("!", 42) + "INITIAL Year/Doy", 64) + "FINAL Year/Doy",
            tab(tab("!", 49) + i_fmt(yr1, 5) + "/" + i_fmt(doy1, 3, 3), 69)
            + i_fmt(yr2, 5)
            + "/"
            + i_fmt(doy2, 3, 3),
            tab("!SOIL N BALANCE", 49) + "-----------kg N/ha-----------",
            "",
            both("Soil Humus N", self.tsomei, soilorg.tsome),
            both("Soil Litter N", self.tlitei, soilorg.tlite),
            both("N in Surface Residue", self.resleftei, mulchn),
            "",
            "!   Added to / Removed from Soil:",
            initial_only("N in Harvest Residues from Previous Crop", self.harvrese),
            initial_only("N from Organic Applications", cumrese),
            initial_only("N from senesced plant matter", cumsene),
            initial_only("N immobilized", self.cumimmob),
            final_only("N mineralized", self.cumminer),
            "",
            both("Total N balance", tallei, talle),
            final_only("Balance", balancen, 3),
        ]
        return report_text(lines)


class SoilPoBal:
    """The report of the organic P balance of the CERES model (``SoilPoBal.OUT``).

    The phosphorus part of ``SoilNoPoBal``, which DSSAT-CSM writes with the phosphorus model
    (and the N balance, ``N_ELEMS`` 2), the outputs of the minerals (``MIOUT``) and a verbosity
    that is not ``0`` or ``N``; ``daily`` is true when it writes the daily table (``VBOSE``
    ``A`` or ``D``). Its terms are those of the N report, for the P of the humus, of the fresh
    organic matter and of the surface residues.
    """

    def __init__(self, daily: bool) -> None:
        self.daily_table = daily
        self.daily: list[dict[str, float]] = []  # The daily table of SoilPoBal.OUT
        self.harvrese = 0.0  # P of the harvest residues of the previous crop, kg/ha
        self.resleftei = 0.0  # P of the surface residues when the season starts
        self.tlitei = 0.0  # P of the fresh organic matter of the soil, then
        self.tsomei = 0.0  # P of the humus, then
        self.torgei = 0.0  # Organic P, then
        self.torgey = 0.0  # Organic P, yesterday
        self.cumresey = self.cumseney = self.seneyest = 0.0
        self.daybal = self.cumbal = 0.0
        self.cumminer = self.cumimmob = 0.0  # Mineralization and immobilization, kg/ha

    def seasinit(
        self,
        soilorg: SoilOrg,
        mulch: Mulch,
        yrdoy: int,
        das: int,
        carries_over: bool = False,
        harvres_p: Sequence[float] = (),
    ) -> None:
        """Start a season (``SEASINIT``); ``harvres_p`` as ``harvres_n`` of `SoilNoPoBal`."""
        nlayr = soilorg.soilprop.nlayr
        mulchp = mulch.mulchp
        if carries_over:
            hresesurf = harvres_p[0]
            hresesoil = 0.0
            for layer in range(1, nlayr + 1):
                hresesoil = r32(hresesoil + harvres_p[layer])
            self.harvrese = r32(hresesurf + hresesoil)
        else:
            hresesurf = 0.0
            hresesoil = 0.0
            self.harvrese = 0.0
        self.resleftei = r32(mulchp - hresesurf)
        self.tlitei = max(0.0, r32(soilorg.tlite_p - hresesoil))
        self.tsomei = soilorg.tsome_p
        self.torgei = r32(r32(self.tsomei + self.tlitei) + self.resleftei)
        self.daily = []
        if self.daily_table:
            self.cumresey = 0.0
            self.cumseney = 0.0
            self.daybal = 0.0
            self.cumbal = 0.0
            self.seneyest = 0.0
            # The initial conditions are dated the day before the season starts.
            year, doy = yr_doy(incdat(yrdoy, -1))
            record: dict[str, float] = {"YEAR": year, "DOY": doy, "DAS": das}
            record.update({"HUMP": soilorg.tsome_p, "FOP": soilorg.tlite_p, "RESP": mulchp})
            for code in ("ARESP", "ASENP", "AIMMOBP", "RMINERP", "DBAL", "CBAL"):
                record[code] = 0.0
            self.daily.append(record)
        self.torgey = r32(self.torgei + self.harvrese)
        self.cumminer = 0.0
        self.cumimmob = 0.0

    def output(
        self, soilorg: SoilOrg, mulch: Mulch, cumrese: float, cumsene: float, yrdoy: int, das: int
    ) -> None:
        """Add today's mineralization and immobilization and today's line (``OUTPUT``).

        ``cumrese`` is the P of the residues and organic fertilizers applied since the start
        of the season and ``cumsene`` that of the senesced matter (``SENESCE % CumResE(P)``),
        kg/ha.
        """
        nlayr = soilorg.soilprop.nlayr
        mnr, imm = soilorg.mnr_p, soilorg.imm_p
        tminer = mnr[0]
        timmob = imm[0]
        for layer in range(1, nlayr + 1):
            tminer = r32(tminer + mnr[layer])
            timmob = r32(timmob + imm[layer])
        self.cumminer = r32(self.cumminer + tminer)
        self.cumimmob = r32(self.cumimmob + timmob)
        if self.daily_table:
            resetoday = r32(cumrese - self.cumresey)
            senetoday = r32(cumsene - self.cumseney)
            torge = r32(r32(soilorg.tsome_p + soilorg.tlite_p) + mulch.mulchp)
            addtoday = r32(r32(resetoday + self.seneyest) + timmob)
            subtoday = tminer
            self.daybal = r32(r32(r32(torge - self.torgey) - addtoday) + subtoday)
            self.cumbal = r32(self.cumbal + self.daybal)
            year, doy = yr_doy(yrdoy)
            self.daily.append(
                {
                    "YEAR": year,
                    "DOY": doy,
                    "DAS": das,
                    "HUMP": soilorg.tsome_p,
                    "FOP": soilorg.tlite_p,
                    "RESP": mulch.mulchp,
                    "ARESP": resetoday,
                    "ASENP": senetoday,
                    "AIMMOBP": timmob,
                    "RMINERP": tminer,
                    "DBAL": self.daybal,
                    "CBAL": self.cumbal,
                }
            )
            self.cumresey = cumrese
            self.cumseney = cumsene
            self.torgey = torge
            self.seneyest = senetoday

    def seasend(
        self,
        soilorg: SoilOrg,
        mulch: Mulch,
        cumrese: float,
        cumsene: float,
        senesce_p: Sequence[float],
        yrsim: int,
        yrdoy: int,
    ) -> str:
        """Return the seasonal report of ``SoilPoBal.OUT`` (``SEASEND``).

        ``senesce_p`` is the P that the crop senesced on the last day, by layer (index 0 the
        surface), which the balance takes out of the additions.
        """
        mulchp = mulch.mulchp
        torge = r32(r32(soilorg.tsome_p + soilorg.tlite_p) + mulchp)
        tallei = add(self.torgei, cumrese, cumsene, self.cumimmob, self.harvrese)
        totlastsenes = 0.0
        for layer in range(NL + 1):
            totlastsenes = r32(totlastsenes + senesce_p[layer])
        tallei = r32(tallei - totlastsenes)
        talle = r32(torge + self.cumminer)

        yr1, doy1 = yr_doy(yrsim)
        yr2, doy2 = yr_doy(yrdoy)

        def both(label: str, initial: float, final: float) -> str:
            return tab(tab("!   " + label, 48) + f_fmt(initial, 10, 2), 68) + f_fmt(final, 10, 2)

        def initial_only(label: str, value: float) -> str:
            return tab("!   " + label, 48) + f_fmt(value, 10, 2)

        def final_only(label: str, value: float, decimals: int = 2) -> str:
            return tab("!   " + label, 68) + f_fmt(value, 10, decimals)

        lines = [
            "",
            "",
            tab(tab("!", 42) + "INITIAL Year/Doy", 64) + "FINAL Year/Doy",
            tab(tab("!", 49) + i_fmt(yr1, 5) + "/" + i_fmt(doy1, 3, 3), 69)
            + i_fmt(yr2, 5)
            + "/"
            + i_fmt(doy2, 3, 3),
            tab("!SOIL P BALANCE", 49) + "-----------kg P/ha-----------",
            "",
            both("Soil Humus P", self.tsomei, soilorg.tsome_p),
            both("Soil Litter P", self.tlitei, soilorg.tlite_p),
            both("P in Surface Residue", self.resleftei, mulchp),
            "",
            "!   Added to / Removed from Soil:",
            initial_only("P in Harvest Residues from Previous Crop", self.harvrese),
            initial_only("P from Organic Applications", cumrese),
            initial_only("P from senesced plant matter", cumsene),
            initial_only("P immobilized", self.cumimmob),
            final_only("P mineralized", self.cumminer),
            "",
            both("Total P balance", tallei, talle),
            final_only("Balance", r32(talle - tallei), 3),
        ]
        return report_text(lines)
