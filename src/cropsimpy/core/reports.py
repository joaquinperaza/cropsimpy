"""The reports of a run: ``OVERVIEW.OUT``, ``Evaluate.OUT``, ``EnvSum.OUT`` and ``OUTPUT.LST``.

`Reports` gathers, for the simulation driver, what those files need from the modules and
writes them at the end of the season into the fields of
`cropsimpy.core.simulation.SimulationResult`: ``overview`` (the text of ``OVERVIEW.OUT``),
``evaluate`` (the line of ``Evaluate.OUT``), ``env_summary`` (the line of ``EnvSum.OUT``),
``output_list`` (the text of ``OUTPUT.LST``) and ``header`` (the header of the daily output
files).

Which model writes what:

- CERES-Maize and CROPGRO-Soybean write their part of ``OVERVIEW.OUT`` through ``OPVIEW`` and
  ``OPSTRESS`` (`cropsimpy.crops.opview`, `cropsimpy.crops.opstress`) and send their simulated and
  measured values to ``OPSUM``, which writes ``Evaluate.OUT`` and ``EnvSum.OUT``.
- CSCER and CSCRP (wheat and barley) write their own ``OVERVIEW.OUT`` and ``Evaluate.OUT`` and have no
  ``EnvSum.OUT``: ``OPSUM`` leaves out the models that do not use ``OPSTRESS``. In a run without
  summary (``SUMRY = N``) ``OPSUM`` does not know which model it is: it adds a line of its own
  to ``Evaluate.OUT`` (``evaluate_opsum``) and writes ``EnvSum.OUT``
  (`cropsimpy.crops.summary.Opsum`).
- A fallow has no ``OVERVIEW.OUT`` and no ``EnvSum.OUT``; CROPGRO, which DSSAT-CSM calls for
  it, sends ``OPSUM`` the values of an absent crop for ``Evaluate.OUT``, which has then no
  header line.

Fortran source: ``Utilities/OPSUM.for`` (``Evaluate.OUT``, ``EnvSum.OUT``),
``Utilities/OPVIEW.for``, ``InputModule/OPHEAD.for`` and ``Utilities/UTILS.for``
(``OPNAMES``).
"""

import os
from datetime import datetime
from typing import Any

from cropsimpy.core import overview
from cropsimpy.core.dates import to_yrdoy, weather_century
from cropsimpy.core.fortran import nint, single
from cropsimpy.core.messages import current_log
from cropsimpy.core.outputs import (
    CSV_CROP_FILES,
    OUTPUT_FILES,
    csv_crop_files,
    dssat_deletes,
    opsum_env_summary,
    opsum_evaluates,
    session_files,
)
from cropsimpy.core.overview import CROPD, HeaderInputs, environment_text, input_soil
from cropsimpy.crops.opview import OpView
from cropsimpy.io.sol import description_field
from cropsimpy.management.harvest import input_harvests

# The text that stands for the part of OVERVIEW.OUT that CSCER writes, until the model gives it
CSCER_PLACEHOLDER = "*** The part of OVERVIEW.OUT that CSCER writes is not produced yet ***"


def _upper(value: str | None, default: str = " ") -> str:
    return (value or default)[:1].upper()


def _planting_date(planting, controls, first_weather_date: int) -> int:
    """The planting date of the experiment: the emergence date when the run starts on it.

    With the century that the input module gives it (``Y4K_DOY``).
    """
    if planting is None:
        return -99
    day = planting.pdate
    if (controls.general.start or "").upper() == "E" and planting.edate is not None:
        day = planting.edate
    return weather_century(to_yrdoy(day), first_weather_date) if day else -99


class Reports:
    """What the reports of a run need, gathered while it runs (created with the ``Land``)."""

    def __init__(self, land: Any) -> None:
        """Start the reports of a season (``SEASINIT``), once the modules have started theirs."""
        self.land = land
        self.now = datetime.now()  # The date and time of the run, in the headers
        experiment, trt, controls, cultivar, *_ = land._inputs
        self.experiment = experiment
        self.trt = trt
        self.controls = controls
        self.wants_overview = land.wants("OVERVIEW.OUT")
        plant = land.plant
        control = land.control
        # MZ_OPHARV and OPHARV: what the crop compares with the measurements at the end
        rotnum = trt.r if control.rnmode in ("F", "Q") else trt.n
        plant.evaluate_inputs = {
            "observed": land.observed,
            "trtnum": rotnum,
            "iplti": land.autplt.iplti,
            "first_weather_date": land.first_weather_date,
        }
        ceres, crgro = plant.ceres, plant.crgro
        # OPHARV: the block that reads the measurements, which also drops the dates of the stages
        # that were not reached after planting. RI_OPHARV and SG_OPHARV set the emergence date
        # there, and MZ_OPHARV and WH_OPHARV nothing that the reports have.
        s = land.switches
        compares_measured = (
            s.ideto in ("Y", "E")
            or control.rnmode in "IAEBCGDT"
            or (s.idets in ("A", "Y") and control.crop != "FA")
        )
        land.plant.compares_measured = compares_measured
        if crgro is not None:
            crgro.compares_measured = compares_measured
        elif land.model in ("RICER", "SGCER") and land.plant.ceres is not None:
            land.plant.ceres.compares_measured = compares_measured
        self.opview: OpView | None = None
        if self.wants_overview or (ceres is not None and land.wants("EnvSum.OUT")):
            # OPVIEW reads the name of the treatment from the temporary file one column to
            # the left of where the input module wrote it ('(I3,6X,A25)'): a blank, then
            # its first 24 characters.
            titlet = " " + f"{trt.tname:25s}"[:24]
            if ceres is not None:
                ceres.report("Y" if self.wants_overview else "N", titlet, control.run)
                self.opview = ceres.opview
            elif crgro is not None:
                from cropsimpy.crops.crgro.stages import stnames

                names = stnames(crgro.setup.crop_code, crgro.setup.planting.plme or "S")
                crgro.opstress.seasinit(crgro.plantstres, "Y")
                self.opview = OpView(list(names), control.crop, titlet, control.run)
        # OVERVIEW.OUT, which the modules write to while the run goes on: OPVIEW opens it for
        # the models that use it (not for a fallow)
        self.file: overview.OverviewFile | None = None
        self._token = None
        if self.wants_overview:
            self.file = overview.OverviewFile()
            self._token = overview.open_file(self.file)
            if self.opview is not None:
                self.file.open = True
                if not land.overview_exists:
                    # The title of the file, which OPVIEW writes when it makes it: in the first
                    # run of the session that writes to it, which is not the first run after a
                    # fallow or after a run without the file (OVVEW = N)
                    self.file.lines.append("*SIMULATION OVERVIEW FILE")
            elif land.overview_open:
                # CRP_Output left the file open in a run before (`_overview`): what the
                # management module writes to it in this run is not lost.
                self.file.open = True
        self.inputs = self._header_inputs(land.soil_input, cultivar)
        # CO2Header: the concentration of the start of the season
        self.inputs.co2 = land.weathr.co2_header
        self.header = overview.header_lines(self.inputs, self.now) if self.wants_overview else []
        if self.header and (control.multi > 1 or (control.rnmode == "Y" and control.endyrs > 1)):
            # CSM calls MULTIRUN before each season after the first (each member of a forecast),
            # with the weather station of the file read last in the season before, and before it
            # gives the modules the start of the new season: the date is that of the season
            # before. It stays in the overview of CSCER and CSCRP if nothing calls it again.
            yrsim = control.yrsim - 1000 if control.multi > 1 else control.yrsim
            overview.multirun(self.header, control.run, yrsim, 0, land.wsta_before)
        log = current_log()
        if log is not None:
            # WARNING calls it too, before the first warning of each season: now, if the season
            # has already warned (the weather that starts it), or when it first does.
            log.first_warning_hook = None
            if self.header and control.multi > 1:
                if control.run in log.warned:
                    self._first_warning()
                else:
                    log.first_warning_hook = self._first_warning

    def _first_warning(self) -> None:
        """``MULTIRUN``, as ``WARNING`` calls it before the first warning of a season."""
        land = self.land
        overview.multirun(self.header, land.control.run, land.control.yrsim, 0, land.weathr.wsta)

    def _header_inputs(self, soil: Any, cultivar: Any) -> HeaderInputs:
        """Return what the input module reports of the run (``OPHEAD``, ``OPSOIL``)."""
        land = self.land
        experiment = self.experiment
        trt = self.trt
        controls = self.controls
        options = controls.options
        methods = controls.methods
        management = controls.management
        control = land.control
        planting = experiment.planting(trt.mp)
        # The field, the soil and its initial conditions, which a run of a sequence after the
        # first does not read again (INPUT_SUB)
        field_, initial, analysis = land.soil_inputs
        harvests = input_harvests(
            experiment.harvest(trt.mh),
            land.authar.ihari,
            land.yrsim_checked,
            land.first_weather_date,
        )
        hdate = harvests[0][0] if harvests else -99
        iswnit = land.iswnit
        iswwat = land.iswwat
        # ISWITCH, which in the runs of a sequence keeps most switches of the first one, as
        # IPIBS left them: without the N balance no phosphorus and no N calculations.
        kept = land.iswitch
        mepho = _upper(methods.photo)
        crgro = land.plant.crgro
        if mepho == "L" and land.model != "CRGRO":
            mepho = "C"  # IPSIM, for any model but CROPGRO
        nswitch = kept["nswit"] or 0
        if iswnit == "Y":
            nswitch = max(nswitch, 1)
        elif control.carries_over:
            nswitch = 0
        iswpho = kept["iswpho"]
        if not control.carries_over and iswwat == "Y":
            iswpho = _upper(options.phosp, "N")
        switches = {
            "iswwat": iswwat,
            "iswnit": iswnit,
            "iswsym": crgro.state.iswsym if crgro is not None else "N",
            "iswpho": iswpho,
            "iswdis": _upper(options.dises, "N"),
            "mepho": mepho,
            "meevp": kept["meevp"],
            "meinf": kept["meinf"],
            "mehyd": kept["mehyd"],
            # The only method that OPHEAD does not take from ISWITCH
            "mesom": methods.mesom if methods.mesom in ("P", "G") else "G",
            "ico2": kept["ico2"],
            "mesev": kept["mesev"],
            "mesol": kept["mesol"],
            "metmp": kept["metmp"],
            "iplti": land.autplt.iplti,
            "iirri": land.irrig.iirri,
            "iferi": _upper(management.ferti),
            "iresi": _upper(management.resid),
            "ihari": _upper(management.harvs, "M"),
            "mewth": _upper(kept["mewth"]),
            "iswtil": _upper(options.till, "N"),
        }
        # IPMAN: the irrigations, fertilizer and residue applications reported
        totapw, napw = 0.0, 0
        irrigation = experiment.irrigation(trt.mi)
        amt = [0.0]  # The amounts of the events read, from index 1 (AMT of IPIRR)
        for event in irrigation.events if irrigation is not None else []:
            code = (event.irop or "")[2:5]
            if switches["iirri"] == "D" and (event.iday or 0) < 0:
                continue
            amt.append(event.irval if event.irval is not None else -99.0)
            if code not in ("007", "008", "009", "010"):
                napw = napw + 1
                # IPIRR adds the amount of the NAPW-th event read, not that of this one: they
                # differ after an event of the bunds (codes 7 to 10).
                if amt[napw] > 0.0:
                    totapw = totapw + amt[napw]
        totnap, nfert = 0.0, 0
        fertilizer = experiment.fertilizer(trt.mf)
        for application in fertilizer.applications if fertilizer is not None else []:
            totnap = totnap + (application.famn if application.famn is not None else -99.0)
            nfert = nfert + 1
        resamt, nares = 0.0, 0
        residue = experiment.residue(trt.mr)
        for application in residue.applications if residue is not None else []:
            resamt = resamt + (application.ramt if application.ramt is not None else -99.0)
            nares = nares + 1
        icres = 0.0
        if initial is not None and initial.icres is not None:
            icres = max(initial.icres, 0.0) if iswnit == "Y" else initial.icres
        automatic = controls.irrigation
        if automatic is not None:
            dsoil = automatic.imdep if automatic.imdep is not None else -99.0
            thetac = automatic.ithrl if automatic.ithrl is not None else -99.0
        else:
            dsoil, thetac = 200.0, 10.0
        nitrogen = controls.nitrogen
        environment = experiment.environment(trt.me)
        modifications = environment.modifications if environment is not None else []
        model = (control.model or land.model)[:5] + "048"
        return HeaderInputs(
            run=control.run,
            exper=experiment.name[:8],
            cg=experiment.name[8:10],
            ename=experiment.description,
            trtno=trt.n,
            component=trt.r if control.rnmode in ("F", "Q") else trt.n,
            titlet=trt.tname,
            model=model,
            crop=control.crop,
            vrname=cultivar.name if cultivar is not None else "",
            varty=cultivar.id if cultivar is not None else "",
            econo=(cultivar.eco or "") if cultivar is not None else "",
            # SDATE, with START = I too; MULTIRUN changes it, if the model calls it
            yrsim=land.yrsim_checked,
            yrplt=_planting_date(planting, controls, land.first_weather_date),
            pltpop=_population(planting),
            rowspc=_row_spacing(planting),
            hdate=hdate,
            wsta=(field_.wsta or "")[:4] if field_ is not None else "",
            pedon=soil.id,
            sldesc=description_field(soil),
            soil=input_soil(
                soil,
                kept["mesol"],
                iswwat,
                iswnit,
                initial,
                analysis,
                field_.sltx if field_ is not None else None,
            ),
            salb=soil.salb if soil.salb is not None else -99.0,
            u=soil.slu1 if soil.slu1 is not None else -99.0,
            slnf=soil.slnf if soil.slnf is not None and 0.0 <= soil.slnf <= 1.0 else 1.0,
            cn2=soil.slro if soil.slro is not None else -99.0,
            swcon=soil.sldr if soil.sldr is not None else -99.0,
            slpf=soil.slpf if soil.slpf is not None else -99.0,
            switches=switches,
            nswitch=nswitch,
            totapw=totapw,
            napw=napw,
            dsoil=dsoil,
            thetac=thetac,
            totnap=totnap,
            nfert=nfert,
            soilnx=_or_missing(nitrogen.namnt) if nitrogen is not None else 30.0,
            dsoiln=_or_missing(nitrogen.nmdep) if nitrogen is not None else 30.0,
            soilnc=_or_missing(nitrogen.nmthr) if nitrogen is not None else -99.0,
            icres=icres,
            resamt=resamt,
            nares=nares,
            wthstr=environment_text(modifications[0] if modifications else None),
            rnmode=control.rnmode,
            coefficients=dict(cultivar.coefficients) if cultivar is not None else {},
            cultivar_row=getattr(cultivar, "_row", None),
        )

    def daily(self) -> None:
        """Write today's lines of the crop to ``OVERVIEW.OUT`` (the ``OUTPUT`` phase)."""
        land = self.land
        ceres = land.plant.ceres
        if self.opview is not None and self.file is not None:
            control = land.control
            if land.yrdoy == land.yrplt and (control.multi > 1 or control.rnmode in "NQFY"):
                # OPVIEW calls MULTIRUN on the planting day of a season of these run modes,
                # with the planting date and the weather station of the season.
                overview.multirun(
                    self.header, control.run, control.yrsim, land.yrplt, land.weathr.wsta
                )
            if ceres is not None:
                ceres.overview_day(land.yrdoy, self.header)
            else:
                # OPHARV passes vegetative stage as leaf number, and TOPWT in kg/ha.
                crgro = land.plant.crgro
                s = crgro.state
                stgdoy, yrplt = s.stgdoy, s.yrplt
                if land.yrdoy == land.yrend and not land.planted:
                    # CROPGRO, OUTPUT: the harvest stage is the last day of the season, also
                    # of a crop that was never planted, whose outputs are not called here.
                    # OPVIEW writes its line once the planting date is -99, that is, when the
                    # window of the automatic planting closed (YRDOY >= YRPLT).
                    stgdoy = list(stgdoy)
                    stgdoy[16] = land.yrend
                    yrplt = land.yrplt
                self.opview.output(
                    land.yrdoy, yrplt, s.yrsim, crgro.plantstres, stgdoy, single(s.topwt * 10.0),
                    s.xlai, s.vstage, s.wtncan, s.rstage, self.header,
                )  # fmt: skip

    def seasend(self, result: Any) -> None:
        """Write the reports of the season into the simulation result (``SEASEND``)."""
        from cropsimpy.crops.summary import (
            env_summary_record,
            env_summary_text,
            evaluate_record,
            evaluate_text,
        )

        land = self.land
        land.plant_tables = frozenset(x for x in ("daily", "plant_n") if getattr(result, x))
        control = land.control
        plant = land.plant
        trt = self.trt
        crop = control.crop
        errcode = control.errcode
        if self._token is not None:
            overview.close_file(self._token)
            self._token = None
        # HEADER, SEASINIT: the first line and those of the short header, then a blank one
        short = [line.rstrip() for line in overview.short_header(self.inputs, self.now)[:7]]
        result.header = "\n".join(["", *short, "  "]) + "\n"
        evaluation = plant.evaluation
        crop_model = plant.ceres or plant.crgro
        opsum = land.opsum
        # OPSUM writes the evaluation and the environment by what it notes with the summary: a
        # run without it (SUMRY = N) has those of the runs before
        stale = not opsum.summarizes(land.switches.idets)
        adds_evaluation = opsum_evaluates(land)
        if evaluation is not None:
            simulated, measured = evaluation.simulated, evaluation.measured
            # OPHARV of CROPGRO, which a fallow calls too, sends them in some runs only
            if land.model != "CRGRO" or self._crgro_evaluates():
                opsum.olap = evaluation.olap
        else:
            # The crop model writes its own, and sends OPSUM none (EvaluateDat): the headings
            # that it has are those of the last model that did, without values
            simulated = measured = ["     -99"] * len(opsum.olap)
        if evaluation is not None or adds_evaluation:
            record = evaluate_record(
                control.run,
                self.experiment.name[:10],
                trt.n,
                trt.r,
                crop,
                opsum.olap if evaluation is None else evaluation.olap,
                simulated,
                measured,
                errcode,
                header=opsum.new_model if adds_evaluation else crop != "FA",
                csv=land.wants("evaluate.csv"),  # the crop group, a column of evaluate.csv
            )
            if land.wants("Evaluate.OUT"):
                if evaluation is not None:
                    result.evaluate = record
                else:
                    result.evaluate_opsum = record
                self.evaluate_file = evaluate_text(record, self.experiment.description, self.now)
        writes_env = opsum_env_summary(land)
        if (crop_model is not None or writes_env) and land.wants("EnvSum.OUT"):
            old = stale and writes_env
            result.env_summary = env_summary_record(
                control.run,
                trt.n,
                trt.r,
                trt.o,
                control.repno,
                crop,
                opsum.model if old else self.inputs.model,
                self.experiment.name[:8],
                land.yrdoy,
                opsum.values,
                opsum.env,
                raw=land.wants("EnvSum.csv"),  # the values as EnvSum.csv writes them
                texts=opsum.texts if old else None,
                header=opsum.new_crop or opsum.new_model if writes_env else True,
            )
            self.env_summary_file = env_summary_text(result.env_summary, self.now)
        if writes_env and land.switches.fmopt == "A":
            opsum.env_summary_written()
        if self.wants_overview:
            result.overview = self._overview(evaluation, errcode, result.summary)
        # Whether OVERVIEW.OUT exists for the runs of the session after this one
        written = OUTPUT_FILES["OVERVIEW.OUT"].written
        if written is not None and written(land):
            land.overview_exists = True
        elif "OVERVIEW.OUT" in dssat_deletes(land):
            land.overview_exists = land.overview_open = False
        if land.wants("OUTPUT.LST"):
            result.output_list = overview.output_list(
                self._written(result),
                self.experiment.name[:8] if land.switches.fname == "Y" else "OVERVIEW",
            )

    def _crgro_evaluates(self) -> bool:
        """Whether CROPGRO sends OPSUM its evaluation (``OPHARV``, ``EvaluateDat``)."""
        land = self.land
        return land.switches.ideto in ("Y", "E") or land.control.rnmode in "IAEBCGD"

    def _overview(self, evaluation: Any, errcode: int, summary: Any) -> str:
        """Return the text of ``OVERVIEW.OUT``."""
        land = self.land
        plant = land.plant
        ceres = plant.ceres
        crop = land.control.crop
        if self.opview is not None and self.file is not None:
            lines = self.file.lines
            simulated = evaluation.simulated
            if errcode > 0:
                simulated = [""] + ["     -99"] * (len(simulated) - 1)
            lines.extend(
                self.opview.variables(evaluation.descrip, simulated, evaluation.measured, errcode)
            )
            lines.extend((ceres or plant.crgro).opstress.lines)
            yield_ = ceres.state.yield_ if ceres is not None else summary["HWAH"]
            lines.extend(self.opview.yield_lines(CROPD.get(crop, ""), nint(yield_), errcode))
            land.overview_open = False  # OPVIEW closes the file at the end of the season
            return "\n".join(lines) + "\n"
        if plant.cscer is not None and land.model in ("CSCER", "CSCRP"):
            # CER_Output and CRP_Output write the header of the run (HEADER) and their own parts.
            # The title of the file in the first run of a session (CRP_Output also in the run
            # that finds no file), and nothing in a run whose crop wrote nothing.
            # CRP_Output closes the file only after the lines of a crop that reached maturity
            # or its harvest day (`cropsimpy.crops.cscrp.overview`). OVERVIEW.OUT and the
            # alias of AUTPLT and AUTHAR (OUTO) are one unit (GETLUN), so that what these
            # write in the runs after a crop that left it open is in the file, before the
            # lines of the crop of that run.
            written = list(self.file.lines) if self.file is not None else []
            own = plant.cscer.overview_lines()
            if own:
                preamble = plant.cscer.overview_preamble(land.control.run, land.overview_exists)
                written += [*preamble, "", *self.header]
                written += own
                if land.model == "CSCRP":  # (CER_Output closes its own unit)
                    land.overview_open = getattr(plant.cscer.state, "overview_open", False)
            return "\n".join(written) + "\n" if written else ""
        if self.file is not None and self.file.lines:
            return "\n".join(self.file.lines) + "\n"
        return ""

    def _written(self, result: Any) -> set[str]:
        """Return the files that DSSAT-CSM writes in the run, for ``OUTPUT.LST``."""
        # OPNAMES lists the files that exist: those of the runs before of the session too.
        before = self.land.files_written
        written = set(session_files(self.land, before))
        # WARNING and INFO open their files on the first message. VBOSE alone
        # cannot tell whether a file was actually written.
        kinds = {message.kind for message in result.messages}
        for name, kind in (("WARNING.OUT", "WARNING"), ("INFO.OUT", "INFO")):
            if kind in kinds or name in before:
                written.add(name)
            else:
                written.discard(name)
        # CsvOutputs writes the comma-separated files of the crop when the session ends, from
        # the lists of the crop model of its last run: those of this run, were it the last.
        written -= set(CSV_CROP_FILES)
        written |= csv_crop_files(self.land, self.land.csv_crop_lists)
        self.land.files_written = set(written)
        if self.land.switches.fmopt != "C":
            # LAND calls CsvOutputs, which writes every comma-separated file, when the session
            # ends with FMOPT = C: after a run of text files there is none, and the lines of
            # the runs before wait in their lists for a later run that has it.
            written = {name for name in written if not name.endswith(".csv")}
        return written


def _or_missing(value: float | None) -> float:
    return -99.0 if value is None else value


def _population(planting: Any) -> float:
    """Return the plant population of the header: at emergence, or at seeding (``IPPLNT``)."""
    if planting is None:
        return -99.0
    ppoe = _or_missing(planting.ppoe)
    ppop = _or_missing(planting.ppop)
    return ppop if ppoe <= 0.0 and ppop > 0.0 else ppoe


# IPSIM's warning when a sequence leaves out the effects of the mulch (CERES organic matter)
MULCH_WARNING = (
    "Long-term simulation of surface residues may not be accurate",
    "when using Godwin soil organic matter module.  The effects of",
    "a surface mulch layer on runoff and evaporation will not be modeled.",
    "Simulation Options/Methods/Infiltration = 'No mulch effects'",
    "You may want to consider using the Parton (CENTURY) method of",
    "modeling soil organic matter.",
)


def input_messages(land: Any) -> None:
    """Write the warnings of the input module about the experiment of a run.

    They are those of ``IPPLNT`` (a missing row spacing), ``IPSIM`` (a model that does not
    simulate the crop, ``MODELN``; the photosynthesis method; the mulch of a sequence) and
    ``IPRES`` (the incorporation of the residue applications), in that order, dated as the
    input module dates them: before the run has a date (zero). The soil routines of the input
    module (``IPSOIL``, ``IPSLIN``) write theirs from `cropsimpy.soil.soildyn.read_soil`, and
    the weather ones from the weather module.

    ``IPSIM`` stores the switches of the run before it checks anything. The warning of
    ``IPPLNT`` comes before: whether it is written depends on the verbosity of the run before.

    Fortran source: ``InputModule/ipexp.for`` (``IPPLNT``), ``InputModule/IPSIM.for``,
    ``InputModule/PATH.for`` (``MODEL_NAME``) and ``InputModule/IPMAN.for`` (``IPRES``).
    """
    from cropsimpy.core.fortran import f_fmt
    from cropsimpy.core.messages import switches_of, warning
    from cropsimpy.crops.plant import crop_model

    experiment, trt, controls, *_ = land._inputs
    control = land.control
    saved = control.yrdoy
    control.yrdoy = 0  # The input module writes before the run is dated.
    try:
        with switches_of(land.idetl_before):
            planting = experiment.planting(trt.mp)
            model = land.model
            if planting is not None and _or_missing(planting.plrs) <= 0.0 and model != "SCCAN":
                pltpop = _population(planting)
                rowspc = 1.0 / pltpop**0.5 * 100.0 if pltpop > 0.0 else float("inf")
                warning(
                    "IPPLNT",
                    [
                        "Missing row spacing in experiment file.",
                        f"Value set to {f_fmt(rowspc, 8, 1)} cm",
                    ],
                )
        # MODEL_NAME, which IPSIM calls for the model of the experiment and for the one
        # asked for: a model that does not simulate the crop is discarded with a warning
        # (MODELN).
        crop_model(land.crop_code, controls.general.smodel, land.model_argument, warn=True)
        if _upper(controls.methods.photo) == "L" and model not in ("CRGRO", "PRFRM"):
            warning(
                "IPEXP ",
                [
                    "Photosynthesis method (PHOTO in FILEX) has been changed",
                    f'from "L" to "C" for compatibility with crop model, {model[:5]}.',
                ],
            )
        if land.mulch_warning:
            warning("IPSIM ", MULCH_WARNING)
        if land.unnamed is not None:
            filew = os.path.basename(land.unnamed)
            control.errcode = 29  # The run is an aborted one, whatever IPWTH finds later
            warning(
                "IPEXP ",
                [
                    "Weather file not found.",
                    f"  Neither {filew:12s} nor {filew[:4]}.WTH",
                    "  were found in weather or experiment directories.",
                    "Simulation will end.",
                ],
            )
        residue = experiment.residue(trt.mr)
        for number, application in enumerate(
            residue.applications if residue is not None else [], start=1
        ):
            rinp = _or_missing(application.rinp)
            depres = _or_missing(application.rdep)
            head = f"Residue application {number:3d}"
            if rinp < 0.0:
                if depres > 0.0:
                    rinp = 100.0
                    depres = max(depres, 15.0)
                    warning(
                        "IPRES ",
                        [
                            head,
                            "Incorporation percentage not specified, and incorporation depth > 0.",
                            (
                                "Applied residues will be incorporated to a depth of "
                                f"{f_fmt(depres, 5, 1)} cm."
                            ),
                        ],
                    )
                else:
                    rinp = 0.0
                    warning(
                        "IPRES ",
                        [
                            head,
                            (
                                "Neither residue incorporation percentage nor depth specified. "
                                "Applied residues"
                            ),
                            "will remain on surface until a tillage event is specified.",
                        ],
                    )
            if rinp > 0.0 and depres < 15.0:
                depres = max(depres, 15.0)
                warning(
                    "IPRES ",
                    [
                        head,
                        f"Applied residues will be incorporated to a depth of {f_fmt(depres, 5, 1)} cm.",
                    ],
                )
    finally:
        control.yrdoy = saved


def _row_spacing(planting: Any) -> float:
    """Return the row spacing of the header: a missing one from the population (``IPPLNT``)."""
    if planting is None:
        return -99.0
    rowspc = _or_missing(planting.plrs)
    if rowspc <= 0.0:
        pltpop = _population(planting)
        if pltpop > 0.0:
            rowspc = 1.0 / pltpop**0.5 * 100.0
    return rowspc
