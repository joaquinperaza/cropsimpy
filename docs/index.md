---
exact_title: true
title: cropsimpy — DSSAT crop modeling in Python
description: Explore cropsimpy, a pure-Python implementation of the DSSAT Cropping System Model. Run examples in your browser and browse the Python API.
---

--8<-- "README.md:intro"

[Open the Web IDE](/ide/){ .md-button .md-button--primary target="_blank" rel="noopener" }
[Download the desktop IDE](web-ide.md){ .md-button }

Try the examples in your browser or download the desktop preview for macOS, Windows or Linux.
You can move your files between the two editions as a workspace ZIP.

--8<-- "README.md:status"

## Try it in your browser

This is the real package, running in your browser: nothing is installed and nothing is sent to
a server. Edit the code, for example the treatment number, and press **Run**.

```pyrun
from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

# A wheat experiment distributed with DSSAT: Kansas, 1981-82, nitrogen by irrigation.
experiment = Experiment.from_filex("KSAS8101.WHX")
cultivar = Cultivar.from_cul("WHCER048.CUL", "IB0488")

result = simulate(
    experiment,
    6,  # treatment: 1 to 6
    weather=Weather.from_wth("KSAS8101.WTH", "KSAS8201.WTH"),
    soil=Soil.from_sol("SOIL.SOL", "IBWH980018"),
    cultivar=cultivar,
    ecotype=Ecotype.from_eco("WHCER048.ECO", cultivar.eco),
    species=Species.from_spe("WHCER048.SPE"),
)

print(experiment.treatment(6).tname)
print(f"Grain yield      {result.summary['HWAM']:6.0f} kg/ha")
print(f"Biomass          {result.summary['CWAM']:6.0f} kg/ha")
print(f"Nitrogen uptake  {result.summary['NUCM']:6.0f} kg/ha")
```

The examples in the [API reference][cropsimpy] run the same way. Start with
[`simulate`][cropsimpy.core.simulation.simulate]: it shows how to change the nitrogen dose and
the rain of a season.

--8<-- "README.md:details"

## License

BSD 3-Clause. cropsimpy is derived from [DSSAT-CSM](https://github.com/DSSAT/dssat-csm-os),
which is distributed under the same license. cropsimpy is an independent project: it is not
affiliated with or endorsed by the DSSAT Foundation.
