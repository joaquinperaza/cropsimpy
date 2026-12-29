"""The options of CROPGRO in the run modes of DSSAT-CSM: inputs, comparison and fixtures.

The comma-separated files (``FMOPT = C``), the ozone factor (``DISES = O``), the pod detachment
(``DETACH = Y``) and its stop at the end of the year, the pests of peanut (its own pest file,
with phosphorus and CENTURY), the pests of soybean with phosphorus and the hourly energy balance
(``EVAPO = Z``, with and without a water balance, and where it dries the soil below zero and
DSSAT stops) are compared with the
unmodified DSSAT-CSM 4.8.6.4 in the seasonal, sequence and forecast modes, and alone in mode
``C`` beside the session of mode ``A`` (see "The options of CROPGRO in every run mode" in
``tests/data/README.md``). Run from the repository root, in the development container::

    PYTHONPATH=src:tests python tests/reference/crgro_run_modes.py inputs OUT DSSAT_DATA
    # ... run DSSAT-CSM in every folder of OUT, as the README says ...
    PYTHONPATH=src:tests python tests/reference/crgro_run_modes.py compare OUT [CASE ...]
    PYTHONPATH=src:tests python tests/reference/crgro_run_modes.py pack OUT [CASE ...]

``inputs`` writes a folder per case with the experiment file (``.SNX``, ``.SQX``, ``.FCX`` or
the crop's own), its FileA and FileT, the batch file where the run mode takes one, and the
weather, ecotype and species files that are not DSSAT's. The name of a case ends with its run
mode: ``_a`` and ``_c`` (every treatment of the file in one session, and the last one alone),
``_n`` (seasonal), ``_qg`` and ``_qp`` (a sequence with maize before and after, with the
Godwin and the CENTURY organic matter), ``_y`` (yield forecast) and ``_y0`` (a forecast whose
FileT is dated in the forecast year). ``compare`` runs cropsimpy as DSSAT ran each folder and
compares every output file that DSSAT left in it; ``pack`` stores a case under
``tests/data/crgro_run_modes`` (its inputs and ``outputs.zip``, never a value of cropsimpy).
"""

import copy
import re
import shutil
import sys
from dataclasses import fields, is_dataclass
from datetime import date, timedelta
from functools import cache
from pathlib import Path
from zipfile import ZIP_LZMA, ZipFile, ZipInfo

from conftest import DATA, INPUTS, event_differences
from reference.overview_comparison import compare_overview
from reference.supplemental_reports import message_fields
from reference.validate_soybean import DAILY, SEASONAL, difference, read_reference

from cropsimpy.core.outputs import OUTPUT_FILES
from cropsimpy.core.session import Session, run_model
from cropsimpy.core.simulation import Land
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.csvout import write_csv
from cropsimpy.io.observed import read_observed_text
from cropsimpy.io.out import read_balance_report, read_messages, read_mgmtevent
from cropsimpy.management import Experiment
from cropsimpy.management.experiment import CultivarEntry, Harvest, HarvestEvent, SimulationDates
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

FIXTURES = DATA / "crgro_run_modes"
OPTIONS = DATA / "crgro_options"
MAIZE = 9  # The level of the maize component of a sequence in every section
FALLOW = 8  # That of the fallow
# The treatment that mode C runs alone: the last of the file
LAST = {"ozone": 2, "pestp": 4, "csv": 2, "detach": 2, "peanut": 8, "yearend": 1,
        "zonal": 12, "zdry": 12, "zstop": 2, "zlater": 2, "zfpe": 1, "zrad": 4}  # fmt: skip
# The genotype files of the crops, and those of a case that are not DSSAT's
GENOTYPES = {"MZ": "MZCER048"}
OWN_GENOTYPES = {
    "ozone": OPTIONS / "ozone" / "SBGRO048.ECO",
    "canopy": OPTIONS / "ozone" / "SBGRO048.ECO",
    "detach": OPTIONS / "detach" / "PNGRO048.SPE",
    "yearend": OPTIONS / "detach" / "PNGRO048.SPE",
}
# The comma-separated files that a fixture keeps: those of CROPGRO and of the run. The others
# (weather, soil water, nitrogen, organic matter...) are compared by `compare` and not kept.
KEPT_CSV = {
    "plantgro.csv", "plantn.csv", "plantc.csv", "etphot.csv", "summary.csv", "evaluate.csv",
    "EnvSum.csv",
}  # fmt: skip
BALANCES = (
    "SoilNiBal.OUT", "SoilNoBal.OUT", "SoilWatBal.OUT", "SoilCBal.OUT", "SoilPiBal.OUT",
    "SoilPoBal.OUT", "PlantPBal.OUT",
)  # fmt: skip
NUMBER = r"[-+]?\d+\.\d+"


# ----------------------------------------------------------------------------------------------
# The inputs


def shift(obj, years=0, days=0):
    """Move every date of a record by whole years, or by days."""
    if isinstance(obj, list):
        for i, item in enumerate(obj):
            if isinstance(item, date):
                obj[i] = item.replace(year=item.year + years) + timedelta(days=days)
            else:
                shift(item, years, days)
    elif is_dataclass(obj):
        for f in fields(obj):
            value = getattr(obj, f.name)
            if isinstance(value, date):
                setattr(obj, f.name, value.replace(year=value.year + years) + timedelta(days=days))
            elif isinstance(value, list) or is_dataclass(value):
                shift(value, years, days)


def shift_text(source, target, old, new):
    """Copy a FileA or FileT with the dates of the year ``old`` in the year ``new``."""
    text = source.read_bytes().decode("latin-1")
    text = re.sub(rf"(?<![\d.]){old:02d}(\d\d\d)(?![\d.])", rf"{new:02d}\1", text)
    target.write_bytes(text.encode("latin-1"))


def everything_on(experiment, fmopt="A"):
    """Ask for every output file, every day."""
    for controls in experiment.simulation_controls:
        o = controls.outputs
        o.fname, o.ovvew, o.sumry, o.fropt, o.vbose, o.fmopt = "N", "Y", "Y", 1, "Y", fmopt
        for code in ("grout", "caout", "waout", "niout", "miout", "diout", "chout", "opout"):
            setattr(o, code, "Y")


def write_batch(folder, kind, filex, lines):
    text = f"$BATCH({kind})\n@FILEX{'':87}TRTNO     RP     SQ     OP     CO\n"
    for line in lines:
        text += f"{filex:<92}" + "".join(f" {value:6d}" for value in line) + "\n"
    (folder / "BATCH.v48").write_text(text)


def ozone_weather(dssat, folder, years):
    """UFOZyy01.WTH: UFGAyy01.WTH with a column OZON7 = 2.6 INT(TMAX) - 10, rounded.

    The file of 1978 is that of the mode-A variant (``crgro_options/ozone/UFOZ7801.WTH``), byte
    for byte: the whole degrees of TMAX are what its awk command read under a locale with a
    decimal comma.
    """
    for year in years:
        lines = []
        source = (dssat / "Weather" / f"UFGA{year % 100:02d}01.WTH").read_text("latin-1")
        for number, line in enumerate(source.splitlines()):
            line = line.rstrip()
            if number == 0:
                line = "*WEATHER DATA : OZONE ADDED, Gainesville,Florida,USA"
            elif re.match(r"@ *DATE", line):
                line += "   OZON7"
            elif re.match(r"\d{5} ", line):
                line += f"{int(2.6 * int(float(line[12:18])) - 10 + 0.5):8d}"
            lines.append(line)
        (folder / f"UFOZ{year % 100:02d}01.WTH").write_text("\n".join(lines) + "\n")


class Base:
    """An option as its mode-A variant has it: the experiment, its files and its treatments."""

    def __init__(self, name, filex, crop, treatments, *, station=None, extra=(), ozone=False,
                 fmopt="A", maize="UFGA", nyers=3, ahead=3, members=None, fodat=(8, 15),
                 sequence_years=None, sequence_treatment=None, pests=False, modes="acngpy",
                 harvest=None, mown=None):  # fmt: skip
        self.name, self.filex, self.crop, self.treatments = name, filex, crop, treatments
        self.station, self.extra, self.ozone, self.fmopt = station, extra, ozone, fmopt
        self.maize, self.nyers, self.ahead, self.fodat = maize, nyers, ahead, fodat
        self.members = members if members is not None else ahead
        self.sequence_years = sequence_years if sequence_years is not None else nyers
        self.sequence_treatment = sequence_treatment or treatments[0]
        self.pests = pests
        # The cases to write: a and c (session), n (seasonal), g and p (sequences), y (forecast)
        self.modes = modes
        self.harvest = harvest  # The date of the harvest, if not that of the experiment
        self.mown = mown  # The mass that the mowings of FileT leave, if not 5000 kg/ha

    def experiment(self):
        experiment = Experiment.from_filex(self.filex)
        everything_on(experiment, self.fmopt)
        if self.harvest is not None:
            for level in experiment.harvests:
                for event in level.events:
                    event.hdate = self.harvest
        if self.station:
            for field in experiment.fields:
                field.wsta = self.station  # The file of each year, not a file name
        return experiment

    def year(self):
        return Experiment.from_filex(self.filex).simulation_controls[0].general.sdate.year

    def start(self, out, case):
        folder = out / f"{self.name}_{case}"
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        for path in self.extra:
            shutil.copyfile(path, folder / path.name)
        return folder

    def observed(self, folder, code, years=0, pest_years=None, numbers=None):
        """Copy FileA and FileT beside the experiment, named after it.

        ``years`` moves their dates, and ``pest_years`` those of FileT if they move by another
        number of years. ``numbers`` keeps the lines of one treatment, with another number:
        ``{"A": (3, 2), "T": (3, 1)}``.
        """
        for kind in "AT":
            source = self.filex.with_suffix(f".{self.crop}{kind}")
            if not source.is_file():
                continue
            target = folder / f"{self.filex.stem}.{code}{kind}"
            moved = pest_years if kind == "T" and pest_years is not None else years
            if moved:
                shift_text(source, target, self.year() % 100, (self.year() + moved) % 100)
            else:
                shutil.copyfile(source, target)
            if numbers:
                old, new = numbers[kind]
                lines = []
                for line in target.read_bytes().decode("latin-1").splitlines(keepends=True):
                    first = line[:6].strip()
                    if first.isdigit():
                        if int(first) != old:
                            continue
                        line = f"{new:6d}" + line[6:]
                    lines.append(line)
                target.write_bytes("".join(lines).encode("latin-1"))
            if kind == "T" and self.mown is not None:
                text = target.read_bytes().decode("latin-1")
                target.write_bytes(text.replace(" 5000.", f"{self.mown:5d}.").encode("latin-1"))

    def session(self, out, dssat):
        """Modes A and C: the experiment as it is, with every output."""
        for case in "ac":
            if case not in self.modes:
                continue
            folder = self.start(out, case)
            self.experiment().to_filex(folder / self.filex.name)
            self.observed(folder, self.crop)
            if self.ozone:
                ozone_weather(dssat, folder, [self.year(), self.year() + 1])

    def seasonal(self, out, dssat):
        folder = self.start(out, "n")
        experiment = self.experiment()
        for controls in experiment.simulation_controls:
            controls.general.nyers = self.nyers
        name = f"{self.filex.stem}.SNX"
        experiment.name = experiment.name[:8] + "SN"
        experiment.to_filex(folder / name)
        self.observed(folder, "SN")
        write_batch(folder, "SEASONAL", name, [(t, 1, 0, 0, 0) for t in self.treatments])
        if self.ozone:
            ozone_weather(dssat, folder, range(self.year(), self.year() + self.nyers + 1))

    def forecast(self, out, dssat, case="y", pest_years=None):
        """The experiment moved ``ahead`` years, with the years before as the ensemble."""
        folder = self.start(out, case)
        experiment = self.experiment()
        shift(experiment, self.ahead)
        year = self.year() + self.ahead
        for controls in experiment.simulation_controls:
            controls.general.nyers = self.members
            controls.simdates = SimulationDates(fodat=date(year, *self.fodat))
        name = f"{self.filex.stem}.FCX"
        experiment.name = experiment.name[:8] + "FC"
        experiment.to_filex(folder / name)
        self.observed(folder, "FC", self.ahead, pest_years)
        write_batch(folder, "FORECAST", name, [(t, 1, 0, 0, 0) for t in self.treatments])
        if self.ozone:
            ozone_weather(dssat, folder, range(year - self.members, year + 2))

    def sequence(self, out, dssat, mesom, first=False, metmp=None):
        """Maize, then the treatment of the option, and so on over the years.

        With ``first`` the treatment of the option comes first, and then the maize (``_qf``):
        the runs of a sequence keep the methods of the first one, among them the
        evapotranspiration method. With ``metmp`` both have that soil temperature method
        (``_qe``: ``E``, that of EPIC).
        """
        folder = self.start(out, ("qe" if metmp else "qf") if first else "q" + mesom.lower())
        experiment = self.experiment()
        entry = copy.deepcopy(experiment.treatment(self.sequence_treatment))
        own = experiment.simulation_control(entry.sm)
        year = self.year()
        if self.maize == "UFGA":
            # The irrigated maize of UFGA8201.MZX (treatment 4), sown on February 26
            source = Experiment.from_filex(DATA / "ufga8201_century_sequence" / "UFGA8201.SQX")
            line = source.treatments[0]
            sown, start, irrigation = date(year, 2, 26), date(year, 2, 25), None
        else:
            # The maize of GHWA0401.MZX (treatment 4), sown in the dry season of the year of
            # the peanut (January 20) and irrigated automatically: the weather file of 2002
            # ends on December 29, and a sequence cannot go from 2002 into 2003.
            source = Experiment.from_filex(INPUTS / "GHWA0401.MZX")
            line = source.treatment(4)
            sown, start, irrigation = date(year, 1, 20), date(year, 1, 1), "A"
        shift(source, days=(sown - source.planting(line.mp).pdate).days)
        cultivar = copy.deepcopy(source.cultivar(line.cu))
        planting = copy.deepcopy(source.planting(line.mp))
        controls = copy.deepcopy(source.simulation_control(line.sm))
        cultivar.level = planting.level = controls.level = MAIZE
        experiment.cultivars.append(cultivar)
        experiment.plantings.append(planting)
        maize = copy.deepcopy(entry)
        maize.r, maize.tname, maize.cu, maize.mp, maize.sm = 1, "Maize", MAIZE, MAIZE, MAIZE
        maize.mi = maize.mf = maize.mr = maize.mc = maize.mt = maize.me = maize.mh = 0
        for code, section in (("mi", "irrigation"), ("mf", "fertilizer")):
            level = getattr(source, section)(getattr(line, code))
            if level is not None:
                level = copy.deepcopy(level)
                level.level = MAIZE
                getattr(experiment, section + "s").append(level)
                setattr(maize, code, MAIZE)
        controls.general.nyers = self.sequence_years
        controls.general.sdate = start
        if irrigation is not None:
            controls.management.irrig = irrigation
        controls.management.harvs = "M"
        for code in ("phosp", "potas", "till"):
            setattr(controls.options, code, getattr(own.options, code))
        controls.outputs = copy.deepcopy(own.outputs)
        controls.methods.mesom = own.methods.mesom = mesom
        if metmp:
            controls.methods.metmp = own.methods.metmp = metmp
        entry.n, entry.r, entry.o, entry.sa = 1, 2, 1, 0
        maize.n, maize.o = 1, 1
        experiment.treatments = [maize, entry]
        experiment.simulation_controls = [controls, own]
        if first:
            entry.r, maize.r = 1, 2
            own.general.nyers = self.sequence_years
            experiment.treatments = [entry, maize]
            experiment.simulation_controls = [own, controls]
        name = f"{self.filex.stem}.SQX"
        experiment.name = experiment.name[:8] + "SQ"
        experiment.to_filex(folder / name)
        # The measurements of the treatment: FileT under the number of the treatment of the
        # sequence (1: IPPROG), FileA under that of the component (2: TRT_ROT of OPHARV)
        numbers = {"A": (self.sequence_treatment, entry.r), "T": (self.sequence_treatment, 1)}
        self.observed(folder, "SQ", numbers=numbers)
        write_batch(folder, "SEQUENCE", name, [(1, 1, 1, 0, 0), (1, 1, 2, 0, 0)])
        if self.ozone:
            ozone_weather(dssat, folder, range(year, year + self.sequence_years + 2))

    def rotation(self, out, dssat, second):
        """The treatment of the option every year (``_qs``), with a fallow after it (``_qw``)
        or with the same crop after it, with the canopy photosynthesis (``_qx``, ``_qh``).

        The first run of these sequences is the option's, whose methods the others keep: the
        crop again a year later, from the day after its harvest, a fallow until March (with
        ``MESEV = S`` in every run, whose ET.OUT has the root water uptake), or the crop again
        on January 20 with ``PHOTO = C``, which is its own (the evapotranspiration method is
        that of the first run). In ``_qh`` that crop is harvested the day after it is sown and
        the daily files are written every seven days: its season ends without leaves on a
        day that is not printed.
        """
        folder = self.start(out, "q" + second)
        experiment = self.experiment()
        entry = copy.deepcopy(experiment.treatment(self.sequence_treatment))
        own = experiment.simulation_control(entry.sm)
        own.general.nyers = self.sequence_years
        own.methods.mesom = "G"
        entry.n, entry.r, entry.o, entry.sa = 1, 1, 1, 0
        experiment.treatments = [entry]
        experiment.simulation_controls = [own]
        lines = [(1, 1, 1, 0, 0)]
        if second == "w":
            fallow = copy.deepcopy(entry)
            fallow.r, fallow.tname, fallow.cu, fallow.sm, fallow.mh = 2, "Fallow", *[FALLOW] * 3
            fallow.ic = fallow.mp = fallow.mi = fallow.mf = fallow.mr = 0
            fallow.mc = fallow.mt = fallow.me = 0
            experiment.cultivars.append(
                CultivarEntry(level=FALLOW, cr="FA", ingeno="IB0001", cname="-99")
            )
            end = HarvestEvent(hdate=date(self.year() + 1, 3, 1), hstg="GS000", hpc=100.0, hbpc=0.0)
            experiment.harvests.append(Harvest(level=FALLOW, events=[end]))
            controls = copy.deepcopy(own)
            controls.level = FALLOW
            controls.methods.photo, controls.methods.evapo = "C", "R"
            controls.options.symbi = "N"
            controls.management.harvs = "R"
            own.methods.mesev = controls.methods.mesev = "S"
            experiment.treatments.append(fallow)
            experiment.simulation_controls.append(controls)
            lines.append((1, 1, 2, 0, 0))
        if second in "xh":
            again = copy.deepcopy(entry)
            again.r, again.tname, again.sm, again.mp = 2, "Canopy photosynthesis", FALLOW, FALLOW
            again.ic = again.mf = 0
            planting = copy.deepcopy(experiment.planting(entry.mp))
            planting.level, planting.pdate = FALLOW, date(self.year() + 1, 1, 20)
            experiment.plantings.append(planting)
            controls = copy.deepcopy(own)
            controls.level = FALLOW
            controls.methods.photo, controls.methods.evapo = "C", "R"
            if second == "h":
                end = HarvestEvent(hdate=planting.pdate + timedelta(days=1), hstg="GS000",
                                   hpc=100.0, hbpc=0.0)  # fmt: skip
                experiment.harvests.append(Harvest(level=FALLOW, events=[end]))
                again.mh = FALLOW
                controls.management.harvs = "R"
                own.outputs.fropt = controls.outputs.fropt = 7
            experiment.treatments.append(again)
            experiment.simulation_controls.append(controls)
            lines.append((1, 1, 2, 0, 0))
        name = f"{self.filex.stem}.SQX"
        experiment.name = experiment.name[:8] + "SQ"
        experiment.to_filex(folder / name)
        numbers = {"A": (self.sequence_treatment, 1), "T": (self.sequence_treatment, 1)}
        self.observed(folder, "SQ", numbers=numbers)
        write_batch(folder, "SEQUENCE", name, lines)
        if self.ozone:
            ozone_weather(dssat, folder, range(self.year(), self.year() + self.sequence_years + 2))

    def all(self, out, dssat):
        if "a" in self.modes or "c" in self.modes:
            self.session(out, dssat)
        if "n" in self.modes:
            self.seasonal(out, dssat)
        for mesom in "GP":
            if mesom.lower() in self.modes:
                self.sequence(out, dssat, mesom)
        if "f" in self.modes:
            self.sequence(out, dssat, "G", first=True)
        if "e" in self.modes:
            self.sequence(out, dssat, "G", first=True, metmp="E")
        for second in "swxh":
            if second in self.modes:
                self.rotation(out, dssat, second)
        if "y" not in self.modes:
            return
        if self.pests:
            # IPPROG moves the dates of FileT by MULTI - 1 years, and MULTI is 0 in a forecast
            # of several years: the pests of a FileT dated in the forecast year come a year
            # early and none is applied (y0); dated a year later they are (y).
            self.forecast(out, dssat, "y", self.ahead + (1 if self.members > 1 else 0))
            self.forecast(out, dssat, "y0")
        else:
            self.forecast(out, dssat)


def bases(dssat):
    """The options, from their mode-A variants (``crgro_options``) and DSSAT's examples."""
    species = OPTIONS / "detach" / "PNGRO048.SPE"
    return [
        Base("ozone", OPTIONS / "ozone/UFGA7801/UFGA7801.SBX", "SB", [1, 2],
             extra=[OPTIONS / "ozone/SBGRO048.ECO"], ozone=True),
        Base("pestp", OPTIONS / "pests_phosphorus/UFGA7802/UFGA7802.SBX", "SB", [1, 3],
             station="UFGA", sequence_treatment=3, pests=True),
        Base("csv", dssat / "Soybean/UFGA7801.SBX", "SB", [1, 2], fmopt="C"),
        Base("detach", OPTIONS / "detach/UFGA7901/UFGA7901.PNX", "PN", [1, 2], extra=[species]),
        Base("peanut", dssat / "Peanut/GHWA0305.PNX", "PN", [1, 8], station="GHWA",
             maize="GHWA", nyers=2, ahead=1, members=2, sequence_years=1, pests=True),
        Base("yearend", OPTIONS / "detach_year_end/GHWA0305/GHWA0305.PNX", "PN", [1],
             station="GHWA", extra=[species], maize="GHWA", nyers=2, ahead=1, members=1,
             sequence_years=2, fodat=(10, 27)),
        # The comma-separated files of the peanut with pests, phosphorus and CENTURY
        Base("pcsv", dssat / "Peanut/GHWA0305.PNX", "PN", [1, 8], station="GHWA", fmopt="C",
             maize="GHWA", nyers=2, sequence_years=1, modes="np"),
        # The ozone with the canopy photosynthesis (PHOTO = C)
        Base("canopy", OPTIONS / "ozone_canopy/UFGA7801/UFGA7801.SBX", "SB", [1, 2],
             extra=[OPTIONS / "ozone/SBGRO048.ECO"], ozone=True, modes="ngy"),
        # The pest file of a third crop: the mowing of brachiaria (CCQU7901.BRX harvested in
        # May 1980 instead of 1982, for three seasons of the weather of 1979 to 1982, and mown
        # to 1000 kg/ha instead of 5000, which the crop of the first months does not reach)
        Base("brach", DATA / "crgro/BR/CCQU7901/CCQU7901.BRX", "BR", [1, 4], modes="n",
             harvest=date(1980, 5, 4), mown=1000),
        # The hourly energy balance (EVAPO = Z): the beans of CCPA8629.BNX with the water
        # balance and without it (the last treatment alone and the seasonal runs), and the
        # soybean of UFGA7801.SBX, whose top layer the evaporation of the energy balance dries
        # below zero (DSSAT stops). In the sequences the beans come after the maize (g: every
        # run keeps the method of the first one, the maize's), before it (f: the maize goes
        # back to Priestley-Taylor's method and DSSAT stops in the soil temperature, which
        # never started), every year (s), before a fallow (w) and before the beans again with
        # the canopy photosynthesis (x: the energy balance without the leaf photosynthesis).
        Base("zonal", OPTIONS / "energy_balance/CCPA8629/CCPA8629.BNX", "BN", [1, 12],
             station="CCPA", sequence_treatment=12, fodat=(10, 15), modes="acngyfeswxh"),
        Base("zdry", OPTIONS / "energy_balance_dry/CCPA8629/CCPA8629.BNX", "BN", [1, 12],
             station="CCPA", modes="cn"),
        Base("zstop", OPTIONS / "energy_balance_stop/UFGA7801/UFGA7801.SBX", "SB", [1, 2],
             station="UFGA", modes="acny"),
        # The beans of UFGA8601.BNX: the first treatment ends and the second one stops
        Base("zlater", OPTIONS / "energy_balance_stop_later/UFGA8601/UFGA8601.BNX", "BN", [1, 2],
             modes="a"),
        # The soybean of OHWO8801.SBX: a floating point exception in the energy balance
        Base("zfpe", OPTIONS / "energy_balance_fpe/OHWO8801/OHWO8801.SBX", "SB", [1], modes="a"),
        # The peanut of UFMA8301.PNX: a day with more PAR than solar radiation (RADABS stops)
        Base("zrad", OPTIONS / "energy_balance_radiation/UFMA8301/UFMA8301.PNX", "PN", [1, 4],
             modes="a"),
    ]  # fmt: skip


# ----------------------------------------------------------------------------------------------
# cropsimpy, as DSSAT ran a folder


class Resolver:
    """The soil, weather and genotype of a case, from the inputs of the tests."""

    def __init__(self, folder):
        self.folder = folder
        self.base = folder.name.rpartition("_")[0]

    @cache  # noqa: B019 - one resolver per case
    def profiles(self):
        found = {}
        paths = [*INPUTS.glob("*.SOL"), *INPUTS.glob("soybean/Soil/*.SOL")]
        for path in sorted(paths) + sorted(INPUTS.glob("crgro/Soil/*.SOL")):
            for line in path.read_text(encoding="latin-1").splitlines():
                if line.startswith("*") and not line.upper().startswith("*SOILS"):
                    found[line[1:11].strip()] = path
        return found

    @cache  # noqa: B019
    def soil(self, code):
        return Soil.from_sol(self.profiles()[code], code)

    @cache  # noqa: B019
    def weather(self, station):
        """Every file of the station (one per year); those of the case first."""
        station = station[:4]
        paths = {}
        # The ozone weather: 1978 with the mode-A variant, the later years with the fixtures
        roots = (
            INPUTS / "soybean" / "Weather", INPUTS / "crgro" / "Weather", OPTIONS / "ozone",
            FIXTURES, self.folder,
        )  # fmt: skip
        for root in roots:
            for path in sorted(root.glob(f"{station}[0-9][0-9]01.WTH")):
                yy = int(path.name[4:6])
                paths[(1900 if yy > 35 else 2000) + yy] = path
        return Weather.from_wth(*(paths[year] for year in sorted(paths)))

    @cache  # noqa: B019
    def genotype(self, crop, ingeno):
        name = GENOTYPES.get(crop, f"{crop}GRO048")

        def path(suffix):
            own = OWN_GENOTYPES.get(self.base)
            if own is not None and own.name == f"{name}.{suffix}":
                return own
            return INPUTS / f"{name}.{suffix}"

        cultivar = Cultivar.from_cul(path("CUL"), ingeno)
        ecotype = Ecotype.from_eco(path("ECO"), cultivar.eco)
        return cultivar, ecotype, Species.from_spe(path("SPE"))

    def of_entry(self, entry):
        if entry is None or (entry.cr or "").upper() == "FA":
            return (None, None, None)
        return self.genotype(entry.cr.upper(), entry.ingeno)


class Results(list):
    """The results of the runs of a case, and the number of the run that stopped (or None)."""

    stopped = None
    error = None
    yrdoy = None
    phase = None


def read_batch(folder):
    path = folder / "BATCH.v48"
    if not path.is_file():
        return None
    return [
        tuple(int(x) for x in line[92:].split())
        for line in path.read_text().splitlines()[2:]
        if line.strip()
    ]


def filex_of(folder):
    (path,) = [p for p in folder.iterdir() if re.fullmatch(r".{8}\.[A-Z]{2}X", p.name)]
    return path


def run_mode(name):
    """The run mode of a case, from its name: ``ozone_qg`` is ``Q``."""
    return name.rpartition("_")[2][0].upper()


def run(folder, outputs=None):
    """Run cropsimpy as DSSAT ran the folder; a run that stops leaves what it had written."""
    name = folder.name
    mode = run_mode(name)
    treatments = [LAST[name.rpartition("_")[0]]] if mode == "C" else None
    reached = {}
    results = Results()
    land_run = Land.run

    def recording(land, phase, result):
        reached.update(result=result, yrdoy=land.yrdoy, phase=phase.name, land=land)
        return land_run(land, phase, result)

    Land.run = recording
    try:
        _run(folder, mode, treatments, results, outputs)
    except (IndexError, ValueError, FileNotFoundError, KeyError, ArithmeticError) as error:
        # DSSAT stopped here too: the daily files have the days before
        partial = reached.get("result")
        if partial is not None and all(partial is not result for result in results):
            # PlantP.OUT: the lines of OpPlantP, which the result takes at the end of the season
            op = getattr(reached["land"], "plantp_op", None)
            if op is not None and not partial.plant_p:
                partial.plant_p = op.records
            results.append(partial)
        results.stopped = len(results)
        # (An error before the first phase of the first run has no day.)
        results.error, results.yrdoy, results.phase = (
            error,
            reached.get("yrdoy"),
            reached.get("phase"),
        )
    finally:
        Land.run = land_run
    return results


def _run(folder, mode, treatments, results, outputs):
    filex = filex_of(folder)
    experiment = Experiment.from_filex(filex)
    resolver = Resolver(folder)
    rows = read_batch(folder)
    if treatments is None:
        treatments = [row[0] for row in rows] if rows else [t.n for t in experiment.treatments]
    session = Session(mode, outputs=set(OUTPUT_FILES) if outputs is None else outputs)
    file_t = filex.with_suffix(filex.suffix[:-1] + "T")
    observed_daily = read_observed_text(file_t) if file_t.is_file() else None
    if mode == "Q":
        # As `simulate_sequence`, with the FileA of the experiment for the components that do
        # not look for it themselves (CERES-Maize)
        entries = [t for t in experiment.treatments if t.n == treatments[0]]
        field = experiment.field(entries[0].fl)
        file_a = filex.with_suffix(filex.suffix[:-1] + "A")
        observed = read_observed_text(file_a) if file_a.is_file() else None
        k = 0
        while True:
            entry = entries[k % len(entries)]
            cultivar, ecotype, species = resolver.of_entry(experiment.cultivar(entry.cu))
            crgro = (run_model(experiment, entry) or "").startswith("CRGRO")
            results += session.run(
                experiment, entry.n, entry.r, weather=resolver.weather(field.wsta),
                soil=resolver.soil(field.id_soil), cultivar=cultivar, ecotype=ecotype,
                species=species, observed=None if crgro else observed,
            )  # fmt: skip
            k += 1
            if session.sequence_done:
                return
    for number in treatments:
        entry = experiment.treatment(number)
        field = experiment.field(entry.fl)
        cultivar, ecotype, species = resolver.of_entry(experiment.cultivar(entry.cu))
        results += session.run(
            experiment, number, weather=resolver.weather(field.wsta),
            soil=resolver.soil(field.id_soil), cultivar=cultivar, ecotype=ecotype,
            species=species, observed_daily=observed_daily,
        )  # fmt: skip


# ----------------------------------------------------------------------------------------------
# The comparison of every output file


def _crop(result):
    try:
        return result.summary["CR"]
    except (KeyError, TypeError, AttributeError):
        return None  # A run that stopped has no summary


def _daily(name, tables, results, out):
    """The tables of a daily file, in their order, against the lines of the runs in theirs."""
    expected = [row for run in sorted(tables) if name in tables[run] for row in tables[run][name]]
    actual = [row for result in results for row in getattr(result, DAILY[name])]
    compared, found = 0, []
    if len(expected) != len(actual):
        found.append(f"{len(expected)} lines in DSSAT, {len(actual)} in cropsimpy")
    for number, (reference, row) in enumerate(zip(expected, actual), 1):
        for code, text in reference.items():
            status, _, _ = difference(text, row.get(code), code)
            if status == "overflow":
                continue
            compared += 1
            if status != "match":
                day = f"{reference.get('YEAR')}-{reference.get('DOY')}"
                found.append(
                    f"line {number} {day} {code}: DSSAT {text}, cropsimpy {row.get(code)} "
                    f"({status})"
                )
    out[name + ".OUT"] = (compared, found)


def _seasonal(name, tables, results, out):
    attribute = SEASONAL[name]
    by_run = {result.run: result for result in results}
    compared, found = 0, []
    runs = [run for run in sorted(tables) if name in tables[run]]
    have = [result.run for result in results if getattr(result, attribute, None)]
    if name != "Evaluate" and runs != have:
        found.append(f"runs {runs} in DSSAT, {have} in cropsimpy")
    for number in runs:
        expected = tables[number][name]
        result = by_run.get(number)
        actual = getattr(result, attribute, None) if result is not None else None
        if not actual:
            found.append(f"run {number}: nothing in cropsimpy")
            continue
        if name == "SoilNBalSum":
            # SoilNBalSum takes its first columns from the header of the run
            actual = {
                "Run": result.run, "TN": expected["TN"], "CR": result.summary["CR"],
                "FILEX": expected["FILEX"], **actual,
            }  # fmt: skip
        for code, text in expected.items():
            status, _, _ = difference(text, actual.get(code), code)
            if status == "overflow":
                continue
            compared += 1
            if status != "match":
                found.append(
                    f"run {number} {code}: DSSAT {text}, cropsimpy {actual.get(code)} ({status})"
                )
    out[name + ".OUT"] = (compared, found)


def _balance(name, folder, results, out, stopped):
    attribute = OUTPUT_FILES[name].attribute
    reports = read_balance_report(folder / name)
    have = [result for result in results if getattr(result, attribute, None)]
    if stopped is not None and len(reports) == len(have) + 1:
        reports = reports[: len(have)]  # The report of the run that stopped: a header
    compared, found = 0, []
    if len(reports) != len(have):
        found.append(f"{len(reports)} reports in DSSAT, {len(have)} in cropsimpy")
    for report, result in zip(reports, have):
        actual = getattr(result, attribute)
        if report.run != result.run:
            found.append(f"report of run {report.run} in DSSAT, {result.run} in cropsimpy")
        rows = actual["daily"]
        if len(report.rows) != len(rows):
            found.append(f"run {report.run}: {len(report.rows)} daily lines, {len(rows)}")
        for i, (row, simulated) in enumerate(zip(report.rows, rows)):
            for key, text in row.items():
                compared += 1
                if difference(text, simulated.get(key), key)[0] != "match":
                    found.append(
                        f"run {report.run} line {i} {key}: DSSAT {text}, "
                        f"cropsimpy {simulated.get(key)}"
                    )
        season = actual["season"].rstrip().removesuffix("*" * 80).rstrip().splitlines()
        if len(report.season) != len(season):
            found.append(f"run {report.run}: {len(report.season)} lines, {len(season)}")
        for line, got in zip(report.season, season):
            if re.sub(NUMBER, "", line).split() != re.sub(NUMBER, "", got).split():
                found.append(f"run {report.run}: DSSAT {line!r}, cropsimpy {got!r}")
                continue
            compared += 1
            for x, y in zip(re.findall(NUMBER, line), re.findall(NUMBER, got)):
                compared += 1
                if difference(x, y)[0] != "match":
                    found.append(f"run {report.run}: DSSAT {line!r}, cropsimpy {got!r}")
    out[name] = (compared, found)


def _fields(message):
    # The batch file (FILEB) is not an input of a cropsimpy session
    number, errkey, yrdoy, lines = message_fields(message)
    lines = ["FILEB  =" if line.startswith("FILEB  =") else line for line in lines]
    return number, errkey, yrdoy, lines


def _messages(kind, folder, results, out, notes):
    path = folder / f"{kind}.OUT"
    expected = [_fields(m) for m in read_messages(path)]
    actual = [_fields(m) for result in results for m in result.messages if m.kind == kind]
    found = []
    # A known difference of CERES-Maize with phosphorus, not of CROPGRO: the note of
    # RootSoilVol (RTSOLV) comes with the initialization of the model, before the notes of the
    # weather and the soil in the first run and dated a day early in the later runs of a
    # sequence. The notes themselves, run by run, must be DSSAT's.
    maize = {result.run for result in results if _crop(result) == "MZ"}

    def apart(messages):
        return [m for m in messages if m[1] == "RTSOLV" and m[0] in maize]

    known, ours = apart(expected), apart(actual)
    if known or ours:
        if [(m[0], m[3]) for m in known] != [(m[0], m[3]) for m in ours]:
            found.append(f"the RTSOLV notes of maize differ: {known} / {ours}")
        expected = [m for m in expected if m not in known]
        actual = [m for m in actual if m not in ours]
        notes.append(f"{path.name}: {len(known)} RTSOLV notes of maize compared apart")
    if len(expected) != len(actual):
        found.append(f"{len(expected)} messages in DSSAT, {len(actual)} in cropsimpy")
    for number, (x, y) in enumerate(zip(expected, actual), 1):
        if x != y:
            found.append(f"message {number}: DSSAT {x}, cropsimpy {y}")
    out[path.name] = (len(expected) + len(known), found)


def _overview(path, results, out, stopped):
    text = "".join(result.overview for result in results)
    reference = path.read_text(encoding="latin-1")
    if stopped is not None and reference.count("*RUN ") < stopped:
        # DSSAT stopped before the header of the run (in its first rates)
        text = text.rstrip("\n") + "\n" if text else ""
    elif stopped is not None:
        # DSSAT wrote the header of the run that stopped: cut it, from its line of the version
        lines = reference.splitlines(keepends=True)
        start = max(i for i, line in enumerate(lines) if line.startswith("*RUN "))
        while start > 0 and not lines[start].startswith("*DSSAT Cropping System Model"):
            start -= 1
        while start > 0 and not lines[start - 1].strip():
            start -= 1
        reference = "".join(lines[:start]).rstrip("\n") + "\n" if stopped > 1 else ""
        text = text.rstrip("\n") + "\n" if text else ""
    found = []
    if reference or text:
        try:
            runs = reference.count("*RUN ")
            found = [
                f"{key}: DSSAT {a!r}, cropsimpy {b!r}"
                for key, (a, b) in compare_overview(path.parent.name, reference, text, runs).items()
            ]
        except (AssertionError, ValueError):
            lines = (len(reference.splitlines()), len(text.splitlines()))
            runs = (reference.count("*RUN "), text.count("*RUN "))
            found = [f"{lines} lines and {runs} runs in DSSAT and in cropsimpy"]
    out["OVERVIEW.OUT"] = (len(reference.splitlines()), found)


def _csv(path, results, out):
    found = []
    try:
        produced = write_csv(results, path.name)
    except ValueError as error:
        produced = None
        found.append(f"ValueError: {error}")
    if produced is None:
        out[path.name] = (0, [*found, "not written by cropsimpy"])
        return
    a, b = path.read_text("latin-1").splitlines(), produced.splitlines()
    if len(a) != len(b):
        found.append(f"{len(a)} lines in DSSAT, {len(b)} in cropsimpy")
    compared = 0
    for number, (x, y) in enumerate(zip(a, b), 1):
        compared += x.count(",") + 1
        if x != y:
            found.append(f"line {number}: DSSAT {x!r}, cropsimpy {y!r}")
    out[path.name] = (compared, found)


def compare(folder, results):
    """Compare every output file of DSSAT in a folder with the results of cropsimpy.

    Returns ``(files, notes, other)``: for each file the number of fields (or lines, or
    messages) compared and the description of every difference; what was set apart; and the
    output files of the folder that have no comparison. Numbers agree at the precision that
    DSSAT printed, with no tolerance (`reference.validate_soybean.difference`); the overview and
    the comma-separated files are DSSAT's text.

    In a case that stopped (``results.stopped``), DSSAT left the header of the run that stopped
    in ``OVERVIEW.OUT``, in ``PlantPBal.OUT`` and in the summaries of the balances, and the
    first line (``INIT``) of ``SoilPBalSum.OUT``, which a run of cropsimpy that stops does not
    give: they are left out.
    """
    folder = Path(folder)
    stopped = getattr(results, "stopped", None)
    out, notes = {}, []
    if stopped is not None:
        notes.append(f"run {stopped} stopped: the headers that DSSAT left of it are not compared")
    tables = read_reference(folder)
    names = set()
    for number in tables:
        names |= set(tables[number])
    for name in sorted(names):
        (_daily if name in DAILY else _seasonal)(name, tables, results, out)
    for name in BALANCES:
        if (folder / name).is_file():
            _balance(name, folder, results, out, stopped)
    for kind in ("WARNING", "INFO"):
        if (folder / f"{kind}.OUT").is_file():
            _messages(kind, folder, results, out, notes)
    if (folder / "OVERVIEW.OUT").is_file():
        _overview(folder / "OVERVIEW.OUT", results, out, stopped)
    path = folder / "OUTPUT.LST"
    if path.is_file():
        a = [line.rstrip() for line in path.read_text("latin-1").splitlines()]
        b = [line.rstrip() for line in results[-1].output_list.splitlines()]
        found = [] if len(a) == len(b) else [f"{len(a)} lines in DSSAT, {len(b)} in cropsimpy"]
        found += [
            f"line {n}: DSSAT {x!r}, cropsimpy {y!r}"
            for n, (x, y) in enumerate(zip(a, b), 1)
            if x != y
        ]
        out["OUTPUT.LST"] = (len(a), found)
    path = folder / "RunList.OUT"
    if path.is_file():
        a = [line.split() for line in path.read_text("latin-1").splitlines()[1:] if line.strip()]
        b = [list(map(str, result.run_list.values())) for result in results if result.run_list]
        found = [] if len(a) == len(b) else [f"{len(a)} lines in DSSAT, {len(b)} in cropsimpy"]
        found += [
            f"line {n}: DSSAT {x}, cropsimpy {y}" for n, (x, y) in enumerate(zip(a, b), 1) if x != y
        ]
        out["RunList.OUT"] = (sum(map(len, a)), found)
    path = folder / "MgmtEvent.OUT"
    if path.is_file():
        expected = read_mgmtevent(path)
        if stopped is not None and len(expected) == stopped and not expected[-1]:
            del expected[-1]  # The header of a run that stopped before its first event
        have = [result.management_events for result in results if result.management_events]
        found = []
        if len(expected) != len(have):
            found.append(f"{len(expected)} runs in DSSAT, {len(have)} in cropsimpy")
        for number, (x, y) in enumerate(zip(expected, have), 1):
            found += [f"table {number}: {issue}" for issue in event_differences(x, y)]
        out["MgmtEvent.OUT"] = (sum(map(len, expected)), found)
    path = folder / "SoilPBalSum.OUT"
    if path.is_file():
        lines = path.read_text().splitlines()
        header = next(line[1:].split() for line in lines if line.startswith("@Run"))
        rows = [line.split() for line in lines if line.strip() and line.strip()[0].isdigit()]
        if stopped is not None:
            rows = [row for row in rows if int(row[0]) != stopped]
        actual = [row for result in results for row in result.p_balance_summary]
        found = []
        if len(rows) != len(actual):
            found.append(f"{len(rows)} lines in DSSAT, {len(actual)} in cropsimpy")
        compared = 0
        for row, got in zip(rows, actual):
            for key, text in zip(header, row):
                compared += 1
                if difference(text, got.get(key), key)[0] != "match":
                    found.append(f"{key}: DSSAT {text}, cropsimpy {got.get(key)}")
        out["SoilPBalSum.OUT"] = (compared, found)
    written = sorted(folder.glob("*.csv"))
    for path in written:
        _csv(path, results, out)
    if written:
        # cropsimpy writes no file of CROPGRO or of the run that DSSAT did not write: no
        # plantc.csv in a session that ends with a run of another model
        found = []
        for name in sorted(KEPT_CSV - {path.name for path in written}):
            try:
                if write_csv(results, name) is not None:
                    found.append(f"{name}: written by cropsimpy and not by DSSAT")
            except ValueError:
                pass  # A file of a process that the runs do not simulate
        out["no other csv"] = (len(KEPT_CSV), found)
    other = [
        p.name
        for p in sorted(folder.iterdir(), key=lambda p: p.name)
        if p.suffix in (".OUT", ".csv", ".LST") and p.name not in out
    ]
    return out, notes, other


# ----------------------------------------------------------------------------------------------
# The fixtures


def pack(runs, name):
    """Store a case: its inputs and the output files of DSSAT (``outputs.zip``)."""
    source = runs / name
    target = FIXTURES / name
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    for path in sorted(source.iterdir()):
        inputs = re.fullmatch(r".{8}\.[A-Z]{2}[XAT]", path.name) and path.suffix != ".OUT"
        if inputs or path.name == "BATCH.v48":
            shutil.copyfile(path, target / path.name)
        elif re.fullmatch(r"UFOZ\d{4}\.WTH", path.name) and path.name != "UFOZ7801.WTH":
            # The ozone weather of the years after 1978, once for every case
            shutil.copyfile(path, FIXTURES / path.name)
    with ZipFile(target / "outputs.zip", "x", compression=ZIP_LZMA) as archive:
        for path in sorted(source.iterdir()):
            kept = path.suffix in (".OUT", ".LST") or path.name in KEPT_CSV
            if kept and path.name != "Version.OUT":
                archive.writestr(ZipInfo(path.name), path.read_bytes(), compress_type=ZIP_LZMA)


def unpack(name, folder):
    """Put a stored case in a folder as DSSAT left it, and return the folder."""
    target = Path(folder) / name
    shutil.copytree(FIXTURES / name, target)
    with ZipFile(target / "outputs.zip") as archive:
        archive.extractall(target)
    (target / "outputs.zip").unlink()
    return target


def main(arguments):
    command, out = arguments[0], Path(arguments[1])
    if command == "inputs":
        for base in bases(Path(arguments[2])):
            base.all(out, Path(arguments[2]))
        return 0
    names = arguments[2:] or sorted(p.name for p in out.iterdir() if p.is_dir())
    bad = 0
    for name in names:
        if command == "pack":
            pack(out, name)
            continue
        results = run(out / name)
        files, notes, other = compare(out / name, results)
        differing = {file: found for file, (_, found) in files.items() if found}
        total = sum(compared for compared, _ in files.values())
        stop = f", stopped on {results.yrdoy} ({results.phase})" if results.stopped else ""
        print(f"{name}: {len(files)} files, {total} fields, {len(differing)} differ{stop}")
        for note in notes:
            print("   note:", note)
        if other:
            print("   not compared:", other)
        for file, found in differing.items():
            print(f"   {file}: {len(found)} differences; the first: {found[0][:300]}")
        bad += len(differing)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
