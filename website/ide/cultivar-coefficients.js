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

// A P number in CROPSIM denotes a different duration than in CERES.
// PHASE=Y recalculates the split between phases 3 and 4 after emergence.
const cropsimCul = {
  ...Object.fromEntries(Array.from({ length: 8 }, (_, i) =>
    ["P" + (i + 1), ["Duration of CROPSIM phase " + (i + 1), thermalTime]])),
  VREQ: ["Vernalization needed for maximum development rate", "days"],
  VBASE: ["Vernalization needed before the first response", "days"],
  VEFF: smallGrainEco.VEFF,
  PPS1: ["Phase 1 development rate reduction for a shorter day", "% per 10 h"],
  PPS2: ["Phase 2 development rate reduction for a shorter day", "% per 10 h"],
  PHINT: phint,
  LA1S: smallGrainEco.LA1S,
  LAFV: smallGrainEco.LAFV,
  LAFR: smallGrainEco.LAFR,
  SHWTS: ["Standard mature shoot dry weight including grain", "g/shoot"],
  "G#WTS": ["Grains per gram of canopy dry weight at anthesis", "grains/g"],
  GWTS: ["Grain weight under optimum conditions", "mg/grain"],
};
const cropsimEco = {
  ...Object.fromEntries(["PARUE", "PARU2", "PHL2", "PHF3", "SLAS", "LSPHS", "LSPHE",
    "TIL#S", "TIPHE", "TIFAC", "TDPHS", "TDPHE", "TDFAC", "RDGS", "HTSTD", "AWNS",
    "KCAN", "GN%S", "GN%MN", "TKFH"].map(k => [k, smallGrainEco[k]])),
  GWTAF: ["Grain weight response to mean temperature in phase 5", "fraction/°C"],
  GWTAT: ["Temperature above which phase 5 affects grain weight", "°C"],
  "G#RF": ["Grain number response to radiation in phase 5", "fraction/(MJ/m²/day)"],
  RTNUP: ["Nitrate uptake per unit root length", "mg N/cm/day"],
  NUPNF: ["Nitrogen concentration adjustment to uptake", "factor"],
  NUPWF: ["Soil water adjustment to nitrogen uptake", "factor"],
  LSENI: ["Leaf senescence during intermediate phases", "%/standard day"],
  TILPE: smallGrainEco.TIPHE,
  TDSF: ["Stress acceleration of tiller death", "factor"],
  "RS%A": ["Reserves in the tops at the start of anthesis", "%"],
  "GM%H": ["Grain moisture at harvest", "%"],
  SSPHS: ["Start of final stem senescence", "growth stage"],
  SSPHE: ["End of final stem senescence", "growth stage"],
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
  PCTLT: ["Lint as a percentage of seed cotton mass", "%"],
  // Extra CROPGRO columns. See DSSAT/dssat-csm-os PR 286 and Plant/CROPGRO/DEMAND.for.
  XMAGE: ["Pod or fruit harvest age in multiple fresh-weight harvests", photothermal],
  XFPHT: ["Time to maximum growth allocation to pods or fruit", photothermal],
  XFINT: ["Initial share of maximum growth allocation to pods or fruit", "fraction"],
  ...ozone,
};

const potato = {
  G2: ["Leaf area expansion rate after tuber initiation", "cm²/m²/day"],
  G3: ["Potential tuber growth rate", "g/m²/day"],
  // PT_GROSUB: tuber demand is full from XSTAGE = 2 + 0.1 / PD on.
  PD: ["Index that limits tuber growth just after tuber induction. Higher values limit it for less time", "index"],
  P2: ["Sensitivity of tuber initiation to long photoperiods", "factor"],
  TC: ["Upper critical temperature for tuber initiation", "°C"],
};

const potatoEco = {
  RUE1: ["Radiation use efficiency before tuber initiation", "g/MJ PAR"],
  RUE2: ["Radiation use efficiency after tuber initiation", "g/MJ PAR"],
};

// Tables for models that cropsimpy has not ported yet, from the headers of the DSSAT 4.8
// files. They exist to tell the models apart: the same code means another thing in each
// (P2 is a delay in days per hour in maize and a thermal time in sorghum; G2 is kernels per
// plant in maize, a partitioning scaler in sorghum and a grain weight in rice). A code
// without an entry shows the generic text, never the definition of another model.
const temperatures = {
  TBASE: ["Base temperature for development", "°C"],
  TOPT: ["Optimum temperature for vegetative development", "°C"],
  ROPT: ["Optimum temperature for reproductive development", "°C"],
};
const emergence = ["Thermal time to emergence per cm of planting depth", "°C·d/cm"];
const juvenile = ["Emergence to end of the juvenile phase", thermalTime];

const sorghum = {
  P1: juvenile,
  P2: ["End of the juvenile phase to panicle initiation under short days", thermalTime],
  P2O: dayLength,
  P2R: ["Delay of panicle initiation per hour of day length above P2O", "°C·d/h"],
  PANTH: ["End of panicle initiation to anthesis", thermalTime],
  P3: ["End of flag leaf expansion to anthesis", thermalTime],
  P4: ["Anthesis to start of grain filling", thermalTime],
  P5: ["Start of grain filling to physiological maturity", thermalTime],
  PHINT: phint,
  G1: ["Scaler for relative leaf size", "factor"],
  G2: ["Scaler for the partitioning of assimilates to the panicle", "factor"],
  PBASE: ["Day length above which development stops. Optional. The standard photoperiod method applies if either value is missing", "h"],
  PSAT: ["Day length below which development is not delayed. Optional. The standard photoperiod method applies if either value is missing", "h"],
};

const sorghumEco = {
  ...temperatures,
  GDDE: emergence,
  RUE: ["Dry matter produced per unit of PAR", "g/MJ"],
  KCAN: kcan,
  STPC: ["Stem growth as a share of potential leaf growth", "fraction"],
  RTPC: ["Root growth as a share of the available carbohydrates", "fraction"],
  TILFC: ["Tillering factor, from none to full tillering", "0–1"],
  PLAM: ["Maximum leaf area of the plant", "cm²/plant"],
};

const rice = {
  P1: ["Basic vegetative phase: emergence to the end of the phase without response to day length, base 9 °C", thermalTime],
  P2R: ["Delay of panicle initiation per hour of day length above P2O", "°C·d/h"],
  P5: ["Start of grain filling to physiological maturity, base 9 °C", thermalTime],
  P2O: dayLength,
  G1: ["Potential spikelets per gram of main culm at anthesis", "spikelets/g"],
  G2: ["Single grain weight under ideal conditions", "g"],
  G3: ["Tillering coefficient relative to IR64", "factor"],
  PHINT: phint,
  THOT: ["Temperature above which heat causes spikelet sterility", "°C"],
  TCLDP: ["Temperature below which cold delays panicle initiation", "°C"],
  TCLDF: ["Temperature below which cold causes spikelet sterility", "°C"],
  ...ozone,
};

const nwheat = {
  VSEN: ["Sensitivity to vernalization", "factor"],
  PPSEN: ["Sensitivity to photoperiod", "factor"],
  P1: juvenile,
  P5: ["Start of grain filling to maturity, base 0 °C", thermalTime],
  PHINT: phint,
  GRNO: ["Kernels per gram of stem at the start of grain filling", "kernels/g"],
  MXFIL: ["Potential kernel growth rate", "mg/kernel/day"],
  STMMX: ["Potential final dry weight of a tiller, without grain", "g/stem"],
  SLAP1: ["Leaf area per unit of leaf mass at emergence", "cm²/g"],
};

const nwheatEco = {
  ...temperatures,
  ROPT: ["Reproductive optimum temperature, unused by NWheat", "°C"],
  P20: ["Day length threshold, unused by NWheat", "h"],
  DSGFT: ["End of ear growth to start of grain filling", thermalTime],
  RUE1: ["Radiation use efficiency before anthesis", "g/MJ PAR"],
  RUE2: ["Radiation use efficiency after anthesis", "g/MJ PAR"],
  KVAL1: ["Canopy light extinction before anthesis", "factor"],
  KVAL2: ["Canopy light extinction after anthesis", "factor"],
  SLAP2: ["Specific leaf area at the end of leaf growth", "cm²/g"],
  TC1P1: ["Intercept of the early tillering response", "factor"],
  TC1P2: ["Slope of the early tillering response", "factor"],
  DTNP1: ["Tillering after terminal spikelet formation", "factor"],
  PLGP1: ["Scale of potential leaf area growth", "factor"],
  PLGP2: ["Exponent of potential leaf area growth", "exponent"],
  P2AF: ["Aeration deficit threshold for root growth", "fraction"],
  P3AF: ["Root extension unaffected by aeration deficit", "mm"],
  P4AF: ["Delay before aeration deficit affects roots", "days"],
  P5AF: ["Exponent of the root aeration response", "exponent"],
  P6AF: ["Delay before aeration deficit affects the crop", "days"],
  ADLAI: ["Aeration limit for leaf expansion", "fraction"],
  ADTIL: ["Aeration limit for tillering", "fraction"],
  ADPHO: ["Aeration limit for photosynthesis", "fraction"],
  STEMN: ["Stem carbon available for grain filling", "fraction"],
  MXNUP: ["Maximum daily nitrogen uptake", "g N/m²/day"],
  MXNCR: ["Maximum nitrogen to carbon ratio in new grain", "ratio"],
  WFNU: ["Exponent of the water response of nitrogen supply", "exponent"],
  PNUPR: ["Potential uptake per unit root length", "mg N/m/day"],
  EXNO3: ["Exponent of the nitrate supply response", "exponent"],
  MNNO3: ["Minimum nitrate supply factor", "factor"],
  EXNH4: ["Exponent of the ammonium supply response", "exponent"],
  MNNH4: ["Minimum ammonium supply factor", "factor"],
  INGWT: ["Initial grain mass", "mg/100 grains"],
  INGNC: ["Initial nitrogen concentration in grain", "fraction"],
  FREAR: ["Progress from end of ear growth to grain filling at stem weight setting", "fraction"],
  MNNCR: ["Minimum nitrogen to carbon ratio in new grain", "ratio"],
  GPPSS: ["First stage of stem accumulation for grain number", "growth stage"],
  GPPES: ["Last stage of stem accumulation for grain number", "growth stage"],
  MXGWT: ["Maximum kernel mass", "mg/kernel"],
  MNRTN: ["Minimum root nitrogen during grain initiation", "fraction"],
  NOMOB: ["Share of accumulated stem mass unavailable for remobilization", "fraction"],
  RTDP1: ["Water response of root extension", "factor"],
  RTDP2: ["Crop stress response of root extension", "factor"],
  TTOP: ["Temperature above which development stops", "°C"],
  VREQ: ["Vernalization required for the maximum development rate", "days"],
  GDDE: emergence,
  TSEN: ["Temperature below which cold damages leaves. Optional: 6 °C if blank", "°C"],
  CDAY: ["Cold-day count for leaf damage. Optional: 15 if blank", "days"],
  ...ozone,
};

const ixim = {
  ...maize,
  AX: ["Area of the largest leaf. Optional: computed from the leaf number if blank", "cm²/leaf"],
  ALL: ["Longevity of the longest-lived leaf. Optional: computed from AX if blank", thermalTime],
};

// IXIM reads no TSEN, CDAY or ozone cell of its own in the ecotype file.
const { TSEN, CDAY, FOZ1, SFOZ1, OBASE, ...iximShared } = maizeEco;
const iximEco = {
  ...iximShared,
  PSTM: ["Share of carbon partitioned to the stem in stages 3 and 4", "0–1"],
  PEAR: ["Share of carbon partitioned to the ear during ear growth. Shares columns with CDAY and cannot be edited independently", "0–1"],
};

// By the code of the model that reads the file (DSSAT's five letters).
const definitions = {
  CSCRP: { CUL: cropsimCul, ECO: cropsimEco },
  CSCER: { CUL: smallGrain, ECO: smallGrainEco },
  MZCER: { CUL: maize, ECO: maizeEco },
  CRGRO: { CUL: cropgro, ECO: cropgroEco },
  SGCER: { CUL: sorghum, ECO: sorghumEco },
  RICER: { CUL: rice },
  WHAPS: { CUL: nwheat, ECO: nwheatEco },
  MZIXM: { CUL: ixim, ECO: iximEco },
  PTSUB: { CUL: potato, ECO: potatoEco },
};

// Models whose cultivars have no ecotype file in DSSAT 4.8 (no .ECO in Data/Genotype).
export const withoutEcotype = new Set(["PIALO", "RICER", "TFCER", "TNARO", "TRARO"]);

// DSSAT names a genotype file with the crop and the last three letters of the model, then
// the version: SGCER048.CUL is CERES-Sorghum, WHCRP048.ECO is wheat on CSCRP. The models
// that share their last letters are told apart by the crop.
const families = { GRO: "CRGRO", FRM: "PRFRM", CRP: "CSCRP" };
const cscer = new Set(["WH", "BA", "RY"]);

/** The model named by a DSSAT genotype file name, or "" for a name that follows no rule. */
export function fileModel(path) {
  const name = String(path ?? "").split(/[\\/]/).pop().toUpperCase();
  const match = name.match(/^([A-Z]{2})([A-Z]{3})\d{3}\.(CUL|ECO|SPE)$/);
  if (!match) return "";
  const [, crop, family] = match;
  if (families[family]) return families[family];
  if (family === "CER" && cscer.has(crop)) return "CSCER";
  return crop + family;
}

// Codes that one model has and no other: a renamed file is known by them. A code that two
// models share never selects (P2R is in the rice and in the sorghum cultivar file, PPSEN in
// CROPGRO and NWheat, GDDE in the maize, sorghum and NWheat ecotype files, DJTI in maize,
// IXIM and millet). `all` asks for every code, `only` for every code and no other (the two of
// the potato ecotypes are also in the NWheat file), the others for any.
const selectors = {
  CUL: [
    ["PTSUB", ["PD", "TC"]],
    ["SGCER", ["PANTH"]],
    ["RICER", ["TCLDP", "TCLDF"]],
    ["WHAPS", ["VSEN", "GRNO"]],
    ["MZIXM", ["AX", "ALL", "P1", "G2"], "all"],
    ["CSCRP", ["G#WTS"]],
    ["CSCER", ["P1V", "P1D"]],
    ["CRGRO", ["CSDL", "EM-FL"]],
    ["MZCER", ["P1", "P2", "P5", "G2", "G3", "PHINT"], "all"],
  ],
  ECO: [
    ["PTSUB", ["RUE1", "RUE2"], "only"],
    ["SGCER", ["TILFC", "PLAM"]],
    ["WHAPS", ["TTOP", "KVAL1"]],
    ["MZIXM", ["PSTM", "PEAR"]],
    ["CSCRP", ["LSENI", "SSPHS"]],
    ["CSCER", ["P2FR1", "VEFF"]],
    ["CRGRO", ["THVAR", "TRIFL"]],
    ["MZCER", ["DJTI", "DSGFT"], "all"],
  ],
};

/**
 * The model that reads a table: the one its file name says, else the one its codes select.
 * "" when neither tells: the coefficients then show the generic text.
 */
export function genotypeModel(path, codes, extension) {
  const named = fileModel(path);
  if (named) return named;
  const columns = new Set(codes.map(name => name.toUpperCase()));
  for (const [model, wanted, mode] of selectors[extension] ?? []) {
    const found = wanted.filter(name => columns.has(name)).length;
    if (mode === "only" && columns.size !== wanted.length) continue;
    if (mode ? found === wanted.length : found > 0) return model;
  }
  return "";
}

/**
 * The description and the unit of a coefficient. `model` is the model that reads the table,
 * as the runtime reports it (from the name of the file, or its title); without it the codes
 * decide. A model without a table, and a code without an entry, show the generic text.
 */
export function coefficientInfo(code, codes, extension, model = "") {
  const table = definitions[model || genotypeModel("", codes, extension)]?.[extension];
  const key = code.toUpperCase();
  const [description, unit] = table && Object.hasOwn(table, key)
    ? table[key] : ["Model-specific coefficient", "—"];
  return { description, unit };
}
