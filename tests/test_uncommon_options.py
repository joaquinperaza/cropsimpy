"""Options that no experiment of DSSAT uses, or uses together, against DSSAT-CSM v4.8.6.4.

The experiments of DSSAT were run with random combinations of the simulation options, and what
differed was looked for in the Fortran. Each case here is an experiment of DSSAT with the one or
two options that show one of those differences (one of them, ``cropsim_barley_asce``, is a random
combination as it was), run with ``dscsm048 <MODEL> A <experiment>``. The values of
``Summary.OUT`` and of the reports that each case keeps are compared as DSSAT writes them,
``OVERVIEW.OUT`` line by line and the messages one by one. See "Options that no experiment uses"
in ``tests/data/README.md``.

What DSSAT-CSM does there, and cropsimpy reproduces:

The day after the last record of the weather
    A season that goes past the end of the weather file ends the day after its last record,
    with the weather of that record. The methods of ``PET`` that need the day of the year (the
    ASCE reference evapotranspiration, that of Meyer) take the day from ``CONTROL``, and not
    from the weather.

The canopy height of NWheat
    NWheat computes none. With the dynamic Penman-Monteith method (``EVAPO = D``) ``PLANT``
    sets it to 0.5 m on the first day with leaves, and ``PlantGro.OUT`` reports it.
    ``PLANT`` keeps its note that the height is still to be set (``FixCanht``) from one run to
    the next. A crop that never has leaves, harvested three days after its planting, leaves it
    to the one after it, which has a height with any method.

A crop of NWheat that matures with leaves
    The routine that gives the leaf area to the rest of the model keeps it, and it is called on
    the planting day of the next crop before anything sets it to zero: the evapotranspiration
    of the day after is that of a field with those leaves.

No water balance, with the nitrogen balance asked for
    ``INPUT`` turns the nitrogen balance off with that of the water (``ISWNIT``), and CSCER and
    CROPSIM grow without nitrogen stress. cropsimpy gave them the option of the experiment: the
    crop found no nitrogen in the soil, and died.

Layers that end at half a centimetre
    The input module divides the layers of some soils in two (``MESOL = 1``), and a layer of 35
    cm gives one that ends at 137.5 cm. It distributes the initial ammonium and nitrate over
    those depths, and writes them rounded for the rest of the model.

CROPSIM without the overview
    The part of ``CRP_Output`` that takes the values of the nitrogen from a crop without the
    nitrogen balance, and that turns three values of ``Plantsum.OUT`` into text, belongs to the
    overview. With ``OVVEW = N`` the season has a nitrogen uptake of zero, and not missing, and
    ``Plantsum.OUT`` has the texts of the run before, or no character at all in the first run.

An adjustment of the weather of minus zero
    ``OVERVIEW.OUT`` writes it with its sign.

Maize killed by the cold
    The line that ``MZ_GROSUB`` writes in the overview has the 78 characters of its message.

The reserves of the seed
    CSCER divides the weight of the seed by the plants of the field. The product by the
    reciprocal of the population may differ in the last bit, and the season keeps it.

The crop coefficients of ``ET.OUT``
    They are quotients of single precision: 0.6245 is written 0.624 or 0.625 after its last bit.

A run that an error ends before the planting
    ``MgmtEvent.OUT`` multiplies the yield and the by-product by ten: a crop that was never
    planted sent no by-product to ``OPSUM``, which has -9.9 for it, and it is written -99.

The leaf photosynthesis (``PHOTO = L``)
    The input module changes it to the canopy photosynthesis for every model but CROPGRO, and
    the warning of CROPSIM about a method that it does not have names the method C.

Measurements of a season before
    ``Measured.OUT`` writes the days after planting and after sowing with the same text
    variable, that a number of four digits leaves as it was: a date of the calendar year before
    gets the numbers of the line above it.

Dates of three figures
    An irrigation dated 60 (``IRRIG = R``) is that of the day 60 of 2000, as a planting is.

A method of photosynthesis that CROPGRO does not have
    Neither ``PHOTO`` nor ``ETPHOT`` gives the gross photosynthesis of the day: it is that of
    the last day of the run before in the process, and zero in the first run, whose crop lives
    on its seed.

Methane after a run without it
    The first call of ``Setup`` changes a constant of the methane model: the first run that
    calls it starts with some buffer in the soil, and the runs after it with none. A run without
    the nitrogen balance, or a fallow, does not call it.

A layer without available water
    ``SOILDYN`` fits the water retention curve of every layer, whether the run needs it or not,
    and a layer whose drained upper limit is its lower limit stops DSSAT-CSM there with a
    floating point exception. With the water balance the input module lowers the lower limit by
    0.01 before.

A soil on the border of two texture classes
    ``TEXTURECLASS`` compares sums of single precision with the limits of the classes.

CERES-Rice without the growth report
    ``RI_OPGROW`` starts the potential growth of the panicle and the grains per panicle that
    ``RI_OPHARV`` reports, and with ``GROUT = N`` it returns before: a crop without grain has
    the ones that it was called with, and not zero.

The balance of the organic phosphorus
    ``SoilPoBal`` computes every sum of single precision, and the difference of two of them is
    exactly zero on most days. In double precision it is some 1e-7 kg/ha, that is written -0.000.

The volume of soil that the first roots explore
    ``RootSoilVol`` takes the depth of the roots from that of the layers in single precision,
    and the inorganic phosphorus of the season keeps its last bit.

The weather files of a run and of its seasons
    ``IPWTH`` opens the file of the next year before looking for the day in it. The warning of a
    day that it does not have names that file, and that of a day without its file has the line of
    the file before. Each season (``NYERS``) opens the file named after its own year, although
    the file open has its days, and reads the header of the station again: the mean temperature
    of the year (``TAV``) may be another one. A file whose dates go back at some record is read
    to that record, and the season ends; the next run finds the file read and goes on with those
    records.

An irrigation before the start of the simulation, without the water balance
    ``IPIRR`` reads and checks the irrigations whether the run needs them or not.

The order of the messages
    The crop looks for the pests of its FileT, and reports the radius around its roots, in its
    seasonal initialization, after the weather and the soil.

The initial water of the seasons after the first
    ``SOILDYN`` limits the initial water of a layer to its saturation in the first season alone.
    In the ones after it the water balance starts with the water of the experiment, above the
    saturation if it is.

A season without weather
    It ends on its first day, before anything computes the emissions and the carbon of the soil:
    ``Summary.OUT`` reports those of the season, or the run, before.

The FAO-56 method (``EVAPO = F``) with a large canopy
    It limits the leaf area index to 6 in the variable of its callers, that the photosynthesis
    of the canopy uses on the next day.

Tillage in a treatment of several seasons
    ``ROOTS`` takes the depth of the profile when the run starts, and the tillage changes the
    thickness of the layers for the seasons after it.
    The warning about the depth of a tillage has the date of the season.

CSCER after a season without weather
    The interface of CSCER keeps the senesced matter of the last day, that nothing clears but a
    day of crop. In the run after a season that ended at its first day the crop is not
    simulated, and the soil receives that matter every day.

The shoots of ``Leaves.OUT``
    They are a product of single precision, that is written without decimals.

A crop of NWheat that is never planted
    ``PlantGro.OUT`` has the thermal time and the growth stage of the last day of the crop before.

An organic amendment on the last day of a season
    The management applies it after the soil has ended its season: the next one starts its sums
    with it.

The messages of the management of a season
    The management reads its inputs after the weather, and its messages follow those on the
    weather file that the season does not have.

An ecotype that the file does not have
    CROPGRO reads the genotype once a run, and warns once, whatever the seasons.

A soil without bulk densities
    The input module writes the profile in fields of fixed width for the soil module, and -99.00
    does not fit in that of the bulk density: it writes asterisks, and DSSAT-CSM stops when it
    reads them. With the water or the nitrogen balance the input module takes a default before.

CERES-Rice in a season that ends before the grain
    The weight of a grain is that of the last crop that had grain, and ``Summary.OUT`` derives
    the seed from it.

CERES-Sorghum in a season that ends on its first day
    The panicles and the grains per area are computed with the outputs of the day, that the
    season does not have: ``Summary.OUT`` reports those of the crop before.

The inorganic phosphorus of a season that ends on its first day
    ``SoilPi`` returns before it starts its outputs, and the balance of the season is what they
    keep of the last season that started them. ``SoilPBalSum.OUT`` has it; the report goes to
    a file without a name (``fort.105``), for ``SoilPiBal.OUT`` is closed.

Numbers that do not fit in a message
    They are asterisks, as in any other output.

CROPSIM without the growth reports
    ``GROUT = N`` (or ``VBOSE = 0``) also turns off the evapotranspiration by other methods and
    the canopy temperature, that CROPSIM computes to report them.

The layers in which the roots of maize start
    Tillage and organic matter change the layers of a treatment, and the soil sets them again
    when the season starts, before the crop: the water that a layer can hold for the roots is
    that of the new season.

The messages of NWheat about the frost
    They are written without a format: nine digits, or an exponent, and a blank before the text.

A line every seven days (``FROPT = 7``) with NWheat
    ``Weather.OUT`` has the mean temperature of its canopy on the days with a line. The one that
    ends the season, on another day, has that of the air.
    The stresses of ``PlantGro.OUT`` are the sums since the last line divided by a count of days
    that nothing clears: the first line of a run has the days that the run before left. A run
    without growth reports (``GROUT = N``) leaves none, and neither does it in IXIM.

A section of the experiment twice
    ``FIND`` looks for a section from the start of the file, and reads the first one.

Residues of a kind that ``RESCH048.SDA`` does not have
    ``IPSOIL`` gives them the characteristics of the first kind, and warns each time that it is
    asked for: for the lignin, the nitrogen and the phosphorus that the application does not
    give, when the season starts, and on the day of the application.

The texture of a tilled soil
    Tillage mixes the sand, the clay and the silt of the layers in single precision, and the
    next season does not set them again: 10.000001% of clay starts the pools of the soil organic
    matter of CENTURY with other last bits.

A planting that is given up, with an automatic harvest
    ``AUTPLT`` sets the maturity date of a crop that it does not plant, but the interfaces of
    CSCER and CROPSIM set it to -99 in the outputs of the same day. The harvest finds no
    maturity on the days after it, and the season goes on to the end of the weather.

Weather files that begin after the start of the simulation
    ``IpWRec`` takes the dates of five digits of such a file for those of the century before,
    and ``IPWTH`` keeps the records that it has read, with those dates, for the seasons and the
    runs that open the same file. A file of several years has no record for any season. With a
    file for each year ``IPWTH`` opens that of the year of the day, if there is one.

A weather file of more than 10000 days
    ``IPWTH`` reads 10000 records at a time. For a day before them it rewinds the file, and
    goes on counting its lines: a warning names a line that the file does not have. When a run
    has read the file to its end, the next one may find no record in memory, and DSSAT-CSM
    stops at the index 0 of an array.

The methane of CENTURY without the water balance
    CENTURY does not call the methane model then, and nothing sends the methane of the season to
    ``OPSUM``. ``SUMRY = D`` does not start its values: ``Summary.OUT`` has that of the run
    before. (``SoilOrg`` asks the same of a variable that it never sets, and does call it.)

A run that starts on the reported planting date, planted automatically
    ``IPSIM`` compares the window of the automatic planting with the date of the simulation
    controls (``SDATE``) whatever ``START`` is: the window may open before the run starts.

A soil of a fertility above one
    ``CER_Init`` and ``CRP_SeasInit`` take an ``SLPF`` above one as one, in an argument that the
    interface gives them again the day after: the photosynthesis is multiplied by the ``SLPF`` of
    the soil file, with the methods I and M in CROPSIM.

Several harvests in a level
    ``CRP_SeasInit`` looks for the final harvest by a code (``HOP``) that the input module does
    not write, and gives it to the only harvest of a level. With more of them CROPSIM has no
    final harvest and takes -99% of the grain and of the by-product.

Blank numbers in the experiment file
    Fortran reads zero from them: a residue without ``RINP`` stays on the surface, and a harvest
    without ``HPC`` takes nothing. A ``-99`` is another thing.

A temperature of minus zero
    ``OPSPAM`` adds the temperatures of the days to a sum that starts at zero, and ``ET.OUT`` has
    0.00 where ``Weather.OUT`` has -0.0.

A fertilizer whose material is not in ``FERCH048.SDA``
    ``FPLACE`` warns that it ignores the application, and counts one less: it is the last
    application of the level that is not done. That of the unknown material stays in its place,
    with nothing in it, and the search for its name leaves ``DETAIL.CDE`` open at its end: the
    next name looked for there, of a material or of a crop, stops DSSAT-CSM, unless the crop has
    opened ``DATA.CDE``, which is the same unit, for what was measured (``GETDESC``). CSCER does
    it when a season starts, CROPSIM never, and the others at the end of the season, if the run
    compares or writes what was measured.

A slow-release fertilizer
    The nitrogen of each day is the difference of two points of a curve, in single precision.

An inhibitor of the urease or of the nitrification below the last layer
    ``FERTLAYERS`` looks for the deepest layer that ends above the depth of the application. With
    none, the layer is that of the last application of the run before.

Pests that eat more leaves than there are
    Nothing in CROPGRO limits the damages of a FileT to the leaves of the plants. With a leaf
    area negative enough an exponential of ``CANOPY`` overflows, and DSSAT-CSM stops.

The cases from here on have soils that were drawn, with the experiments of DSSAT.

A null pivot in the methane model
    ``Thomas`` gives the last depth the value of the depth above before it has computed it: what
    the error vector had there, from the iteration before. The vector is a local array that
    nothing sets to zero.

A layer whose saturation is its drained limit, or whose drained limit is its lower limit
    ``IPSOIL`` and ``SOILDYN`` separate them by 0.01, a sum of two numbers in single precision.

    Without the water balance ``SOILDYN`` does not, and ``WTDEPT``, which looks for a perched water
    table when a season starts, divides by the difference.

A soil of twenty layers in CSCER
    ``CER_Growth`` sets ``RNO3U(L)`` to zero with the ``L`` that a loop over the layers left: 21,
    beyond the array. A soil that makes more than twenty layers stops every model.

Hedley fractionation data (``PHOSP = H``) with CENTURY
    ``SOMINIT_C`` has no regression for the organic P of a volcanic layer, or of one of an unknown
    class, and leaves the stable pool as the last run of the session with phosphorus had it.
    ``OpSoilOrg`` does not send the organic P of the end of the season to ``Summary.OUT``, and
    the message about a file with an error cuts the name of the file as ``FILEX`` is.
    ``IPHedley_C`` takes the depths of the layers from a local array (``DS``) that it never sets:
    what a run of DSSAT-CSM does with the data depends on what the memory had, and two runs of
    the same executable differ. **The reference of ``maize_hedley_data_century`` is not that of
    DSSAT-CSM v4.8.6.4**: it was written by the same sources with one more statement in
    ``IPHedley_C``, that gives ``DS`` the depths of the soil, which is what cropsimpy does.

The phosphorus of a layer without fresh organic matter
    ``SoilOrg`` does not set the change of the P of the fresh organic matter (``DLTPI1``) of such
    a layer, which takes that of the layer before. The first ones of a run take that of the last
    layer of the last run with phosphorus: it is a variable that DSSAT-CSM saves.

Ozone, and a weather file with every column that ``IPWTH`` reads
    With ``DISES = O`` the ozone of the weather file lowers the photosynthesis and ages the leaves,
    by three coefficients of the ecotype. ``IPPLNT`` reads those of any crop of CROPGRO at the
    same columns, whatever the header of its file lists.

The end of the senescence of an ecotype of CROPSIM after its last stage
    ``CRP_SeasInit`` looks for the stage of ``LSPHE`` among those of the crop, and sets the
    thermal time of the end of the senescence (``LSPHEDU``) only if it finds it. Nothing clears
    it: with a stage of 10 and over it is that of the last crop of CROPSIM that had one, or zero.

The nitrogen that rice took up from the flood water of the season before
    ``LAND`` keeps the record of the flood water, with the uptake of the last day of the crop,
    that ``FLOOD_CHEM`` adds to the water every day. The start of a rice crop sets it to zero.

What a crop of NWheat, of CERES-Sorghum or of CERES-Rice has of the last one of its model
    Fortran keeps the variables of a routine for the rest of the process (``SAVE``), and no
    initialization sets these. In each case the last run is the one that shows it, with
    coefficients that bring the variable into play where those of DSSAT do not:

    * ``DISLA`` of ``WH_APSIM`` and ``ASMDOT`` of ``SG_CERES``, the diseased leaf area and the
      assimilates that the pests take. Only the routine of the pests sets them, and a crop
      without pests does not call it: it grows with the shaded leaves, or without the
      assimilates, of the last day of the last crop that had them. The stock coefficients
      do.
    * ``hi`` of ``WH_COLD``, the hardening by the cold of a wheat cut in winter: the next one
      stands a frost that would kill it.
    * ``pl_la``, the leaf area of a plant: ``WH_COLD`` looks for frosts on the day of emergence
      before ``WH_GROSUB`` gives the seedling its own, and takes the leaves of a frost from
      that of the crop before.
    * ``plwtmn`` of ``WH_GROSUB``, the weight that the stem keeps when the grain grows, which a
      crop with ``FREAR = 0`` never sets.
    * ``grain_nc_ratio`` of ``WH_GROSUB``, the ratio of nitrogen to carbon of the grain, on a day
      whose grain asks for 1e-6 g or less.
    * ``ad_time`` of ``nwheats_ad_rtloss``, the days that a layer without roots has been under the
      water table.
    * ``SHOCK``, ``SHOCKD``, ``SHOCKLAI`` and ``LYRDOY`` of ``CALCSHK``, the shock of the
      transplanting with ``SHME = 2``: a sown rice has what was left of that of the crop before.
    * ``TNSOIL`` of ``RI_PHENOL``, the soil temperature of the night, for old seedlings
      transplanted on a day below the base temperature.

NWheat without grains
    ``WH_PHENOL`` gives a grain to every plant that has none on its day of maturity.

NWheat with a stage without duration
    ``StageFlags`` computes the fraction of the stage (``fstage``) only if it has a duration, and
    Fortran keeps the variable from one day to the next (``SAVE``). An ecotype with a blank
    ``DSGFT`` begins its stage 4 with the fraction of the day before, which has the stage added:
    3 and more, that is, at the end of the stage.

The cultivar and the ecotype of CERES wheat and of CROPSIM
    ``IPVAR`` reads the row of the cultivar by columns, where a blank cell is a zero, and
    ``OPTEMPXY2K`` writes what it read to the temporary file, under the codes of the header and
    with one or two decimals. The model reads that file, and the one of the ecotypes, by words:
    ``test_genotype_rows.py`` has the rules. The planting goes through the temporary file too,
    where 1000 plants/m2 do not fit in five characters and are asterisks, -99 for the model.
"""

import gzip
import re
import struct
import tempfile
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS, event_differences
from reference.supplemental_reports import message_fields
from reference.validate_soybean import DAILY, SEASONAL, read_reference
from test_beyond_the_experiments import decimals, decoded, lines, same

from cropsimpy.core import precision
from cropsimpy.core.control import Control
from cropsimpy.core.fortran import list_fmt, single
from cropsimpy.core.messages import MessageLog, collect
from cropsimpy.core.session import Session
from cropsimpy.crops.cscrp.physics import evapo
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.observed import read_observed, read_observed_text
from cropsimpy.io.out import read_balance_report, read_messages, read_mgmtevent
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.soil.texture import textureclass
from cropsimpy.spam._et_real import tratio
from cropsimpy.weather import Weather
from cropsimpy.weather.climate import Climate
from cropsimpy.weather.ipwth import daily_weather_check

CASES = DATA / "uncommon_options"
# case: experiment file, the experiment of DSSAT that it was, model, numeric values at least
EXPERIMENTS = {
    "wheat_asce_weather_ends": ("ROLS7501.WHX", "RORO7401", "CSCER048", 7_000),
    "wheat_meyer_weather_ends": ("ROLM7501.WHX", "RORO7401", "CSCER048", 6_000),
    "nwheat_asce_weather_ends": ("ROLS7501.WHX", "RORO7401", "WHAPS048", 9_000),
    "nwheat_penman": ("KSNW8101.WHX", "KSAS8101", "WHAPS048", 20_000),
    "nwheat_penman_then_ritchie": ("KSFC8101.WHX", "KSAS8101", "WHAPS048", 9_000),
    "nwheat_with_leaves_at_maturity": ("KSLA8101.WHX", "KSAS8101", "WHAPS048", 20_000),
    "wheat_no_water_balance": ("KSWN8101.WHX", "KSAS8101", "CSCER048", 20_000),
    "cropsim_no_water_balance": ("KSWN8101.WHX", "KSAS8101", "CSCRP048", 20_000),
    "wheat_half_centimetres": ("ROIN7401.WHX", "RORO7401", "CSCER048", 20_000),
    "cropsim_no_overview": ("KSOW8101.WHX", "KSAS8101", "CSCRP048", 15_000),
    "cropsim_no_overview_then_one": ("KSOV8101.WHX", "KSAS8101", "CSCRP048", 20_000),
    "wheat_minus_zero": ("KSEN8101.WHX", "KSAS8101", "CSCER048", 10_000),
    "maize_cold": ("UFCO8101.MZX", "UFGA8201", "MZCER048", 2_000),
    "ixim_cold": ("UFCO8101.MZX", "UFGA8201", "MZIXM048", 2_000),
    "wheat_seed_reserves": ("KSPP8101.WHX", "KSAS8101", "CSCER048", 12_000),
    "cropsim_barley_asce": ("HCHO2402.BAX", "IEBR8201", "CSCRP048", 15_000),
    "wheat_weather_error": ("KSWE8101.WHX", "KSAS8101", "CSCER048", 300),
    "cropsim_leaf_photosynthesis": ("KSPL8101.WHX", "KSAS8101", "CSCRP048", 10_000),
    "wheat_old_measurements": ("KSMT8101.WHX", "KSAS8101", "CSCER048", 10_000),
    "cropsim_old_measurements": ("KSMT8101.WHX", "KSAS8101", "CSCRP048", 10_000),
    "maize_short_dates": ("UFID0001.MZX", "UFGA8201", "MZCER048", 5_000),
    "soybean_other_photosynthesis": ("UFPW7801.SBX", "UFGA7801", "CRGRO048", 6_000),
    "soybean_other_after_leaf": ("UFPV7801.SBX", "UFGA7801", "CRGRO048", 12_000),
    "wheat_methane_second_run": ("KSME8101.WHX", "KSAS8101", "CSCER048", 25_000),
    "wheat_layer_with_water": ("KSDW8101.WHX", "KSAS8101", "CSCER048", 10_000),
    "rice_without_growth_report": ("DTNG8502.RIX", "DTSP8502", "RICER048", 1_500),
    "maize_organic_phosphorus": ("GHPD0401.MZX", "GHWA0401", "MZCER048", 8_000),
    "maize_organic_phosphorus_century": ("GHPC0401.MZX", "GHWA0401", "MZCER048", 8_000),
    "maize_first_roots": ("HGHO3106.MZX", "GHWA0401", "MZCER048", 8_000),
    "maize_next_weather_file": ("UFNW9501.MZX", "UFGA8201", "MZCER048", 2_000),
    "wheat_weather_ends_then_a_dark_day": ("ROLN7401.WHX", "RORO7401", "CSCER048", 15_000),
    "nwheat_no_pests_in_filet": ("ROPW7401.WHX", "RORO7401", "WHAPS048", 10_000),
    "maize_wet_layers_two_seasons": ("UFSW8201.MZX", "UFGA8201", "MZCER048", 15_000),
    "wheat_seasons_without_files": ("WXHH8301.WHX", "KSAS8101", "CSCER048", 15_000),
    "nwheat_file_of_two_years": ("WXTH7901.WHX", "KSAS8101", "WHAPS048", 800),
    "maize_two_station_headers": ("UFTA0601.MZX", "UFGA8201", "MZCER048", 15_000),
    "wheat_record_out_of_order": ("WXTH8001.WHX", "KSAS8101", "CSCER048", 300),
    "wheat_record_out_of_order_at_once": ("WXTH7902.WHX", "KSAS8101", "CSCER048", 150),
    "soybean_fao56_large_canopy": ("UFEF7801.SBX", "UFGA7801", "CRGRO048", 8_000),
    "soybean_tillage_two_seasons": ("UFTI7801.SBX", "UFGA7801", "CRGRO048", 20_000),
    "wheat_second_season_without_weather": ("KSNY8101.WHX", "KSAS8101", "CSCER048", 20_000),
    "wheat_two_seasons_of_rothamsted": ("RONY7401.WHX", "RORO7401", "CSCER048", 30_000),
    "wheat_leaf_table": ("SWTL7501.WHX", "SWSW7501", "CSCER048", 5_000),
    "nwheat_never_planted": ("KSSN8101.WHX", "KSAS8101", "WHAPS048", 5_000),
    "soybean_residue_on_the_last_day": ("UFRE7801.SBX", "UFGA7801", "CRGRO048", 15_000),
    "lentil_second_season_without_weather": ("SWRY2101.LTX", "SWIF2101", "CRGRO048", 7_000),
    "soybean_unknown_ecotype": ("UFEC7801.SBX", "UFGA7801", "CRGRO048", 12_000),
    "rice_second_season_without_weather": ("DTNY8502.RIX", "DTSP8502", "RICER048", 3_000),
    "sorghum_second_season_without_weather": ("CSNY8201.SGX", "CSKU8201", "SGCER048", 7_000),
    "maize_phosphorus_seasons_without_weather": ("GHNY0401.MZX", "GHWA0401", "MZCER048", 8_000),
    "cropsim_barley_no_growth_reports": ("HCVB8201.BAX", "IEBR8201", "CSCRP048", 500),
    "ixim_roots_after_the_soil": ("HDLY8501.MZX", "EBPL8501", "MZIXM048", 20_000),
    "nwheat_frost": ("KSFR8101.WHX", "KSAS8101", "WHAPS048", 9_000),
    "nwheat_weekly_lines": ("KSLL8101.WHX", "KSAS8101", "WHAPS048", 1_500),
    "nwheat_one_run_without_reports": ("KSGN8101.WHX", "KSAS8101", "WHAPS048", 3_000),
    "ixim_one_run_without_reports": ("UFGN8201.MZX", "UFGA8201", "MZIXM048", 1_000),
    "soybean_sections_twice": ("UFTW7801.SBX", "UFGA7801", "CRGRO048", 8_000),
    "sunflower_tillage_then_century": ("KHTX0901.SUX", "INRA0502", "CRGRO048", 15_000),
    "cropsim_never_planted_automatic_harvest": ("HBNP7401.WHX", "RORO7401", "CSCRP048", 1_000),
    "lentil_weather_of_three_years_begins_late": ("KIWX1801.LTX", "MONT1903", "CRGRO048", 150),
    "soybean_weather_begins_late": ("KAWX1701.SBX", "PARA1801", "CRGRO048", 1_000),
    "wheat_long_weather_file": ("SWLR9301.WHX", "KSAS8101", "CSCER048", 14_000),
    "maize_carbon_of_some_layers": ("GHSA0401.MZX", "GHWA0401", "MZCER048", 5_000),
    "sunflower_water_table": ("KHWT1501.SUX", "KHWT1501", "CRGRO048", 5_000),
    "soybean_every_report": ("UFVA7801.SBX", "UFGA7801", "CRGRO048", 5_000),
    "cropsim_monteith": ("KSMY8101.WHX", "KSAS8101", "CSCRP048", 5_000),
    "soybean_drains": ("UFFT7801.SBX", "UFGA7801", "CRGRO048", 5_000),
    "rice_without_balances": ("DTWN8502.RIX", "DTSP8502", "RICER048", 1_000),
    "wheat_harvest_by_days": ("RODH7401.WHX", "RORO7401", "CSCER048", 5_000),
    "cropsim_harvest_by_days": ("RODL7401.WHX", "RORO7401", "CSCRP048", 5_000),
    "nwheat_irrigation_by_evapotranspiration": ("KSEV8101.WHX", "KSAS8101", "WHAPS048", 5_000),
    "maize_irrigation_by_evapotranspiration": ("UFET8201.MZX", "UFGA8201", "MZCER048", 5_000),
    "rice_record_with_an_error": ("IDDT6601.RIX", "DTSP8502", "RICER048", 1_000),
    "rice_flood_dates_of_the_run_before": ("IRFD8001.RIX", "IRPI8001", "RICER048", 1_000),
    "rice_puddled_again": ("IRPD8501.RIX", "IRPL8501", "RICER048", 1_000),
    "maize_century_after_ceres": ("UFSE8201.MZX", "UFGA8201", "MZCER048", 5_000),
    "wheat_weather_of_2051": ("KSFT5101.WHX", "KSAS8101", "CSCER048", 10_000),
    "cropsim_weather_of_2051": ("KSFT5101.WHX", "KSAS8101", "CSCRP048", 10_000),
    "nwheat_weather_of_2051": ("KSFT5101.WHX", "KSAS8101", "WHAPS048", 10_000),
    "maize_weather_of_2052": ("UFFT5201.MZX", "UFGA8201", "MZCER048", 5_000),
    "rice_weather_of_2055": ("DTFT5501.RIX", "DTSP8502", "RICER048", 2_000),
    "sunflower_weather_of_2051": ("TRKO5101.SUX", "TRKO1501", "CRGRO048", 10_000),
    "sunflower_operations_before_the_weather": ("TRKE1501.SUX", "TRKO1501", "CRGRO048", 10_000),
    "maize_methane_of_the_run_before": ("UFNM8201.MZX", "UFGA8201", "MZCER048", 5_000),
    "maize_window_before_the_start": ("UFWP8201.MZX", "UFGA8201", "MZCER048", 5_000),
    "cropsim_several_harvests": ("KSHV8101.WHX", "KSAS8101", "CSCRP048", 5_000),
    "maize_blank_numbers": ("UFBL8201.MZX", "UFGA8201", "MZCER048", 2_000),
    "wheat_very_fertile_soil": ("KSSF8101.WHX", "KSAS8101", "CSCER048", 5_000),
    "cropsim_very_fertile_soil": ("KSSF8101.WHX", "KSAS8101", "CSCRP048", 5_000),
    "maize_zero_degrees": ("UFMO8201.MZX", "UFGA8201", "MZCER048", 5_000),
    "maize_unknown_fertilizer": ("UFFU8201.MZX", "UFGA8201", "MZCER048", 5_000),
    "wheat_unknown_fertilizer_two_seasons": ("ROFU7401.WHX", "RORO7401", "CSCER048", 5_000),
    "maize_unknown_residues": ("UFRU8201.MZX", "UFGA8201", "MZCER048", 9_000),
    "maize_slow_release_fertilizers": ("UFFS8201.MZX", "UFGA8201", "MZCER048", 5_000),
    "peanut_slow_release_fertilizers": ("KBFE0105.PNX", "KBFE0105", "CRGRO048", 20_000),
    "maize_inhibitor_below_the_profile": ("UFFI8201.MZX", "UFGA8201", "MZCER048", 5_000),
    "nwheat_methane_null_pivot": ("HASO0101.WHX", "RORO7401", "WHAPS048", 10_000),
    "soybean_saturated_at_the_drained_limit": ("KASO0108.SBX", "KASO0108", "CRGRO048", 5_000),
    "nwheat_ozone": ("HAAR0105.WHX", "RORO7401", "WHAPS048", 10_000),
    "cotton_ozone": ("KDAR0102.COX", "KDAR0102", "CRGRO048", 5_000),
    "cropsim_senescence_after_maturity": ("HCAL8105.BAX", "HCAL8105", "CSCRP048", 20_000),
    "rice_flood_uptake_of_the_season_before": ("HFAL8105.RIX", "HFAL8105", "RICER048", 50_000),
    "nwheat_frost_on_the_day_of_emergence": ("KSPL8101.WHX", "KSAS8101", "WHAPS048", 10_000),
    "nwheat_hardened_by_the_winter_before": ("KSHI8101.WHX", "KSAS8101", "WHAPS048", 8_000),
    "nwheat_stem_of_the_crop_before": ("KSST8101.WHX", "KSAS8101", "WHAPS048", 20_000),
    "nwheat_layers_flooded_before": ("KSAD8101.WHX", "KSAS8101", "WHAPS048", 20_000),
    "nwheat_grain_nitrogen_of_the_crop_before": ("KSRT8101.WHX", "KSAS8101", "WHAPS048", 20_000),
    "nwheat_after_one_with_pests": ("KSPT8101.WHX", "KSAS8101", "WHAPS048", 20_000),
    "nwheat_without_grains": ("KSNG8101.WHX", "KSAS8101", "WHAPS048", 10_000),
    "sorghum_after_one_with_pests": ("CSPT8201.SGX", "CSKU8201", "SGCER048", 10_000),
    "rice_shock_of_the_crop_before": ("DTSK8502.RIX", "DTSP8502", "RICER048", 5_000),
    "rice_transplanted_on_a_cold_day": ("DTTN8502.RIX", "DTSP8502", "RICER048", 8_000),
    "maize_hedley_data_century": ("HGSP5103.MZX", "GHWA0401", "MZCER048", 20_000),
    "wheat_blank_coefficient": ("KSBM8101.WHX", "KSAS8101", "CSCER048", 10_000),
    "cropsim_joined_coefficients": ("KSJO8101.WHX", "KSAS8101", "CSCRP048", 10_000),
    "cropsim_shifted_coefficients": ("KSSR8101.WHX", "KSAS8101", "CSCRP048", 5_000),
    "wheat_codes_in_another_order": ("KSXM8101.WHX", "KSAS8101", "CSCER048", 10_000),
    "wheat_thousand_plants": ("KSPP8101.WHX", "KSAS8101", "CSCER048", 5_000),
    "cropsim_ecotype_in_words": ("KSRR8101.WHX", "KSAS8101", "CSCRP048", 10_000),
    "wheat_ecotype_with_a_letter": ("KSLL8101.WHX", "KSAS8101", "CSCER048", 10_000),
    "wheat_ecotype_two_columns_right": ("KSR28101.WHX", "KSAS8101", "CSCER048", 9_000),
    "wheat_anthesis_on_the_day_of_planting": ("ZE058101.WHX", "KSAS8101", "CSCER048", 10_000),
    "nwheat_stage_without_duration": ("WEBM8101.WHX", "KSAS8101", "WHAPS048", 10_000),
    "soybean_phosphorus_without_fresh_matter": ("KASP5210.SBX", "KASP5210", "CRGRO048", 10_000),
}
# The models that write what was measured with the decimals of FileA
TEXT_OBSERVED = ("MZCER048", "MZIXM048", "WHAPS048")
TEXT_REPORTS = ("OVERVIEW.OUT", "WARNING.OUT", "INFO.OUT")


def genotype_files(model: str, crop: str, folder: Path | None = None) -> tuple[Path, Path, Path]:
    """The cultivar, ecotype and species files of a model and a crop, or those of a case."""
    stem = {"CSCER048": f"{crop}CER048", "CSCRP048": f"{crop}CRP048", "CRGRO048": f"{crop}GRO048"}
    name = stem.get(model, model)
    ecotypes = INPUTS / f"{name}.ECO"
    if model == "MZIXM048":
        ecotypes = INPUTS / "mzixm_corrected" / "MZIXM048.ECO"
    files = (INPUTS / f"{name}.CUL", ecotypes, INPUTS / f"{name}.SPE")
    if folder is None:
        return files
    return tuple(own if (own := folder / file.name).is_file() else file for file in files)


def general_method(experiment: Experiment, level) -> str | None:
    """Where the weather of a treatment comes from (``WTHER`` of its simulation controls)."""
    methods = experiment.simulation_control(level.sm).methods
    return methods.wther if methods is not None else None


def field_weather(folder: Path, experiment: Experiment, level) -> Weather:
    """The weather of the station of the field, of the years of the simulation and of the next."""
    station = experiment.field(level.fl).wsta
    general = experiment.simulation_control(level.sm).general
    # (with those of the harvest of a crop that waits for its date, if there are any)
    years = [general.sdate.year + n for n in range(general.nyers + 7)]
    if level.mp in (None, 0) and general.start in ("P", "E"):
        # A fallow starts on the planting date of the crop before, which may be of any year
        years = range(general.sdate.year - 40, general.sdate.year + 40)
    names = [f"{station[:4]}{year % 100:02d}01" for year in years]
    if len(station) == 8:  # The field may name the file itself
        names = [station, *(name for name in names if name != station)]
    roots = (folder, INPUTS, INPUTS / "soybean" / "Weather", INPUTS / "crgro" / "Weather")
    files = (next((p for r in roots if (p := r / f"{n}.WTH").is_file()), None) for n in names)
    return Weather.from_wth(*(path for path in files if path is not None))


def inputs(case: str, treatment: int, filex: str, measured: str, model: str) -> dict:
    """The arguments of a run of a case, with what was measured in its experiment."""
    folder, crop = CASES / case, filex[9:11]
    experiment = Experiment.from_filex(folder / filex)
    level = experiment.treatment(treatment)
    cultivars, ecotypes, species = genotype_files(model, crop, folder)
    # A fallow has no cultivar: it takes the genotype of the first one, which it does not use
    entry = experiment.cultivar(level.cu)
    code = entry.ingeno if entry.cr != "FA" else experiment.cultivar(1).ingeno
    cultivar = Cultivar.from_cul(cultivars, code)
    kw = {
        "experiment": experiment,
        "treatment": treatment,
        "weather": field_weather(folder, experiment, level),
        "soil": Soil.from_sol(folder / "SOIL.SOL", experiment.field(level.fl).id_soil),
        "cultivar": cultivar,
        "species": Species.from_spe(species),
    }
    if general_method(experiment, level) in ("W", "S"):  # The weather generators
        station = f"{experiment.field(level.fl).wsta[:4]}.CLI"
        climate = next(p for r in (folder, INPUTS) if (p := r / station).is_file())
        kw["climate"] = Climate.from_cli(climate)
    if ecotypes.is_file():  # CERES-Rice has none
        kw["ecotype"] = Ecotype.from_eco(ecotypes, cultivar.eco)
    if model not in ("MZCER048", "CRGRO048"):  # The models that no command line has to name
        kw["model"] = model
    file_a, file_t = (
        next((path for path in (folder / filex.replace(f"{crop}X", f"{crop}{letter}"),
                                INPUTS / f"{measured}.{crop}{letter}") if path.is_file()), None)
        for letter in "AT"
    )  # fmt: skip
    if model == "CRGRO048":  # It finds its FileA beside the experiment
        if file_t is not None:
            kw["observed_daily"] = read_observed_text(file_t)
    elif model in TEXT_OBSERVED:
        if file_a is not None:
            kw["observed"] = read_observed_text(file_a)
    else:
        if file_a is not None:
            kw["observed"] = read_observed(file_a)
        if file_t is not None:
            kw["observed_daily"] = read_observed(file_t)
    return kw


@lru_cache(maxsize=2)  # The tests go case by case (scope="module")
def experiment(case: str):
    """The runs of a case in one process, and what DSSAT-CSM wrote for them."""
    filex, measured, model, _ = EXPERIMENTS[case]
    with ZipFile(CASES / case / "reports.zip") as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    session = Session("A", outputs=["Summary.OUT", *files])
    runs = []
    for treatment in Experiment.from_filex(CASES / case / filex).treatments:
        runs += session.run(**inputs(case, treatment.n, filex, measured, model))
    with tempfile.TemporaryDirectory() as folder:
        for name, data in files.items():
            if name in ("WARNING.OUT", "INFO.OUT"):  # Degree signs of one byte and of two
                data = "".join(decoded(line) for line in data.splitlines(keepends=True)).encode()
            (Path(folder) / name).write_bytes(data)
        reference = read_reference(CASES / case, Path(folder))
        messages = {
            name[:-4]: [message_fields(m) for m in read_messages(Path(folder) / name)]
            for name in files
            if name in ("WARNING.OUT", "INFO.OUT")
        }
        events = Path(folder) / "MgmtEvent.OUT"
        if events.is_file():
            messages["MgmtEvent"] = read_mgmtevent(events)
    texts = {name: decoded(data) for name, data in files.items() if name not in DAILY}
    return runs, reference, texts, messages


@pytest.mark.parametrize("case", EXPERIMENTS, scope="module")
def test_every_value_is_the_one_of_dssat(case):
    runs, reference, *_ = experiment(case)
    compared = 0
    for number, run in enumerate(runs, 1):
        tables = reference[number]
        rows = [
            (report, tables[report], getattr(run, attribute))
            for report, attribute in SEASONAL.items()
            if report in tables
        ]
        assert rows[0][0] == "Summary"
        for report, attribute in DAILY.items():
            if report in tables:
                mine = getattr(run, attribute)
                assert len(mine) == len(tables[report]), (number, report)
                rows += [(report, line, row) for line, row in zip(tables[report], mine)]
        for report, line, row in rows:
            for code, text in line.items():
                if code in ("Run", "FILEX", "TN", "CR", "EXCODE"):  # What a report calls the run
                    continue
                where = (number, report, line.get("YEAR"), line.get("DOY"), code, text)
                digits = None
                if set(text) == {"*"} and report in DAILY:
                    digits = decimals(tables[report], code)
                assert same(text, row.get(code), code, digits), (*where, row.get(code))
                compared += 1
    assert compared > EXPERIMENTS[case][3]


@pytest.mark.parametrize("case", EXPERIMENTS, scope="module")
def test_every_line_and_every_message_is_the_one_of_dssat(case):
    runs, _, texts, messages, *_ = experiment(case)
    if "OVERVIEW.OUT" in texts:
        assert lines("".join(run.overview for run in runs)) == lines(texts["OVERVIEW.OUT"])
    for kind in ("WARNING", "INFO"):
        expected = messages.get(kind, [])
        mine = [message_fields(m) for run in runs for m in run.messages if m.kind == kind]
        if kind == "INFO" and kind not in messages:
            # RUNLIST deletes the INFO.OUT of a session that ends with VBOSE = 0 or N, if its last
            # note is not the end of a run. It had the notes of the weather file, which the input
            # module writes before it stores the switches of the run.
            assert {errkey for _, errkey, *_ in mine} <= {"MAKEFW"}
            continue
        different = [pair for pair in zip(expected, mine) if pair[0] != pair[1]]
        assert mine == expected, (kind, len(expected), len(mine), different[:1])


def test_a_crop_without_leaves_leaves_the_default_canopy_height_to_the_next():
    first, second = experiment("nwheat_penman_then_ritchie")[0]
    assert {row["CHTD"] for row in first.daily} == {0.0}
    heights = [row["CHTD"] for row in second.daily]
    assert heights[0] == 0.0 and heights[-1] == 0.5


@pytest.mark.parametrize("case", ["wheat_no_water_balance", "cropsim_no_water_balance"])
def test_wheat_without_the_water_balance_has_no_nitrogen_stress(case):
    unfertilized, fertilized = (run.summary["CWAM"] for run in experiment(case)[0])
    assert unfertilized == fertilized > 10_000


def plant_summaries(text: str) -> list[dict[str, str]]:
    """The lines of ``Plantsum.OUT`` of CROPSIM by column, from the place of its headings."""
    table = text.splitlines()
    heading = next(line for line in table if line.startswith("@"))
    heading = heading.replace("@", " ")
    ends = [m.end() for m in re.finditer(r"\S+", heading)]
    codes = heading.split()
    return [
        {code: line[a:b].strip(" \0") for code, a, b in zip(codes, [0, *ends], ends)}
        for line in table
        if line[:6].strip().isdigit()
    ]


@pytest.mark.parametrize("case", ["cropsim_no_overview", "cropsim_no_overview_then_one"])
def test_the_plant_summary_without_the_overview(case):
    runs, _, texts, *_ = experiment(case)
    expected = plant_summaries(texts["Plantsum.OUT"])
    assert len(expected) == len(runs)
    for line, run in zip(expected, runs, strict=True):
        for code in ("HWAM", "SDNAP", "CNAM", "HNAM", "RNAM", "TNAM", "NUCM"):
            assert same(line[code], run.plant_sum[code], code), (code, run.plant_sum[code])
        for code in ("HWUM", "HN%M", "VN%M"):  # The text of the run before, or none
            value = run.plant_sum[code]
            assert (value is None) == (line[code] == ""), (code, value)
            assert value is None or same(line[code], value, code), (code, value)
    # The first run has no text, nor the ones after it until a run writes an overview
    has_text = [run.plant_sum["HWUM"] is not None for run in runs]
    assert has_text == ([False, False] if case == "cropsim_no_overview" else [False, True, True])


def compare_plant_summaries(case: str) -> list[dict[str, str]]:
    runs, _, texts, *_ = experiment(case)
    lines = plant_summaries(texts["Plantsum.OUT"])
    compared = 0
    for line in lines:
        row = runs[int(line["RUN"]) - 1].plant_sum
        for code in line.keys() & row.keys() - {"EXCODE", "TRNO"}:  # Cut by the headings
            matches = same(line[code], row[code], code) if line[code] else row[code] is None
            assert matches, (line["RUN"], code, line[code], row[code])
            compared += 1
    assert compared > 30 * len(lines)
    return lines


def test_the_plant_summary_of_the_crops_harvested_some_days_after_planting():
    # The planting year of a crop never planted automatically is that of the PDATE of the
    # experiment, which CRP_SeasInit reads whatever PLANT says.
    lines = compare_plant_summaries("cropsim_harvest_by_days")
    assert [line["PYEAR"] for line in lines] == ["1974", "1974", "1974"]


def test_the_plant_summary_has_no_number_over_99999():
    # Csopline gives -99 for one: the nitrogen of the straw of a crop that has almost none
    lines = compare_plant_summaries("cropsim_shifted_coefficients")
    assert [line["VN%M"] for line in lines] == ["-99", "-99"]


@pytest.mark.parametrize("case", ["maize_cold", "ixim_cold"])
def test_the_line_of_the_cold_has_the_length_of_its_message(case):
    (run,), _, texts, *_ = experiment(case)
    (expected,) = [x for x in texts["OVERVIEW.OUT"].splitlines() if "days below" in x]
    assert len(expected) == 78 > len(expected.rstrip())
    assert expected in run.overview.splitlines()


def test_the_harvest_of_a_run_that_an_error_ends():
    runs, *_, messages = experiment("wheat_weather_error")
    for expected, run in zip(messages["MgmtEvent"], runs, strict=True):
        assert event_differences(expected, run.management_events) == []
        assert [line["AMOUNT"] for line in expected[-1]["HARVESTED"]] == ["-99.", "-99."]
        assert [line["AMOUNT"] for line in run.management_events[-1]["HARVESTED"]] == [-99.0] * 2


@pytest.mark.parametrize("case", ["wheat_old_measurements", "cropsim_old_measurements"])
def test_a_measurement_of_the_year_before_has_the_days_of_the_line_above(case):
    (run,), _, texts, *_ = experiment(case)
    table = texts["Measured.OUT"].splitlines()
    start = next(k for k, line in enumerate(table) if line.startswith("@"))
    codes = table[start][1:].split()
    expected = [
        dict(zip(codes, line.split(), strict=True)) for line in table[start + 1 :] if line.strip()
    ]
    days = [(int(line["DAP"]), int(line["DAS"])) for line in expected]
    assert [(row["DAP"], row["DAS"]) for row in run.measured] == days
    # The third line, of day 200 of 1980: 147 are the days after sowing of the line before
    assert expected[2]["DATE"] == "80200"
    assert days[1:4] == [(137, 147), (147, 147), (147, 157)]


def test_a_layer_without_available_water_stops_a_run_without_the_water_balance():
    # DSSAT-CSM: "Floating-point exception - erroneous arithmetic operation", in RETC_VG
    kw = inputs("wheat_layer_without_water", 1, "KSDL8101.WHX", "KSAS8101", "CSCER048")
    assert (kw["soil"].layers[1].slll, kw["soil"].layers[1].sdul) == (0.07, 0.07)
    with pytest.raises(FloatingPointError, match="water retention curve of a soil layer"):
        Session("A").run(**kw)
    # The run with the water balance has a lower limit of 0.06, a difference in single precision
    (run,) = experiment("wheat_layer_with_water")[0]
    assert run.summary["HWAM"] > 1_000
    assert single(single(0.07) - single(0.01)) != single(0.06)


def test_the_texture_class_of_every_soil_is_the_one_of_dssat():
    """Every clay and silt content, in steps of 0.1%, classified by TEXTURECLASS of DSSAT.

    The file has the runs of equal classes of the 501,501 pairs, clay by clay and silt by silt.
    """
    table = gzip.decompress((CASES / "texture_classes.txt.gz").read_bytes()).decode()
    pairs = [(clay, silt) for clay in range(1001) for silt in range(1001 - clay)]
    position = different = 0
    for line in table.splitlines():
        count, name, coarse = line.split()
        for clay, silt in pairs[position : position + int(count)]:
            clay_, silt_ = single(clay / 10.0), single(silt / 10.0)
            sand = single(single(100.0 - clay_) - silt_)
            different += textureclass(clay_, sand, silt_) != (name, coarse == "T")
        position += int(count)
    assert (position, different) == (501_501, 0)


BALANCES = {
    "SoilPiBal.OUT": "inorganic_p_balance",
    "SoilPoBal.OUT": "organic_p_balance",
    "PlantPBal.OUT": "plant_p_balance",
}


@pytest.mark.parametrize(
    "case",
    [
        "maize_organic_phosphorus",
        "maize_organic_phosphorus_century",
        "maize_first_roots",
    ],
)
def test_the_phosphorus_balances_are_written_as_dssat_writes_them(case, tmp_path):
    """Every field, with the sign of a zero, and every line of the closing reports."""
    (run,), _, texts, *_ = experiment(case)
    for name, attribute in BALANCES.items():
        (tmp_path / name).write_text(texts[name], encoding="utf-8")
        (report,) = read_balance_report(tmp_path / name)
        mine = getattr(run, attribute)
        assert len(mine["daily"]) == len(report.rows) > 100, name
        for expected, row in zip(report.rows, mine["daily"]):
            for code, text in expected.items():
                digits = len(text.partition(".")[2])
                if digits:
                    assert f"{row[code]:.{digits}f}" == text, (name, expected["DOY"], code)
                else:
                    assert row[code] == int(text), (name, expected["DOY"], code)
        season = [line.rstrip() for line in mine["season"].splitlines()]
        assert [line for line in report.season if line.strip() and line not in season] == [], name


def written_rows(text: str) -> list[list[dict[str, str]]]:
    """The lines of the table of each run, by heading: the headings are the same in every run."""
    runs: list[list[dict[str, str]]] = []
    codes: list[str] = []
    for line in text.splitlines():
        if line.startswith("*RUN"):
            runs.append([])
        elif line.startswith("@"):
            codes = line[1:].split()
        elif re.match(r" [12]\d{3} \d{3} ", line):
            runs[-1].append(dict(zip(codes, line.split(), strict=True)))
    return runs


@pytest.mark.parametrize(
    "case",
    [
        "rice_record_with_an_error",
        "rice_flood_dates_of_the_run_before",
        "rice_puddled_again",
    ],
)
def test_the_flood_water_of_every_day_is_the_one_of_dssat(case):
    runs, _, texts, *_ = experiment(case)
    tables = written_rows(texts["FloodW.OUT"])
    assert len(tables) == len(runs) and min(len(table) for table in tables) > 80
    for table, run in zip(tables, runs):
        assert len(table) == len(run.flood)
        for line, row in zip(table, run.flood):
            for code, text in line.items():
                assert same(text, row[code], code), (line["YEAR"], line["DOY"], code, row[code])


@pytest.mark.parametrize("case", ["sunflower_water_table", "rice_record_with_an_error"])
def test_the_daily_water_balance_is_written_as_dssat_writes_it(case, tmp_path):
    """Every field, with the sign of a zero, and every line of the closing reports."""
    runs, _, texts, *_ = experiment(case)
    (tmp_path / "SoilWatBal.OUT").write_text(texts["SoilWatBal.OUT"], encoding="utf-8")
    reports = read_balance_report(tmp_path / "SoilWatBal.OUT")
    for report, run in zip(reports, runs, strict=True):
        mine = run.soil_water_balance
        assert len(mine["daily"]) == len(report.rows) > 80
        for expected, row in zip(report.rows, mine["daily"]):
            for code, text in expected.items():
                digits = len(text.partition(".")[2])
                value = f"{row[code]:.{digits}f}" if digits else f"{row[code]:0{len(text)}d}"
                assert value == text, (expected["YEAR"], expected["DOY"], code)
        season = [line.rstrip() for line in mine["season"].splitlines()]
        assert [line for line in report.season if line.strip() and line not in season] == []


def test_a_second_puddling_changes_nothing():
    """The day of the puddling that FLOOD_IRRIG looks for is a variable that nothing sets."""
    (run,) = experiment("rice_puddled_again")[0]
    rice = Experiment.from_filex(CASES / "rice_puddled_again" / "IRPD8501.RIX")
    puddled = [event.idate for event in rice.irrigation(2).events if event.irop == "IR010"]
    assert [day.timetuple().tm_yday for day in puddled] == [74, 75]
    # Nor does it change the soil: the water that drains on the days after is that of the first
    assert len(run.flood) > 90


def test_a_layer_without_roots_stops_nwheat():
    # DSSAT-CSM: "Floating-point exception - erroneous arithmetic operation", in nwheats_cwpot
    kw = inputs("nwheat_layer_without_roots", 1, "SWNR7501.WHX", "SWSW7501", "WHAPS048")
    with pytest.raises(FloatingPointError, match="nwheats_cwpot: the root length density"):
        Session("A").run(**kw)


def test_a_day_without_potential_evapotranspiration_stops_nwheat():
    # DSSAT-CSM: "Floating-point exception - erroneous arithmetic operation", in WH_GROSUB, which
    # divides the evaporation and the transpiration of the day by EO for the canopy temperature
    case = "nwheat_day_without_evapotranspiration"
    kw = inputs(case, 4, "HAAL8303.WHX", "HAAL8303", "WHAPS048")
    with pytest.raises(FloatingPointError, match="a day without potential evapotranspiration"):
        Session("A").run(**kw)


def test_a_layer_saturated_at_its_drained_limit_stops_a_run_without_the_water_balance():
    # DSSAT-CSM: "Floating-point exception - erroneous arithmetic operation", in WTDEPT
    case = "soybean_saturated_without_the_water_balance"
    kw = inputs(case, 2, "KASO0307.SBX", "KASO0307", "CRGRO048")
    assert kw["soil"].layers[-1].sdul == kw["soil"].layers[-1].ssat == 0.345
    with pytest.raises(ZeroDivisionError, match="saturation of soil layer 9 is .*WTDEPT"):
        Session("A").run(**kw)


def test_the_family_of_a_volcanic_soil_has_its_first_blank_in_the_notes():
    # The line of SOILLayerClass for such a soil of the sets, with another profile
    kw = inputs("maize_hedley_data_century", 3, "HGSP5103.MZX", "GHWA0401", "MZCER048")
    kw["soil"] = inputs(
        "maize_hedley_data_century", 9, *EXPERIMENTS["maize_hedley_data_century"][:3]
    )["soil"]
    (run,) = Session("A").run(**kw)
    (note,) = (m for m in run.messages if m.kind == "INFO" and m.errkey == "SOILLay")
    assert "  1      5  ANDISOL           DRAWN FROM SUMO930001, TYPIC ANDISOL" in note.lines


def test_a_soil_of_twenty_layers_stops_cscer():
    # DSSAT-CSM: "Index '21' of dimension 1 of array 'rno3u' above upper bound of 20", in CER_Growth
    kw = inputs("wheat_twenty_layers", 4, "HHSO0107.WHX", "KSAS8101", "CSCER048")
    with pytest.raises(ValueError, match="a soil of 20 layers: DSSAT-CSM stops"):
        Session("A").run(**kw)


def test_drains_that_do_not_fit_in_the_temporary_file_stop_the_run():
    # DSSAT-CSM: "Error in tile drainage data", at the asterisks of the file
    kw = inputs("soybean_drains_too_far", 2, "UFFS7801.SBX", "UFGA7801", "CRGRO048")
    with pytest.raises(ValueError, match="tile drains: FLDS = .* does not fit in its field"):
        Session("A").run(**kw)


def test_a_temperature_of_minus_zero_has_no_sign_in_et_out():
    # OPSPAM adds the temperatures of the day to a sum that starts at zero. OpWeath writes them.
    runs, reference, *_ = experiment("maize_zero_degrees")
    minus = {"ET": set(), "Weather": set()}
    for number, run in enumerate(runs, 1):
        for report, codes in (("ET", ("TMAXA", "TMINA")), ("Weather", ("TMXD", "TMND"))):
            for line, row in zip(reference[number][report], getattr(run, DAILY[report])):
                for code in codes:
                    places = len(line[code].partition(".")[2])
                    assert f"{float(row[code]):.{places}f}" == line[code], (report, line["DOY"])
                    if line[code].startswith("-0.0") and float(line[code]) == 0.0:
                        minus[report].add((line["DOY"], code))
    assert not minus["ET"]
    assert len(minus["Weather"]) == 2


def test_pests_that_eat_more_leaves_than_there_are_stop_cropgro():
    # DSSAT-CSM: "Floating-point exception - erroneous arithmetic operation", in CANOPY: the
    # damages of the FileT leave a negative leaf area, and the exponential overflows
    kw = inputs("peanut_eaten_by_the_pests", 6, "KBPL0301.PNX", "KBPL0301", "CRGRO048")
    with pytest.raises(FloatingPointError, match="CANOPY"):
        Session("A").run(**kw)


def test_a_name_looked_for_after_one_that_detail_cde_does_not_have_stops_the_run():
    # DSSAT-CSM: "Sequential READ or WRITE not allowed after EOF marker", in READ_DETAIL, at the
    # application of a generic fertilizer (FE900, without contents) after one of FE998
    case = ("maize_unknown_fertilizer_then_another", 1, "UFFD8201.MZX", "UFGA8201", "MZCER048")
    with pytest.raises(ValueError, match="DETAIL.CDE was read to its end"):
        Session("A").run(**inputs(*case))


def test_the_name_of_the_crop_after_one_that_detail_cde_does_not_have_stops_the_run():
    # The same error at the end of the season, in OPVIEW, of a run from a batch (mode N) that
    # neither compares nor writes what was measured (OVVEW and SUMRY N)
    kw = inputs("maize_unknown_fertilizer", 1, "UFFU8201.MZX", "UFGA8201", "MZCER048")
    outputs = kw["experiment"].simulation_control(1).outputs
    outputs.sumry = "N"
    assert len(Session("N").run(**kw)) == 1
    outputs.ovvew = "N"
    with pytest.raises(ValueError, match="DETAIL.CDE was read to its end"):
        Session("N").run(**kw)


@pytest.mark.parametrize("code", ["FE000", "FE999", "FEabc"])
def test_a_code_of_fertilizer_that_ipfert_does_not_accept_stops_the_run(code):
    # DSSAT-CSM: error 14 of IPFERT
    kw = inputs("maize_unknown_fertilizer", 1, "UFFU8201.MZX", "UFGA8201", "MZCER048")
    kw["experiment"].fertilizer(1).applications[0].fmcd = code
    with pytest.raises(ValueError, match=f"fertilizer code '{code}' is not valid"):
        Session("A").run(**kw)


def test_the_evapotranspiration_that_cropsim_reports_is_the_one_of_dssat():
    """``EVAPO`` of CROPSIM, compiled, for the weather of 250 days: every bit of its results."""

    def number(text: str) -> float:
        return struct.unpack(">f", bytes.fromhex(text))[0]

    names = ["srad", "clouds", "tmax", "tmin", "tdew", "windsp", "albedo", "ratm", "rcrop", "eo"]
    table = gzip.decompress((CASES / "cropsim_evapo.txt.gz").read_bytes()).decode().splitlines()
    assert len(table) == 250
    token = precision._use_real.set(True)
    try:
        for line in table:
            values = [number(text) for text in line.split()]
            day = SimpleNamespace(**dict(zip(names, values)))
            monteith = evapo(day, day.rcrop, "M")
            budget = evapo(day, day.rcrop, "C")
            assert [*monteith, *budget[-2:]] == values[len(names) :], line
    finally:
        precision._use_real.reset(token)


def test_a_wind_of_almost_nothing_stops_the_evapotranspiration():
    # DSSAT-CSM: "Floating-point exception - erroneous arithmetic operation", in TRATIO
    assert 0.9 < tratio("WH", 380.0, 20.0, 100.0, 3.0) < 1.0
    with pytest.raises(FloatingPointError, match="TRATIO: no aerodynamic resistance"):
        tratio("WH", 380.0, 20.0, 1e-40, 3.0)


def test_an_irrigation_before_the_simulation_stops_a_run_without_the_water_balance():
    # DSSAT-CSM: "First irrigation application date is defined prior to the start of simulation."
    kw = inputs("maize_early_irrigation", 2, "UFIR8201.MZX", "UFGA8201", "MZCER048")
    with pytest.raises(ValueError, match="irrigation is dated before the start of simulation"):
        Session("A").run(**kw)


def test_dssat_does_not_simulate_the_crop_after_a_season_without_weather():
    """The third run is the second treatment of KSAS8101, that alone has 9,000 kg/ha of tops."""
    first, second, third, fourth = experiment("wheat_second_season_without_weather")[0]
    assert first.summary["CWAM"] > 5_000 and len(third.daily) > 250
    assert [run.summary["CWAM"] for run in (second, third, fourth)] == [-99.0] * 3


def test_the_shoots_of_the_leaf_table():
    (run,), _, texts, *_ = experiment("wheat_leaf_table")
    table = texts["Leaves.OUT"].splitlines()
    start = next(k for k, line in enumerate(table) if line.startswith("@"))
    codes = table[start][1:].split()
    leaves = run.leaves["LEAVES"]
    for leaf, line in zip(leaves, table[start + 1 :]):
        for code, text in zip(codes, line.split(), strict=True):
            assert same(text, leaf[code], code), (line, code, leaf[code])
    assert len(leaves) == 12 and table[start + 13].strip() == ""


def test_the_ecotype_is_looked_for_once_a_run():
    runs = experiment("soybean_unknown_ecotype")[0]
    warnings = [[m.errkey for m in run.messages if "SB8801" in m.text] for run in runs]
    assert len(runs) == 2 and len(warnings[0]) == 1 and warnings[1] == []


def test_a_soil_without_densities_stops_a_run_without_balances():
    # DSSAT-CSM: "Error in soil inputs" in SOILDYN (5010), at the asterisks of the file
    kw = inputs("wheat_soil_without_densities", 1, "KSBD8101.WHX", "KSAS8101", "CSCER048")
    with pytest.raises(ValueError, match="SBDM = -99 does not fit in its field"):
        Session("A").run(**kw)


def test_a_run_without_records_left_in_a_long_weather_file_stops():
    # DSSAT-CSM: "Index '0' of dimension 1 of array 'srad_a' below lower bound of 1"
    session = Session("A")
    case = ("wheat_long_weather_file_read", "AZLS1801.WHX", "KSAS8101", "CSCER048")
    seasons = session.run(**inputs(case[0], 1, *case[1:]))
    assert [run.summary["HDAT"] for run in seasons] == [2021001, 2021279]
    with pytest.raises(ValueError, match="no records are left to read at the start of the season"):
        session.run(**inputs(case[0], 2, *case[1:]))


def test_the_organic_phosphorus_of_a_volcanic_soil_with_hedley_data_is_that_of_the_run_before():
    """``SOM23E`` of the run with phosphorus before, in the layers without a regression."""
    kw = [
        inputs("maize_hedley_data_century", n, "HGSP5103.MZX", "GHWA0401", "MZCER048")
        for n in (1, 3, 7, 9)
    ]
    (alone,) = Session("A", outputs=["SoilOrg.OUT"]).run(**kw[3])
    (last,) = experiment("maize_hedley_data_century")[0][3:]
    assert alone.soil_organic[0]["SOPD"] != last.soil_organic[0]["SOPD"]


def test_the_phosphorus_that_a_season_without_weather_reports(tmp_path):
    """The balance of the season before, that does not reach ``SoilPiBal.OUT``."""
    runs, _, texts, *_ = experiment("maize_phosphorus_seasons_without_weather")
    (tmp_path / "SoilPiBal.OUT").write_text(texts["SoilPiBal.OUT"], encoding="utf-8")
    reports = read_balance_report(tmp_path / "SoilPiBal.OUT")
    assert [len(run.inorganic_p_balance) for run in runs] == [2, 2, 0]
    for report, run in zip(reports, runs[:2], strict=True):
        written = [line.rstrip() for line in report.season if line.strip()]
        mine = [line.rstrip() for line in run.inorganic_p_balance["season"].splitlines()]
        assert len(written) > 15 and [line for line in mine if line] == written
    table = texts["SoilPBalSum.OUT"].splitlines()
    start = next(k for k, line in enumerate(table) if line.startswith("@"))
    codes = table[start][1:].split()
    rows = [row for run in runs for row in run.p_balance_summary]
    assert len(rows) == 4
    for row, line in zip(rows, table[start + 1 :], strict=True):
        for code, text in zip(codes, line.split()):
            assert same(text, row[code], code), (line, code, row[code])


def test_a_number_that_does_not_fit_in_a_message_is_asterisks():
    # I4 and F6.2, the formats of DailyWeatherCheck
    control = Control(rnmode="A", yrsim=1981279, yrdoy=1981300)
    log = MessageLog(control)
    with collect(log):
        daily_weather_check(
            control, "IPWTH ", "KSAS8101.WTH", 1234.5, 12345, 1000.0, 20.0, 5.0, 1981300
        )
    assert log.messages[0].lines[2:7] == [
        "Line ****",
        "SRAD = ****** MJ.m-2.d-1",
        "TMAX =  20.00 oC",
        "TMIN =   5.00 oC",
        "RAIN = ****** mm",
    ]


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (-31.0, "  -31.0000000"),
        (0.5, "  0.500000000"),
        (0.0, "   0.00000000"),
        (12345.678, "   12345.6777"),
        (0.01, "   9.99999978E-03"),
    ],
)
def test_a_number_written_without_a_format(value, text):
    assert list_fmt(single(value)) == text
