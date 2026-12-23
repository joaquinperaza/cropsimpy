"""The part of ``OVERVIEW.OUT`` that a crop model writes through ``OPVIEW``.

The crop models of the CERES and CROPGRO families (CERES-Maize among them) report to
``OVERVIEW.OUT`` through ``OPVIEW``: on the planting day the header of the run and the head of
the table of the crop at its development stages, a line of that table on the day of each
stage (biomass, leaf area index, leaf number, crop nitrogen and the mean stresses since the
stage before), and at the end of the season the table of the main variables, simulated beside
measured, and the yield. ``OPSTRESS`` writes the tables of the environment and stresses of the
phases and of the resource productivity in between (`cropsimpy.crops.opstress`).

`OpView` keeps the lines it writes in the open ``OVERVIEW.OUT`` (`cropsimpy.core.overview`);
the stresses of each day reach it as `cropsimpy.crops.opstress.PlantStres`.

Fortran source: ``Utilities/OPVIEW.for`` (``OPVIEW``).
"""

from cropsimpy.core import overview
from cropsimpy.core.dates import timdif
from cropsimpy.core.fortran import f_fmt, fit, i_fmt, nint, single
from cropsimpy.crops.opstress import PlantStres

# The head of the table of the stages (TITLE and TITLE2 of OPVIEW, CHARACTER*64 each)
_TITLE = (
    "        CROP GROWTH     BIOMASS         LEAF   CROP N  ",
    "   DATE  AGE STAGE        kg/ha    LAI   NUM  kg/ha  % ",
    " ------  --- ----------   -----  -----  ----  ---  --- ",
)
_TITLE2 = (
    "   STRESS      STRESS ",
    "  H2O  Nitr Phos1 Phos2  RSTG",
    " ----  ----  ----  ----  ----",
)


class OpView:
    """The lines of a crop in ``OVERVIEW.OUT`` and the mean stresses between its stages."""

    def __init__(self, stname: list[str], crop: str, titlet: str, run: int = 1) -> None:
        """Start the season (``SEASINIT``). ``stname`` holds the names of the stages (1 to 20)."""
        self.stname = stname
        self.crop = crop
        self.titlet = titlet  # Name of the treatment
        self.run = run
        self.print_stages = False
        if crop != "FA":
            for i in range(1, 21):
                if stname[i].strip():
                    self.print_stages = True
                    break
        self.dstres = 0
        self.stress = 0.0
        self.stresn = 0.0
        self.stresp1 = 0.0
        self.stresp2 = 0.0
        self.simtext = " " * 84

    def output(
        self,
        yrdoy: int,
        yrplt: int,
        yrsim: int,
        plantstres: PlantStres,
        stgdoy: list[int],
        biomas: float,
        xlai: float,
        lfnum: float,
        wtncan: float,
        rstage: int,
        header: list[str],
    ) -> None:
        """Write the lines of today, if any (the ``OUTPUT`` phase). Called every day.

        ``header`` holds the lines of the header of the run (``HEADER``), which go to the
        file on the planting day.
        """
        if self.crop == "FA":
            return
        if yrdoy == yrplt:
            # MULTIRUN, which updates the header of the runs of a seasonal analysis or of a
            # sequence, is not called: those run modes are not simulated here.
            overview.write("", *header)
            if self.print_stages:
                overview.write(
                    "",
                    "",
                    "*SIMULATED CROP AND SOIL STATUS AT MAIN DEVELOPMENT STAGES",
                    "",
                    f" RUN NO.{i_fmt(self.run, 6)}    {fit(self.titlet, 25)}",
                    "",
                    *(fit(_TITLE[i], 64)[:55] + fit(_TITLE2[i], 64) for i in range(3)),
                )
                if yrplt > yrsim:
                    overview.write(self.simtext)

        # OPVIEW accumulates REAL values between stages. Keep the same rounding
        # on every addition and division as OPSTRESS does for the phase means.
        self.dstres = self.dstres + 1
        self.stress = single(self.stress + single(plantstres.w_grow))
        self.stresn = single(self.stresn + single(plantstres.n_grow))
        self.stresp1 = single(self.stresp1 + single(plantstres.p_phot))
        self.stresp2 = single(self.stresp2 + single(plantstres.p_grow))

        if not self.print_stages:
            return
        for i in range(1, 21):
            if yrdoy != stgdoy[i] or not self.stname[i].strip():
                continue
            if self.dstres >= 1:
                avdstr = single(1.0 - single(self.stress / self.dstres))
                avnstr = single(1.0 - single(self.stresn / self.dstres))
                avpstr1 = single(1.0 - single(self.stresp1 / self.dstres))
                avpstr2 = single(1.0 - single(self.stresp2 / self.dstres))
                self.dstres = 0
                self.stress = 0.0
                self.stresn = 0.0
                self.stresp1 = 0.0
                self.stresp2 = 0.0
            else:
                avdstr = avnstr = avpstr1 = avpstr2 = 0.0
            if biomas > 1.0e-4 and wtncan > 1.0e-8:
                wtn = single(single(single(wtncan * 10.0) / biomas) * 100.0)
            else:
                wtn = 0.0
            dap = max(0, timdif(yrplt, yrdoy)) if yrplt > 0 else 0
            ipx, rmm = overview.nailuj(yrdoy)
            self.simtext = (
                f" {i_fmt(ipx, 2)} {rmm} {i_fmt(dap, 4)} {fit(self.stname[i], 10)}"
                f"{i_fmt(nint(biomas), 8)} {f_fmt(xlai, 6, 2)} {f_fmt(lfnum, 5, 1)}"
                f" {i_fmt(nint(single(wtncan * 10.0)), 4)} {f_fmt(wtn, 4, 1)} {f_fmt(avdstr, 5, 2)}"
                f" {f_fmt(avnstr, 5, 2)} {f_fmt(avpstr1, 5, 2)} {f_fmt(avpstr2, 5, 2)}"
                f"{i_fmt(rstage, 6)}"
            )
            if yrdoy >= yrplt:
                overview.write(self.simtext)

    def variables(
        self, descrip: list[str], simulated: list[str], measured: list[str], errcode: int = 0
    ) -> list[str]:
        """Return the table of the main variables, simulated and measured (``SEASEND``).

        The three lists hold, from index 1, the descriptions and the values as ``OPVIEW``
        prints them (``CHARACTER*8``).
        """
        if self.crop == "FA":
            return []
        if errcode > 0:
            # FORMAT 90: the run ended with an error code, and the table is not written
            return [
                "",
                "",
                f"*** SIMULATION ABORTED, ERROR CODE {i_fmt(errcode, 3)} ***",
                "See Warning.OUT file for additional information.",
                "",
            ]
        if errcode != 0:
            return []
        lines = [
            "",
            "",
            "*MAIN GROWTH AND DEVELOPMENT VARIABLES",
            "",
            f"{'@     VARIABLE':55s}SIMULATED     MEASURED",
            f"{'      --------':55s}---------     --------",
        ]
        for i in range(1, len(simulated)):
            sim = simulated[i]
            text = fit(descrip[i], 50)
            if (sim.strip() and "-99" not in sim and text[0] != " ") or (
                "-99" in sim and ("Phys" in text or "Anthesis" in text)
            ):
                lines.append(f"      {text}{fit(sim, 8)}     {fit(measured[i], 8)}")
        return lines

    def yield_lines(self, cropd: str, yield_: int, errcode: int = 0) -> list[str]:
        """Return the yield line and the end of the run in ``OVERVIEW.OUT`` (``SEASEND``)."""
        if self.crop == "FA":
            return []
        lines = []
        if errcode == 0:
            lines = [
                "",
                "-" * 110,
                "",
                f"{'':10s}{cropd[:16].rjust(16)} YIELD : {i_fmt(yield_, 8)} kg/ha    [Dry weight] ",
                "",
            ]
        return [*lines, "*" * 110]
