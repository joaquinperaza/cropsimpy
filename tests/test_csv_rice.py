"""The output files of CERES-Rice in the comma-separated format (``FMOPT = C``).

``CsvOutputs`` (``Utilities/CsvOuts/csvoutput.f90``) writes the files of the crop for the crop
model of the last run. For CERES-Rice it writes ``plantgro.csv`` alone: the calls that write
``plantn.csv`` and ``evaluate.csv`` for the other CERES models are commented out, and the
lines that ``OPSUM`` kept for ``evaluate.csv`` are lost. ``RI_OPGROW`` writes the nitrogen of
the plant to ``PlantN.OUT`` whatever the format, so that file stays a text file.

``pulu0001_csv_files`` keeps ``PULU0001.RIX`` with ``FMOPT = C`` and the ``OUTPUT.LST`` that
``dscsm048 RICER048 A PULU0001.RIX`` (DSSAT-CSM v4.8.6.4) wrote for it.
"""

from conftest import DATA, INPUTS

from cropsimpy.core.outputs import default_outputs, dssat_outputs
from cropsimpy.core.session import Session
from cropsimpy.crops.genotype import Cultivar, Species
from cropsimpy.io.csvout import CSV_FILES, write_csv
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

CASE = DATA / "pulu0001_csv_files"


def test_rice_writes_plantgro_csv_alone_and_its_nitrogen_as_text():
    experiment = Experiment.from_filex(CASE / "PULU0001.RIX")
    level = experiment.treatment(1)
    session = Session("A", outputs=default_outputs() | set(CSV_FILES))
    (result,) = session.run(
        experiment=experiment,
        treatment=1,
        weather=Weather.from_wth(INPUTS / "PULU0001.WTH"),
        soil=Soil.from_sol(INPUTS / "CERES-RI.SOL", experiment.field(level.fl).id_soil),
        cultivar=Cultivar.from_cul(INPUTS / "RICER048.CUL", experiment.cultivar(level.cu).ingeno),
        ecotype=None,
        species=Species.from_spe(INPUTS / "RICER048.SPE"),
        model="RICER048",
    )
    assert result.output_list == (CASE / "OUTPUT.LST").read_text(encoding="latin-1")
    assert write_csv(result, "plantgro.csv").count("\n") > 100
    assert write_csv(result, "plantn.csv") is None
    assert write_csv(result, "evaluate.csv") is None
    written = dssat_outputs(session.land)
    assert {"plantgro.csv", "PlantN.OUT", "summary.csv", "EnvSum.csv"} <= written
    assert not {"plantn.csv", "evaluate.csv", "Evaluate.OUT", "PlantGro.OUT"} & written
    # The records of the text file are those of the run
    assert len(result.plant_n) > 100 and "GNAD" in result.plant_n[0]
