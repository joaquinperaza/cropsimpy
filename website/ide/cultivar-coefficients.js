// Definitions and units follow the DSSAT 4.8 cultivar and ecotype headers in
// tests/data/inputs. The same code can mean different things in different crops.
const thermalTime = "°C·d";
const photothermal = "photothermal days";
const phint = ["Thermal time between successive leaf tips", thermalTime];
const kcan = ["Canopy light extinction coefficient for PAR", "factor"];

const smallGrain = {
  P1V: ["Vernalization required at the optimum temperature", "days"],
  P1D: ["Development rate reduction for a 10-hour shorter day", "% per 10 h"],
  P5: ["Grain filling after the lag phase", thermalTime],
  G1: ["Kernels per gram of canopy at anthesis", "kernels/g"],
  G2: ["Kernel weight under optimum conditions", "mg/kernel"],
  G3: ["Mature tiller dry weight including grain, without stress", "g/tiller"],
  PHINT: phint,
};

const smallGrainEco = {
  P1: ["End of juvenile phase to terminal spikelet", thermalTime],
  P2FR1: ["Share of P2 from terminal spikelet to jointing", "fraction"],
  P2: ["Terminal spikelet to end of leaf growth", thermalTime],
  P3: ["End of leaf growth to end of spike growth", thermalTime],
  P4FR1: ["Share of P4 from end of spike growth to anthesis", "fraction"],
  P4FR2: ["Share of P4 spent in anthesis", "fraction"],
  P4: ["End of spike growth to start of grain filling", thermalTime],
  VEFF: ["Development rate reduction without vernalization", "fraction"],
  PARUE: ["Dry matter per unit of PAR before the last leaf", "g/MJ"],
  PARU2: ["Dry matter per unit of PAR after the last leaf", "g/MJ"],
  PHL2: ["Leaves produced in phyllochron phase 2", "leaves"],
  PHF3: ["Phyllochron multiplier in phase 3", "factor"],
  LA1S: ["Standard area of the first leaf", "cm²"],
  LAFV: ["Leaf area increase during vegetative growth", "fraction/leaf"],
  LAFR: ["Leaf area increase during reproductive growth", "fraction/leaf"],
  SLAS: ["Standard specific area of the first leaf", "cm²/g"],
  LSPHS: ["Start of final leaf senescence", "growth stage"],
  LSPHE: ["End of final leaf senescence", "growth stage"],
  "TIL#S": ["Leaf number at the start of tillering", "leaf number"],
  TIPHE: ["End of tillering", "growth stage"],
  TIFAC: ["Tiller initiation rate relative to the phyllochron", "factor"],
  TDPHS: ["Start of tiller death", "growth stage"],
  TDPHE: ["End of tiller death", "growth stage"],
  TDFAC: ["Tiller death rate at twice the standard tiller weight", "%/standard day"],
  RDGS: ["Early root depth growth rate", "cm/standard day"],
  HTSTD: ["Standard canopy height", "cm"],
  AWNS: ["Awn length score, from absent to very long", "score 0–10"],
  KCAN: kcan,
  "RS%S": ["Share of stem assimilates stored as reserves", "%"],
  "GN%S": ["Standard grain nitrogen concentration", "%"],
  "GN%MN": ["Minimum grain nitrogen concentration", "%"],
  TKFH: ["Lethal temperature when fully hardened", "°C"],
};

const maize = {
  P1: ["Emergence to end of the juvenile phase", thermalTime],
  P2: ["Development delay per hour above the critical day length", "days/h"],
  P5: ["Silking to physiological maturity", thermalTime],
  G2: ["Maximum number of kernels per plant", "kernels/plant"],
  G3: ["Optimum kernel filling rate during linear growth", "mg/kernel/day"],
  PHINT: phint,
};

const ozone = {
  FOZ1: ["Sensitivity of photosynthesis to ozone", "factor"],
  SFOZ1: ["Sensitivity of leaf senescence to ozone", "factor"],
  OBASE: ["Damage threshold for the 7-hour mean ozone concentration", "ppb"],
};

// The MZCER048 file spells P2O with a zero. The model accepts both spellings.
const dayLength = ["Day length above which development can slow", "h"];
const rice = {
  P1: ["Emergence to the end of the juvenile phase, base 9 °C", thermalTime],
  P2R: ["Delay in panicle initiation per hour above P2O", "°C·d/h"],
  P5: ["Start of grain filling to maturity, base 9 °C", thermalTime],
  P2O: dayLength,
  G1: ["Potential spikelets per gram of main culm dry matter at anthesis", "spikelets/g"],
  G2: ["Single grain weight under optimum conditions", "g/grain"],
  G3: ["Tillering relative to IR64 under optimum conditions", "factor"],
  PHINT: phint,
  THOT: ["Temperature above which heat increases spikelet sterility", "°C"],
  TCLDP: ["Temperature below which cold delays panicle initiation", "°C"],
  TCLDF: ["Temperature below which cold increases spikelet sterility", "°C"],
  ...ozone,
};

const maizeEco = {
  TBASE: ["Base temperature for development", "°C"],
  TOPT: ["Optimum temperature for vegetative development", "°C"],
  ROPT: ["Optimum temperature for reproductive development", "°C"],
  P20: dayLength,
  P2O: dayLength,
  DJTI: ["Minimum time from end of juvenile phase to tassel initiation", "days"],
  GDDE: ["Thermal time to emergence per cm of planting depth", "°C·d/cm"],
  DSGFT: ["Silking to start of effective grain filling", thermalTime],
  RUE: ["Dry matter produced per unit of PAR", "g/MJ"],
  KCAN: kcan,
  TSEN: ["Temperature below which cold damages leaves", "°C"],
  CDAY: ["Cold-day count for leaf damage", "days"],
  ...ozone,
};

const sorghum = {
  P1: ["Emergence to the end of the juvenile phase", thermalTime],
  P2: ["End of the juvenile phase to panicle initiation under short days", thermalTime],
  P2O: dayLength,
  P2R: ["Delay in panicle initiation per hour above P2O", "°C·d/h"],
  PANTH: ["Panicle initiation to anthesis", thermalTime],
  P3: ["End of flag leaf expansion to anthesis", thermalTime],
  P4: ["Anthesis to the start of grain filling", thermalTime],
  P5: ["Start of grain filling to physiological maturity", thermalTime],
  PHINT: phint,
  G1: ["Relative leaf size", "factor"],
  G2: ["Allocation of assimilates to the panicle", "factor"],
  PBASE: ["Day length above which development is delayed indefinitely", "h"],
  PSAT: ["Day length below which development is not delayed", "h"],
};

const sorghumEco = {
  TBASE: maizeEco.TBASE,
  TOPT: maizeEco.TOPT,
  ROPT: maizeEco.ROPT,
  GDDE: maizeEco.GDDE,
  RUE: maizeEco.RUE,
  KCAN: kcan,
  STPC: ["Stem growth relative to potential leaf growth", "ratio"],
  RTPC: ["Share of available carbohydrates allocated to roots", "fraction"],
  TILFC: ["Tillering from none (0) to full (1)", "factor"],
  PLAM: ["Maximum leaf area per plant", "cm²/plant"],
};

const cropgro = {
  CSDL: ["Critical day length for reproductive development", "h"],
  PPSEN: ["Slope of the development response to day length", "1/h"],
  "EM-FL": ["Emergence to first flower", photothermal],
  "FL-SH": ["First flower to first pod", photothermal],
  "FL-SD": ["First flower to first seed", photothermal],
  "SD-PM": ["First seed to physiological maturity", photothermal],
  "FL-LF": ["First flower to end of leaf expansion", photothermal],
  LFMAX: ["Maximum leaf photosynthesis at 30 °C and high light", "mg CO₂/m²/s"],
  SLAVR: ["Specific leaf area under standard conditions", "cm²/g"],
  SIZLF: ["Maximum area of a fully expanded leaf", "cm²"],
  XFRT: ["Maximum share of daily growth allocated to seeds and shells", "fraction"],
  WTPSD: ["Maximum weight per seed", "g/seed"],
  SFDUR: ["Seed filling duration for a pod cohort", photothermal],
  SDPDV: ["Mean number of seeds per pod", "seeds/pod"],
  PODUR: ["Time to reach final pod load under optimum conditions", photothermal],
  THRSH: ["Maximum seed share of seed and shell weight at maturity", "%"],
  SDPRO: ["Protein content of seeds by weight", "g/g"],
  SDLIP: ["Oil content of seeds by weight", "g/g"],
};

const cropgroEco = {
  MG: ["Maturity group", "group number"],
  TM: ["Temperature adaptation indicator", "code"],
  THVAR: ["Minimum relative reproductive development rate under long days", "fraction"],
  "PL-EM": ["Planting to emergence", "thermal days"],
  "EM-V1": ["Emergence to first true leaf", "thermal days"],
  "V1-JU": ["First true leaf to end of the juvenile phase", "thermal days"],
  "JU-R0": ["Minimum time for floral induction", photothermal],
  PM06: ["Share of the flower-to-pod period before the first peg in peanut", "fraction"],
  PM09: ["Share of the seed-to-maturity period available for seed set", "fraction"],
  LNGSH: ["Growth duration of an individual shell", photothermal],
  "R7-R8": ["Physiological maturity to harvest maturity", "days"],
  "FL-VS": ["First flower to last leaf on the main stem", photothermal],
  TRIFL: ["Rate of leaf appearance on the main stem", "leaves/thermal day"],
  RWDTH: ["Width per node relative to the species standard", "ratio"],
  RHGHT: ["Height per node relative to the species standard", "ratio"],
  R1PPO: ["Shift in critical day length after first flower", "h"],
  OPTBI: ["Minimum temperature for normal progress toward flowering", "°C"],
  SLOBI: ["Rate reduction per degree below OPTBI", "1/°C"],
  // Extra soybean columns. See DSSAT/dssat-csm-os PR 286 and Plant/CROPGRO/DEMAND.for.
  XMAGE: ["Pod or fruit harvest age in multiple fresh-weight harvests", photothermal],
  XFPHT: ["Time to maximum growth allocation to pods or fruit", photothermal],
  XFINT: ["Initial share of maximum growth allocation to pods or fruit", "fraction"],
  ...ozone,
};

export function coefficientInfo(code, codes, extension) {
  const columns = codes.map(name => name.toUpperCase());
  const has = name => columns.includes(name);
  let definitions;
  if (extension === "CUL") {
    if (has("P1V") || has("P1D")) definitions = smallGrain;
    else if (has("CSDL") || has("PPSEN")) definitions = cropgro;
    else if (has("TCLDP") && has("TCLDF")) definitions = rice;
    else if (has("PANTH")) definitions = sorghum;
    else if (has("P1") && has("P2") && has("G2")) definitions = maize;
  } else if (extension === "ECO") {
    if (has("P2FR1") || has("VEFF")) definitions = smallGrainEco;
    else if (has("THVAR") || has("TRIFL")) definitions = cropgroEco;
    else if (has("TILFC") && has("PLAM")) definitions = sorghumEco;
    else if (has("DJTI") || has("GDDE")) definitions = maizeEco;
  }
  const key = code.toUpperCase();
  const [description, unit] = definitions && Object.hasOwn(definitions, key)
    ? definitions[key] : ["Model-specific coefficient", "—"];
  return { description, unit };
}
