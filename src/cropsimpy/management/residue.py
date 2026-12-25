"""Applications of residues and organic fertilizers (DSSAT-CSM ``OM_Place``).

On the day of an application its dry matter, its nitrogen and its lignin are divided between
the soil surface and the layers down to the incorporation depth, according to the part of it
that is incorporated. The organic matter module adds them to the mulch and to the fresh organic
matter of the layers the same day.

The residue option of the simulation controls (``RESID``) says when: ``R``, on the reported
dates; ``D``, on the reported days after planting; ``A``, the applications of the residue
level a fixed number of days after planting (``RTIME`` of the automatic management); ``N``,
never. With any other value DSSAT-CSM warns that the option is not supported and applies
nothing, and so does this module.

Arrays keep their Fortran indices: index 0 is the soil surface and layer 1 is the top layer.

Fortran source: ``Management/OM_Place.for`` (``OM_Place``) and, for what the input module does
with the residue level of the experiment, ``IPRES`` in ``InputModule/IPMAN.for`` and the
formats of ``InputModule/optempy2k.for``.

``MgmtOps`` calls ``OM_Place`` once more at the end of the season, after the soil modules: it
repeats the last day, and the amounts of that day, which the routine keeps, start the sums of
the next season or run (`OmPlace.keep`). A residue dated on the last day of a season is so
counted in the reports of the one that follows it, which never got it.
"""

from collections.abc import Sequence

from cropsimpy.core.control import Control
from cropsimpy.core.dates import add_years, timdif, to_yrdoy, weather_century
from cropsimpy.core.fortran import NL, as_written, single
from cropsimpy.core.messages import warning
from cropsimpy.management.experiment import AutomaticResidues, Residue
from cropsimpy.soil.organic import ipsoil_restype


class OMAData:
    """What the residue module tells the soil modules (DSSAT-CSM's ``OrgMatAppType``)."""

    def __init__(self) -> None:
        self.napres = 0  # Number of applications
        self.resdat = 0  # Date of the last application, YRDOY
        self.resdepth = 0.0  # Its incorporation depth, cm
        self.restype = "     "  # Its residue material, code
        self.resmixperc = 0.0
        # Applied today, on the surface (index 0) and in each layer, kg/ha
        self.reswt: list[float] = [0.0] * (NL + 1)  # Dry matter
        self.rese: list[float] = [0.0] * (NL + 1)  # Nitrogen
        self.resp: list[float] = [0.0] * (NL + 1)  # Phosphorus (ResE(L,P))
        self.reslig: list[float] = [0.0] * (NL + 1)  # Lignin
        self.cumreswt = 0.0  # Dry matter applied since the start of the season, kg/ha
        self.cumresn = 0.0  # Nitrogen applied since the start of the season, kg/ha
        self.cumresp = 0.0  # Phosphorus applied since the start of the season, kg/ha


class OmPlace:
    """The residue module: one method per phase."""

    def __init__(
        self,
        level: Residue | None,
        automatic: AutomaticResidues | None,
        iresi: str,
        yrsim: int,
        iswnit: str = "N",
        n_msg: bool = False,
        iswpho: str = "N",
        p_msg: bool = False,
        *,
        first_weather_date: int = -99,
    ) -> None:
        """Read the residue applications of the experiment (the ``SEASINIT`` phase).

        ``level`` is the residue level of the treatment, if it has one, ``automatic`` the
        residues line of the automatic management, ``iresi`` the residue option of the
        simulation controls and ``yrsim`` the start of the simulation. ``iswnit``, the
        nitrogen switch, decides the note on default N concentrations, and ``n_msg`` tells
        that a run before it in the session has written it: ``OM_Place`` writes it once a
        session (``N_msg``, set by a ``DATA`` statement and kept). ``iswpho`` and ``p_msg`` do
        the same for the note on default P concentrations. ``first_weather_date`` gives the
        century of the reported dates (`cropsimpy.core.dates.weather_century`).
        """
        self.iresi = iresi
        self.iswnit = iswnit
        self.n_msg = n_msg
        self.iswpho = iswpho
        self.p_msg = p_msg
        self.resday: list[int] = []  # Dates of the applications, YRDOY, or days after planting
        self.restyp: list[str] = []  # Residue materials, codes
        self.residue: list[float] = []  # Amounts, kg/ha
        self.resn: list[float] = []  # N concentrations, %
        self.resp: list[float] = []  # P concentrations, %
        self.rip: list[float] = []  # Incorporated parts, %
        self.resdep: list[float] = []  # Incorporation depths, cm
        self.reslignin: list[float] = []  # Lignin, fraction
        self.omadata = OMAData()
        # Kept between days, as the Fortran routine keeps them.
        self.resdepth = 0.0
        self.restype = "     "
        self.resmixperc = 0.0
        # What the last call adds to the sums of the season: matter, nitrogen and phosphorus
        self.added = (0.0, 0.0, 0.0)

        # Automatic management, as the input module writes it (FORMAT 950 of OPTEMPY2K): the
        # days after planting and the depth of the automatic applications.
        nresdl = -99 if automatic is None or automatic.rtime is None else automatic.rtime
        dresmg = -99.0 if automatic is None or automatic.ridep is None else automatic.ridep
        self.nresdl = nresdl
        self.dresmg = as_written(dresmg, 0)

        # Input module (IPRES): checks and defaults of each application of the level.
        for number, application in enumerate(level.applications if level else [], start=1):
            rescod = (application.rcod or "").strip()
            try:
                irescd = int(rescod[2:5])
            except ValueError:
                raise ValueError(f"residue code {rescod!r} is not valid") from None
            if irescd < 1 or irescd >= 999:
                raise ValueError(f"residue code {rescod!r} is not valid")
            if iresi == "R":
                if application.rdate is not None:
                    resday = to_yrdoy(application.rdate)
                elif application.rday is not None and application.rday % 1000 <= 366:
                    # Even a short RDATE denotes a date: 21 is the day 21 of 2000 (Y4K_DOY)
                    resday = application.rday
                else:
                    raise ValueError(f"residue application {number} has no date")
                resday = weather_century(resday, first_weather_date)
                if resday < yrsim:
                    raise ValueError(
                        f"residue application {number} is dated before the start of simulation"
                    )
            elif application.rday is not None:
                resday = application.rday
            elif application.rdate is not None:
                # The number as it is in the file, whatever the option makes of it.
                resday = to_yrdoy(application.rdate) % 100000
            else:
                resday = 0  # A blank or missing day is read as zero.
            residue = -99.0 if application.ramt is None else application.ramt
            if residue < 0.0 or residue > 99999.0:
                raise ValueError(f"the amount of residue application {number} is not valid")
            resn = max(-99.0 if application.resn is None else application.resn, 0.0)
            if resn > 99999.0:
                raise ValueError(f"the N of residue application {number} is not valid")
            rinp = -99.0 if application.rinp is None else application.rinp
            depres = -99.0 if application.rdep is None else application.rdep
            if rinp < 0.0:
                if depres > 0.0:
                    # Incorporation percentage not specified, and incorporation depth > 0.
                    rinp = 100.0
                    depres = max(depres, 15.0)
                else:
                    # Neither is specified: the residues stay on the surface.
                    rinp = 0.0
            if rinp > 0.0 and depres < 15.0:
                depres = max(depres, 15.0)

            # The temporary file of the input module: the amount without decimals
            # (truncated), the concentration with two and the others with none.
            self.resday.append(resday)
            self.restyp.append("RE" + rescod[2:5].ljust(3))
            self.residue.append(float(int(residue)))
            self.resn.append(as_written(resn, 2))
            resp = max(-99.0 if application.resp is None else application.resp, 0.0)
            if resp > 99999.0:
                raise ValueError(f"the P of residue application {number} is not valid")
            self.resp.append(as_written(resp, 2))
            rip = as_written(rinp, 0)
            if rip < 0.001:
                rip = 0.0
            self.rip.append(rip)
            self.resdep.append(as_written(depres, 0))
            self.reslignin.append(0.0)

        if iresi == "N":
            # The residue section is not read.
            self.nresap = 0
        else:
            self.nresap = len(self.resday)
        self._properties()
        # The residue option must be one of DSSAT-CSM's (OM_Place).
        if iresi not in ("A", "R", "D", "N"):
            warning(
                "RPLACE",
                [
                    f' Warning: The residue option, "{iresi[:1]:1s}" is not currently ',
                    " supported.  No residue applications were added.",
                ],
            )

    def keep(self, prior: "OmPlace") -> None:
        """Take what ``OM_Place`` keeps from the season or the run before.

        Its ``SEASINIT`` does not set again the date, the incorporation depth, the material and
        the mixing of the last application: a season without applications goes on with those
        of the last one, and reports it on its date (``MgmtEvent.OUT``, with no matter). It
        zeroes the sums of the season, but then adds to them the amounts of its last call, that
        of the end of the season before.
        """
        self.resdepth = prior.resdepth
        self.restype = prior.restype
        self.resmixperc = prior.resmixperc
        omadata = self.omadata
        omadata.resdat = prior.omadata.resdat
        omadata.resdepth = prior.omadata.resdepth
        omadata.restype = prior.omadata.restype
        omadata.resmixperc = prior.omadata.resmixperc
        self.added = prior.added
        omadata.cumreswt, omadata.cumresn, omadata.cumresp = prior.added

    def move_dates(self, control: Control) -> None:
        """Move the application dates to a run of a sequence or to the season of a seasonal run.

        ``OM_Place``'s ``SEASINIT`` phase: by the years of the sequence (``CONTROL % YRDIF``)
        in the runs after the first of a sequence or farm run, if the first date is before the
        start of the run; by a year a season in the seasons after the first of a seasonal run.
        Days after planting (option ``D``) do not move.
        """
        nresap = self.nresap
        sequence = control.run != 1 and control.rnmode in ("Q", "F")
        if sequence and nresap > 0 and self.resday[0] < control.yrsim and self.iresi != "D":
            for i in range(nresap):
                self.resday[i] = add_years(self.resday[i], control.yrdif)
        if control.multi > 1 and nresap > 0 and self.iresi != "D":
            for i in range(nresap):
                self.resday[i] = add_years(self.resday[i], control.multi - 1)

    def _properties(self) -> None:
        """Fill in the properties that the residue applications do not give.

        Each one is looked for by itself, which is seen in the warnings on a material that
        ``RESCH048.SDA`` does not have.
        """
        n_msg = self.n_msg
        for i in range(self.nresap):
            # Default values if the lignin content is not specified, which it never is.
            if self.reslignin[i] < 1.0e-4:
                self.reslignin[i] = ipsoil_restype(self.restyp[i]).pslig
            # Default values if N is not specified.
            if self.resn[i] < 1.0e-3:
                self.resn[i] = ipsoil_restype(self.restyp[i]).scn  # %
                if not n_msg and self.iswnit == "Y":
                    # Once a session
                    warning(
                        "RPLACE",
                        ["Default N concentration used for one or more residue applications"],
                    )
                    n_msg = True
            # ... and if P is not specified.
            if self.resp[i] < 1.0e-3:
                self.resp[i] = ipsoil_restype(self.restyp[i]).scp  # %
                if not self.p_msg and self.iswpho != "N":
                    warning(
                        "RPLACE",
                        ["Default P concentration used for one or more residue applications"],
                    )
                    self.p_msg = True
        self.n_msg = n_msg

    def rate(
        self, yrdoy: int, yrplt: int, nlayr: int, dlayr: Sequence[float], *, real: bool = False
    ) -> OMAData:
        """Apply today's residues. Returns what is added to the soil today.

        ``yrplt`` is the planting date, -99 while it is not known.
        """
        # OM_Place evaluates concentration, mass and incorporation in separate
        # REAL operations. Rounding only at the end changes the N supply to
        # SoilOrg even for a single application on the planting date.
        f = single if real else float
        omadata = self.omadata
        iresi = self.iresi
        # Days after planting: zero before it. Without a planting date (-99) TIMDIF returns the
        # days since the year 0, which no application has.
        dap = max(0, timdif(yrplt, yrdoy))
        # Set back to zero every time the rate section is entered.
        reswt = omadata.reswt = [0.0] * (NL + 1)
        rese = omadata.rese = [0.0] * (NL + 1)
        resp = omadata.resp = [0.0] * (NL + 1)
        reslig = omadata.reslig = [0.0] * (NL + 1)

        ressol = 0.0
        ressoln = 0.0
        ressollig = 0.0

        ressrf = 0.0
        ressrfn = 0.0
        ressrflig = 0.0
        ressolp = 0.0
        ressrfp = 0.0

        for i in range(self.nresap):
            resday = self.resday[i]
            if (
                # Residue application on a specified date.
                (iresi == "R" and yrdoy == resday)
                # Residue application on a specified day after planting.
                or (iresi == "D" and resday != 0 and dap == resday)
                # Residue application on planting day
                or (iresi == "D" and resday == 0 and yrdoy == yrplt)
                # Automatic multiyear residue application.
                or (iresi == "A" and dap == self.nresdl)
            ):
                # Apply residue today.
                omadata.napres = omadata.napres + 1
                omadata.resdat = yrdoy

                # If the residue depth is zero, the incorporation percentage should also be
                # zero.
                if iresi in ("R", "D"):
                    if self.resdep[i] < 0.001:
                        self.rip[i] = 0.0
                elif iresi == "A" and self.dresmg < 0.001:
                    self.rip[i] = 0.0

                # Divide the residue over soil and surface.
                amount = f(self.residue[i])
                percent = f(self.rip[i])
                surface = f(1.0 - f(percent / 100.0))
                ressol = f(ressol + f(f(amount * percent) / 100.0))
                ressrf = f(ressrf + f(amount * surface))

                # The percentage is converted before multiplication for N and P.
                resnit = f(f(f(self.resn[i]) / 100.0) * amount)
                ressoln = f(ressoln + f(f(resnit * percent) / 100.0))
                ressrfn = f(ressrfn + f(resnit * surface))

                respho = f(f(f(self.resp[i]) / 100.0) * amount)
                ressolp = f(ressolp + f(f(respho * percent) / 100.0))
                ressrfp = f(ressrfp + f(respho * surface))

                reslign = f(f(self.reslignin[i]) * amount)
                ressollig = f(ressollig + f(f(reslign * percent) / 100.0))
                ressrflig = f(ressrflig + f(reslign * surface))

                # The incorporation depth and the type of residue: those of the last
                # application of the day.
                self.resdepth = f(self.resdep[i])
                self.restype = self.restyp[i]

            # If it is not yet a residue application day, jump out of the loop.
            elif (iresi == "R" and resday > yrdoy) or (iresi == "D" and resday > dap):
                break

        # Surface residues
        reswt[0] = ressrf
        rese[0] = ressrfn
        resp[0] = ressrfp
        reslig[0] = ressrflig

        # Soil-deposited residues
        if ressol > 0.001 and self.resdepth > 0.001:
            resdepth = self.resdepth
            depth = 0.0
            for layer in range(1, nlayr + 1):
                hold = depth  # Depth to top of layer
                thickness = f(dlayr[layer])
                depth = f(depth + thickness)  # Depth to bottom of layer
                if resdepth <= depth:
                    # Fraction of the residue added to this layer
                    fr = f(f(resdepth - hold) / resdepth)
                else:
                    fr = f(thickness / resdepth)

                reswt[layer] = f(ressol * fr)
                rese[layer] = f(rese[layer] + f(ressoln * fr))  # kg[N]/ha
                resp[layer] = f(resp[layer] + f(ressolp * fr))  # kg[P]/ha
                reslig[layer] = f(reslig[layer] + f(ressollig * fr))  # lignin

                # If there are no more soil layers over which to distribute the residue,
                # jump out of the loop.
                if depth >= resdepth:
                    break
        else:
            self.resdepth = 0.0
            self.resmixperc = 0.0

        self.added = (f(ressol + ressrf), f(ressoln + ressrfn), f(ressolp + ressrfp))
        omadata.cumreswt = f(f(omadata.cumreswt + ressol) + ressrf)
        omadata.cumresn = f(f(omadata.cumresn + ressoln) + ressrfn)
        omadata.cumresp = f(f(omadata.cumresp + ressolp) + ressrfp)

        omadata.resdepth = self.resdepth
        omadata.restype = self.restype
        omadata.resmixperc = self.resmixperc
        return omadata
