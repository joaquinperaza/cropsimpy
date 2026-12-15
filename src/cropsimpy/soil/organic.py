"""Soil organic matter, CERES (Godwin) method: humus, fresh residues and the surface mulch.

The pools of organic matter are initialized from the soil and from the residues of the
previous crop, the humus and the fresh organic matter decompose, the residues that the crop
sheds are added (roots to the fresh organic matter of each layer, shoots to the mulch) and the
mulch is kept up to date. With the nitrogen balance, every pool has its nitrogen: what the
decomposition releases (mineralization) or needs (immobilization) is passed to the inorganic
nitrogen module. Without it the fresh organic matter does not decompose, because DSSAT-CSM
computes its decomposition together with the nitrogen it releases.

On the day of a tillage operation the part of the mulch that the implement buries is added to
the fresh organic matter of the tilled layers, and their humus and fresh organic matter are
mixed.

On the day of an application of residues or organic fertilizer (see
`cropsimpy.management.residue`), what stays on the surface is added to the mulch and what is
incorporated to the fresh organic matter of the layers.

Phosphorus and flooded soils are not translated.

Arrays keep their Fortran indices: index 0 is the soil surface and layer 1 is the top layer.

Fortran source: ``Soil/CERES_OrganicMatter/SoilOrg.for`` (``SoilOrg``),
``Soil/CERES_OrganicMatter/SoilOrg_init.for`` (``SoilOrg_init``),
``Soil/CERES_OrganicMatter/NCHECK_organic.for`` (``NCHECK_organic``), the end-of-season values
of ``Soil/CERES_OrganicMatter/OpSoilOrg.for`` and ``Soil/SoilUtilities/IPSOIL.for``
(``IPSOIL``, which reads ``RESCH048.SDA``).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from importlib import resources
from math import exp
from typing import TYPE_CHECKING

from cropsimpy.core.fortran import NL, as_written, nint, single
from cropsimpy.management.experiment import InitialConditions

if TYPE_CHECKING:
    from cropsimpy.management.residue import OMAData
from cropsimpy.management.tillage import TillVals
from cropsimpy.soil.mulch import Mulch, mulchlayer
from cropsimpy.soil.soildyn import SoilProp
from cropsimpy.soil.soilmixing import soilmix

FOMCFRAC = 0.4  # Fraction of carbon in fresh organic matter
HUMUSCFRAC = 0.526  # Fraction of carbon in humus (1/1.9)
HUMUSCNRATIO = 10.0  # C:N ratio of humus

# Potential decomposition rates of the humus pool and of the carbohydrate, cellulose and lignin
# of the fresh organic matter, and proportions of carbohydrate and cellulose in residues (the
# defaults of IPSOIL).
DMINR = 8.3e-05
RDCHO = 0.2000
RDCEL = 0.0500
RDLIG = 0.0095
APRCHO = 0.20
APRCEL = 0.70


@dataclass
class ResidueType:
    """Characteristics of a kind of residue (a line of ``RESCH048.SDA``)."""

    restype: str = "RE001"
    crop: str = "--"
    am: float = 32.0  # Area covered per unit dry weight, cm2/g
    watfac: float = 3.8  # Water held at saturation, kg/kg
    extfac: float = 0.80  # Light extinction coefficient of the mulch
    pslig: float = 0.10  # Lignin in surface residue, fraction
    scn: float = 1.0  # N in surface residue, %
    scp: float = 0.1  # P in surface residue, %
    prlig: float = 0.10  # Lignin in root residue, fraction
    rcn: float = 1.0  # N in root residue, %
    rcp: float = 0.02  # P in root residue, %


@cache
def residue_types() -> tuple[ResidueType, ...]:
    """Return the residue characteristics distributed with DSSAT-CSM."""
    types = []
    source = resources.files("cropsimpy") / "data" / "RESCH048.SDA"
    for line in source.read_text(encoding="latin-1").splitlines():
        if not line.strip() or line[0] in "!*@$" or not line.startswith(" RE"):
            continue
        # FORMAT (1X,A5,1X,A2,3F8.0,2(F8.0,2F6.0))
        numbers = [float(line[a:b]) for a, b in _FIELDS]
        types.append(ResidueType(line[1:6], line[7:9], *numbers))
    return tuple(types)


_FIELDS = [(9, 17), (17, 25), (25, 33), (33, 41), (41, 47), (47, 53), (53, 61), (61, 67), (67, 73)]


@dataclass
class ResidueParameters:
    """What ``IPSOIL`` returns for a crop: how its residues cover, hold water and decompose."""

    am: float
    extfac: float
    watfac: float
    prcho: float  # Proportion of carbohydrate
    prcel: float  # Proportion of cellulose
    prlig: float  # Proportion of lignin
    scn: float  # N in surface residue, %
    rcn: float  # N in root residue, %
    pslig: float = 0.10  # Lignin in surface residue, fraction


def ipsoil(crop: str) -> ResidueParameters:
    """Return the characteristics of the residues of a crop (the first kind if it has none)."""
    types = residue_types()
    chosen = types[0]
    if crop != "  ":
        for candidate in types:
            if candidate.crop == crop:
                chosen = candidate
                break
    return _parameters(chosen)


def ipsoil_restype(restype: str) -> ResidueParameters:
    """Return the characteristics of a residue material, by its code (``RE001``...).

    A code that ``RESCH048.SDA`` does not have gets those of the first kind, as in DSSAT-CSM.
    """
    types = residue_types()
    chosen = types[0]
    if restype != "     ":
        for candidate in types:
            if candidate.restype == restype:
                chosen = candidate
                break
    return _parameters(chosen)


def _parameters(chosen: ResidueType) -> ResidueParameters:
    prlig = chosen.prlig
    if prlig < 0:
        prlig = chosen.pslig
    # The three proportions must sum to one.
    reduce_frac = (1.0 - prlig) / (APRCHO + APRCEL)
    rcn = chosen.rcn
    if rcn < 0:
        rcn = chosen.scn
    return ResidueParameters(
        am=chosen.am,
        extfac=chosen.extfac,
        watfac=chosen.watfac,
        prcho=APRCHO * reduce_frac,
        prcel=APRCEL * reduce_frac,
        prlig=prlig,
        scn=chosen.scn,
        rcn=rcn,
        pslig=chosen.pslig,
    )


class SoilOrg:
    """The organic matter module: one method per phase."""

    def __init__(
        self,
        soilprop: SoilProp,
        crop: str,
        initial: InitialConditions | None,
        iswnit: str = "N",
    ) -> None:
        self.soilprop = soilprop
        self.crop = crop
        self.initial = initial
        self.iswnit = iswnit
        self.n_elems = 1 if iswnit == "Y" else 0  # Elements simulated: nitrogen, or none
        self.fpool: list[list[float]] = [
            [0.0] * 4 for _ in range(NL + 1)
        ]  # CH2O, cellulose, lignin
        self.fom: list[float] = [0.0] * (NL + 1)  # Fresh organic matter, kg/ha
        self.fon: list[float] = [0.0] * (NL + 1)  # Its nitrogen, kg/ha
        self.ssomc: list[float] = [0.0] * (NL + 1)  # Humus carbon, kg/ha
        self.ssome: list[float] = [0.0] * (NL + 1)  # Humus nitrogen, kg/ha
        self.cnrat: list[float] = [0.0] * (NL + 1)  # Initial C:N ratio of the humus
        self.litc: list[float] = [0.0] * (NL + 1)  # Carbon of the fresh organic matter, kg/ha
        self.somlit: list[float] = [0.0] * (NL + 1)  # Humus plus fresh organic matter, kg/ha
        self.somlitc: list[float] = [0.0] * (NL + 1)  # Their carbon, kg/ha
        self.somlite: list[float] = [0.0] * (NL + 1)  # Their nitrogen, kg/ha
        self.dltfpool: list[list[float]] = [[0.0] * 4 for _ in range(NL + 1)]
        self.dltfon: list[float] = [0.0] * (NL + 1)
        self.dlthumc: list[float] = [0.0] * (NL + 1)
        self.dlthume: list[float] = [0.0] * (NL + 1)
        # Nitrogen that the decomposition takes from the soil and releases to it, kg/ha/d
        self.imm: list[float] = [0.0] * (NL + 1)
        self.mnr: list[float] = [0.0] * (NL + 1)
        self.newco2: list[float] = [0.0] * (NL + 1)  # Carbon released as CO2 today, kg/ha
        self.dltsrf = 0.0  # Residue added to the surface today, kg/ha
        self.dltsrfn = 0.0  # Its nitrogen, kg/ha
        self.dltsrf_am = 0.0
        self.dltsrf_extfac = 0.0
        self.dltsrf_watfac = 0.0
        self.cumsenwt = 0.0  # Senesced matter added since the start of the season, kg/ha
        self.cumsenn = 0.0  # Its nitrogen, kg/ha
        self.swef = 0.0
        self.tlitc = 0.0  # Carbon in the fresh organic matter of the profile, kg/ha
        self.tlite = 0.0  # Its nitrogen, kg/ha
        self.tsomc = 0.0  # Carbon in the humus of the profile, kg/ha
        self.tsome = 0.0  # Its nitrogen, kg/ha
        self.tominfom = 0.0  # N mineralized from fresh organic matter today, kg/ha
        self.tominsom = 0.0  # N mineralized from humus today, kg/ha
        self.tnimbsom = 0.0  # N immobilized today, kg/ha
        self.sen = ipsoil(crop)
        # Proportions of carbohydrate, cellulose and lignin of the last residue that IPSOIL
        # was asked about: the crop that is simulated, then the last residue applied.
        self.prcho = self.sen.prcho
        self.prcel = self.sen.prcel
        self.prlig = self.sen.prlig

    def seasinit(self, mulch: Mulch) -> None:
        s = self.soilprop
        # Residues of the crop that is simulated: those it sheds during the season.
        self.sen = sen = ipsoil(self.crop)
        self.prcho = sen.prcho
        self.prcel = sen.prcel
        self.prlig = sen.prlig
        mulch.mulch_am = sen.am
        mulch.mul_watfac = sen.watfac
        mulch.mul_extfac = sen.extfac
        mulch.newmulch = 0.0

        self.swef = 0.9 - 0.00038 * (s.dlayr[1] - 30.0) ** 2

        self._init(mulch)

        self.cumsenwt = 0.0
        self.cumsenn = 0.0
        self.dltfon = [0.0] * (NL + 1)
        self.dltfpool = [[0.0] * 4 for _ in range(NL + 1)]
        self.dltsrf = 0.0
        self.dltsrfn = 0.0
        self.dlthumc = [0.0] * (NL + 1)
        self.dlthume = [0.0] * (NL + 1)
        self.imm = [0.0] * (NL + 1)
        self.mnr = [0.0] * (NL + 1)
        self.newco2 = [0.0] * (NL + 1)
        self._integrate(mulch)

    def _init(self, mulch: Mulch) -> None:
        """Set the initial pools from the soil and the initial conditions (``SoilOrg_init``)."""
        s = self.soilprop
        nlayr = s.nlayr
        n_elems = self.n_elems
        depmax = s.ds[nlayr]
        fom = [0.0] * (NL + 1)
        self.fon = [0.0] * (NL + 1)
        self.ssomc = [0.0] * (NL + 1)
        self.ssome = [0.0] * (NL + 1)

        # Initial conditions, as the input module passes them: IPSLIN's defaults when the
        # experiment has none, its checks when nitrogen is simulated, and the rounding of the
        # temporary file.
        ic = self.initial
        if ic is None:
            prev_crop = "  "
            icrt = icnod = icres = icren = icrid = 0.0
            icrip = 100.0
        else:
            prev_crop = (ic.pcr or "  ").ljust(2)[:2]
            icrt = -99.0 if ic.icrt is None else ic.icrt
            icnod = -99.0 if ic.icnd is None else ic.icnd
            icres = -99.0 if ic.icres is None else ic.icres
            icren = -99.0 if ic.icren is None else ic.icren
            icrip = -99.0 if ic.icrip is None else ic.icrip
            icrid = -99.0 if ic.icrid is None else ic.icrid
            if self.iswnit == "Y":
                icrt = max(icrt, 0.0)
                icnod = max(icnod, 0.0)
                icres = max(icres, 0.0)
                icren = max(icren, 0.0)
                icrid = max(icrid, 0.0)
                if icrip < 0.0:
                    icrip = 100.0
            icrt = float(nint(icrt))
            icnod = float(nint(icnod))
            icres = float(int(icres))
            icren = as_written(max(icren, -9.0), 2)
            icrip = as_written(icrip, 0)
            icrid = as_written(icrid, 0)
        icrt = max(icrt, 0.0)
        icnod = max(icnod, 0.0)
        if icrip < 0.01:
            icrip = 0.0
        if icrid < 0.01:
            icrid = 0.0
        if icrid < 0.01:
            icrip = 0.0

        # Residues of the previous crop.
        previous = ipsoil(prev_crop)

        if icres > 1.0e-3:
            ressol = icres * icrip / 100.0  # Incorporated in the soil
            ressoln = icren / 100.0 * ressol
            ressrf = icres - ressol  # Left on the surface
            ressrfn = icren / 100.0 * ressrf  # kg[N]/ha
        else:
            ressrf = 0.0
            ressol = 0.0
            ressoln = 0.0
            ressrfn = 0.0

        mulch.mulchmass = ressrf
        mulch.mulchn = ressrfn
        mulch.mulch_am = previous.am
        mulch.mul_extfac = previous.extfac
        mulch.mul_watfac = previous.watfac

        if ressol > 0.001:
            # Distribute the incorporated residue evenly over the incorporation depth.
            resdepth = max(icrid, s.ds[1])
            depth = 0.0
            for layer in range(1, nlayr + 1):
                hold = depth  # Depth to the top of the layer
                depth = depth + s.dlayr[layer]  # Depth to the bottom of the layer
                if resdepth <= depth:
                    factor = (resdepth - hold) / resdepth
                else:
                    factor = s.dlayr[layer] / resdepth
                fom[layer] = fom[layer] + ressol * factor
                if n_elems > 0:
                    self.fon[layer] = self.fon[layer] + ressoln * factor  # kg/ha
                if depth >= resdepth:
                    break

        if icrt + icnod > 1.0e-4:
            # N of the root residues.
            icrtn = icrt * previous.rcn / 100.0 if n_elems > 0 else 0.0

            # Root residues decrease exponentially with depth.
            wrn = [0.0] * (NL + 1)
            wsum = 0.0
            for layer in range(1, nlayr + 1):
                if layer > 1:
                    depth = s.ds[layer - 1] + s.dlayr[layer] / 2.0
                else:
                    depth = s.dlayr[layer] / 2.0
                wrn[layer] = exp(-3.0 * depth / depmax) * s.bd[layer] * s.dlayr[layer]
                wsum = wsum + wrn[layer]
            for layer in range(1, nlayr + 1):
                factor = wrn[layer] / wsum if wsum > 0.0 else 0.0
                fom[layer] = fom[layer] + (icrt + icnod) * factor
                if n_elems > 0:
                    self.fon[layer] = self.fon[layer] + (icrtn + 0.30 / 6.25 * icnod) * factor

        for layer in range(1, nlayr + 1):
            # Humus carbon from the organic carbon of the soil. It is kept in single
            # precision, as in DSSAT-CSM: see _integrate.
            self.ssomc[layer] = single(s.oc[layer] * 1000.0 * s.bd[layer] * s.dlayr[layer])

            if n_elems > 0:
                if s.totorgn[layer] > 0.001:
                    # The organic N of the soil is known.
                    self.ssome[layer] = s.totorgn[layer]  # kg/ha
                    self.cnrat[layer] = self.ssomc[layer] / self.ssome[layer]
                    # The C:N ratio of the humus is not allowed to be less than 10.
                    if self.cnrat[layer] < 10.0:
                        self.cnrat[layer] = 10.0
                        self.ssome[layer] = self.ssomc[layer] / self.cnrat[layer]
                else:
                    # Not known: a C:N ratio of 10 is assumed.
                    self.cnrat[layer] = 10.0
                    self.ssome[layer] = self.ssomc[layer] / self.cnrat[layer]
                self.ssome[layer] = max(self.ssome[layer], 0.01)

        for layer in range(1, nlayr + 1):
            self.fpool[layer][1] = fom[layer] * previous.prcho
            self.fpool[layer][2] = fom[layer] * previous.prcel
            self.fpool[layer][3] = fom[layer] * previous.prlig

        mulchlayer(mulch)

    def rate(
        self,
        senwt: Sequence[float],
        sene: Sequence[float],
        nh4: Sequence[float],
        no3: Sequence[float],
        st: Sequence[float],
        sw: Sequence[float],
        mulch: Mulch | None = None,
        yrdoy: int = 0,
        tillvals: TillVals | None = None,
        omadata: "OMAData | None" = None,
    ) -> None:
        """Compute today's changes of the pools.

        ``senwt`` is the matter that the crop shed yesterday (index 0: on the surface; then by
        layer), kg/ha, and ``sene`` its nitrogen. ``nh4`` and ``no3`` are the ammonium and the
        nitrate of the layers (mg N per kg of soil), ``st`` and ``sw`` their temperature and
        water content. ``tillvals`` holds today's tillage, if the soil is tilled on ``yrdoy``:
        part of the ``mulch`` is then incorporated and the pools of the layers are mixed.
        ``omadata`` holds the residues and organic fertilizers applied, today's if its date is
        ``yrdoy``.
        """
        s = self.soilprop
        nlayr = s.nlayr
        n_elems = self.n_elems
        sen = self.sen
        self.dltfon = [0.0] * (NL + 1)
        dltfom = 0.0
        self.dltfpool = [[0.0] * 4 for _ in range(NL + 1)]
        self.dltsrf = 0.0
        self.dltsrfn = 0.0
        self.dlthumc = [0.0] * (NL + 1)
        self.dlthume = [0.0] * (NL + 1)

        self.imm = [0.0] * (NL + 1)
        self.mnr = [0.0] * (NL + 1)

        newco2_fom = [0.0] * (NL + 1)
        newco2_hum = [0.0] * (NL + 1)
        self.newco2 = [0.0] * (NL + 1)

        # Senesced plant matter: shoots to the surface, roots to the soil layers.
        sensum = sum(senwt)
        if sensum > 0.0:
            self.dltsrf = self.dltsrf + senwt[0]
            self.dltsrf_am = sen.am
            self.dltsrf_extfac = sen.extfac
            self.dltsrf_watfac = sen.watfac
            if n_elems > 0:
                self.dltsrfn = self.dltsrfn + sene[0]  # kg[N]/ha
            self.cumsenwt = self.cumsenwt + senwt[0]
            if n_elems > 0:
                self.cumsenn = self.cumsenn + sene[0]
            for layer in range(1, nlayr + 1):
                if n_elems > 0:
                    self.dltfon[layer] = self.dltfon[layer] + sene[layer]
                add = senwt[layer]
                self.dltfpool[layer][1] = self.dltfpool[layer][1] + add * sen.prcho
                self.dltfpool[layer][2] = self.dltfpool[layer][2] + add * sen.prcel
                self.dltfpool[layer][3] = self.dltfpool[layer][3] + add * sen.prlig
                self.cumsenwt = self.cumsenwt + senwt[layer]
                if n_elems > 0:
                    self.cumsenn = self.cumsenn + sene[layer]

        # Organic matter applied today
        if omadata is not None and yrdoy == omadata.resdat:
            applied = ipsoil_restype(omadata.restype)
            self.prcho = applied.prcho
            self.prcel = applied.prcel
            self.prlig = applied.prlig
            if self.prlig < 0:
                self.prlig = 0.10

            # Applied organic matter on the surface, kg[dry weight]/ha
            self.dltsrf = self.dltsrf + omadata.reswt[0]
            self.dltsrf_am = applied.am
            self.dltsrf_watfac = applied.watfac
            self.dltsrf_extfac = applied.extfac
            if n_elems > 0:
                self.dltsrfn = self.dltsrfn + omadata.rese[0]

            # ... and in the soil layers
            for layer in range(1, nlayr + 1):
                if n_elems > 0:
                    self.dltfon[layer] = self.dltfon[layer] + omadata.rese[layer]
                add = omadata.reswt[layer]  # kg[dry matter]/ha
                self.dltfpool[layer][1] = self.dltfpool[layer][1] + add * self.prcho
                self.dltfpool[layer][2] = self.dltfpool[layer][2] + add * self.prcel
                self.dltfpool[layer][3] = self.dltfpool[layer][3] + add * self.prlig

        # Tillage today: the surface residue is incorporated and the organic matter of the
        # layers is mixed down to the tillage depth.
        if (
            tillvals is not None
            and mulch is not None
            and tillvals.ntil > 0
            and yrdoy == tillvals.tildate
        ):
            tdep = tillvals.tildep
            tilresinc = tillvals.tilresinc

            # Surface mulch to be incorporated
            resinc = mulch.mulchmass * tilresinc / 100.0
            resincn = mulch.mulchn * tilresinc / 100.0

            if resinc > 0.001 and tdep > 0.001:
                self.dltsrf = self.dltsrf - resinc
                self.dltsrfn = self.dltsrfn - resincn

                # It is distributed through the tillage depth.
                depth = 0.0
                for layer in range(1, nlayr + 1):
                    hold = depth  # Depth to the top of the layer
                    depth = depth + s.dlayr[layer]  # Depth to the bottom of the layer
                    if tdep <= depth:
                        fr = (tdep - hold) / tdep
                    else:
                        fr = s.dlayr[layer] / tdep

                    # The residue is added to the carbohydrate, cellulose and lignin
                    # pools of the layer, in the proportions of the last residue that
                    # IPSOIL was asked about: the crop that is simulated or, after an
                    # application of organic matter, the residue applied.
                    add = resinc * fr
                    self.dltfpool[layer][1] = self.dltfpool[layer][1] + add * self.prcho
                    self.dltfpool[layer][2] = self.dltfpool[layer][2] + add * self.prcel
                    self.dltfpool[layer][3] = self.dltfpool[layer][3] + add * self.prlig
                    self.dltfon[layer] = self.dltfon[layer] + resincn * fr  # kg[N]/ha

                    if depth >= tdep:
                        break

            # Mixing: today's changes are added to the pools first.
            mixpct = tillvals.tilmix
            soilmix(self.ssomc, self.dlthumc, 0, s.dlayr, mixpct, nlayr, tdep)
            for layer in range(1, nlayr + 1):
                self.ssomc[layer] = single(self.ssomc[layer])  # See _integrate.
            soilmix(self.fon, self.dltfon, 1, s.dlayr, mixpct, nlayr, tdep)
            if n_elems > 0:
                soilmix(self.ssome, self.dlthume, 0, s.dlayr, mixpct, nlayr, tdep)
            for pool in (1, 2, 3):
                fpool = [row[pool] for row in self.fpool]
                dltfpool = [row[pool] for row in self.dltfpool]
                soilmix(fpool, dltfpool, 1, s.dlayr, mixpct, nlayr, tdep)
                for layer in range(1, nlayr + 1):
                    self.fpool[layer][pool] = fpool[layer]
                    self.dltfpool[layer][pool] = dltfpool[layer]

        dmod1 = s.dmod

        self.tominfom = 0.0
        self.tominsom = 0.0
        self.tnimbsom = 0.0
        dltni1 = 0.0
        snh4no3 = 0.0

        for layer in range(1, nlayr + 1):
            # Water factor
            if sw[layer] <= s.dul[layer]:
                # The top layer can dry below the lower limit, to air-dry.
                ad = s.ll[layer] * self.swef if layer == 1 else s.ll[layer]
                wfsom = (sw[layer] - ad) / (s.dul[layer] - ad)
            else:
                # Excess water as a fraction of the maximum excess (at saturation).
                xl = (sw[layer] - s.dul[layer]) / (s.sat[layer] - s.dul[layer])
                wfsom = 1.0 - 0.5 * xl

            # The soil is never flooded here.
            phmin = s.ph[layer] / 3.0 - 1.1
            wfsom = max(min(wfsom, 1.0), 0.0)
            phmin = max(min(phmin, 1.0), 0.0)

            # Temperature factor
            tfsom = (st[layer] - 5.0) / 30.0
            tfsom = max(min(tfsom, 1.0), 0.0)
            if st[layer] < 5.0:
                tfsom = 0.0

            if n_elems > 0:
                sno3 = no3[layer] / s.kg2ppm[layer]
                snh4 = nh4[layer] / s.kg2ppm[layer]
                snh4no3 = sno3 + snh4
                snh4no3 = max(snh4no3, 0.0)

            # Fresh organic matter decomposes only if there is some.
            self.fom[layer] = self.fpool[layer][1] + self.fpool[layer][2] + self.fpool[layer][3]
            if self.fom[layer] >= 1.0e-3:
                cmf = wfsom + 0.25  # From the rice model
                cmf = max(min(cmf, 1.0), 0.0)

                if n_elems > 0:
                    # C:N ratio of the fresh organic matter, with the mineral N of the soil.
                    if self.fon[layer] + snh4no3 > 1.0e-6:
                        cnr = (FOMCFRAC * self.fom[layer]) / (self.fon[layer] + snh4no3)
                    else:
                        cnr = 25.0
                    # C:N ratio factor, with a critical ratio of 25.
                    cnrf = exp(-0.693 * (cnr - 25.0) / 25.0)
                    cnrf = min(cnrf, 1.0)
                else:
                    cnrf = 1.0

                # Decomposition factor from temperature, water and C:N ratio.
                if self.fom[layer] < 5.0:
                    decfact = 0.0
                else:
                    decfact = tfsom * wfsom * cnrf

                # Fraction that decomposes, over the three pools.
                fomfrac = (
                    decfact
                    * (
                        self.fpool[layer][1] * RDCHO
                        + self.fpool[layer][2] * RDCEL
                        + self.fpool[layer][3] * RDLIG
                    )
                    / self.fom[layer]
                )

                # N needed to decompose a unit of fresh organic matter (upland soil).
                reqn = 0.02

                if n_elems > 0:
                    # The residue immobilizes N only if it has less than 2% of it.
                    immobn = fomfrac * self.fom[layer] * (reqn - self.fon[layer] / self.fom[layer])
                    immobn = max(immobn, 0.0)

                    # The decomposition is limited by the mineral N available.
                    ni_avail = max(0.0, snh4no3)
                    if immobn > ni_avail:
                        redfact = ni_avail / immobn
                        immobn = ni_avail
                        fomfrac = fomfrac * redfact
                        decfact = decfact * redfact

                    decomp1 = self.fpool[layer][1] * decfact * RDCHO
                    decomp2 = self.fpool[layer][2] * decfact * RDCEL
                    decomp3 = self.fpool[layer][3] * decfact * RDLIG

                    self.dltfpool[layer][1] = self.dltfpool[layer][1] - decomp1
                    self.dltfpool[layer][2] = self.dltfpool[layer][2] - decomp2
                    self.dltfpool[layer][3] = self.dltfpool[layer][3] - decomp3
                    dltfom = decomp1 + decomp2 + decomp3

                    # 80% of what decomposes goes to CO2, the rest to the humus.
                    newco2_fom[layer] = 0.8 * FOMCFRAC * dltfom

                    # Change of the N of the fresh organic matter (and of the inorganic N).
                    dltni1 = immobn - fomfrac * self.fon[layer]
                    self.dltfon[layer] = self.dltfon[layer] + dltni1
                    if dltni1 < 0.0:
                        self.tominfom = self.tominfom + (-dltni1)
                    else:
                        self.tnimbsom = self.tnimbsom + dltni1
            else:
                decfact = 0.0
                fomfrac = 0.0
                immobn = 0.0
                cmf = 1.0
                dltni1 = 0.0
                dltfom = 0.0

            # Decomposition of the humus: it depends on the environment, not on the C:N ratio.
            humfrac = DMINR * tfsom * cmf * dmod1 * phmin
            self.dlthumc[layer] = self.dlthumc[layer] - humfrac * self.ssomc[layer]

            newco2_hum[layer] = humfrac * self.ssomc[layer]
            self.newco2[layer] = newco2_hum[layer] + newco2_fom[layer]

            # 20% of the carbon of the decomposed fresh organic matter becomes humus.
            self.dlthumc[layer] = self.dlthumc[layer] + 0.2 * FOMCFRAC * dltfom

            if n_elems > 0:
                # Humus N: less what decomposes, plus 20% of that of the fresh organic matter.
                dltni2 = -humfrac * self.ssome[layer] + 0.2 * fomfrac * self.fon[layer]
                self.dlthume[layer] = self.dlthume[layer] + dltni2
                if dltni2 < 0.0:
                    self.tominsom = self.tominsom + (-dltni2)
                else:
                    self.tnimbsom = self.tnimbsom + dltni2

                # Net N release from humus and fresh organic matter.
                nnom = -dltni1 - dltni2
                if nnom >= 0.0:
                    self.mnr[layer] = nnom
                else:
                    self.imm[layer] = -nnom

    def integr(self, mulch: Mulch) -> None:
        self._integrate(mulch)

    def _integrate(self, mulch: Mulch) -> None:
        """Update the pools and the mulch (the phases ``SEASINIT`` and ``INTEGR``)."""
        s = self.soilprop
        n_elems = self.n_elems
        for layer in range(1, s.nlayr + 1):
            # The humus carbon of a layer is some 10 000 kg/ha and changes by less than 1 kg/ha
            # a day. In single precision each sum is rounded to about 0.001 kg/ha, always to
            # the same side while the daily change stays alike: over a season DSSAT-CSM's
            # value drifts by several hundredths of kg/ha, which shows in the CO2 emission
            # that is worked out from it (CO2EM). The sum is rounded here in the same way.
            self.ssomc[layer] = single(self.ssomc[layer] + self.dlthumc[layer])
            self.fpool[layer][1] = self.fpool[layer][1] + self.dltfpool[layer][1]
            self.fpool[layer][2] = self.fpool[layer][2] + self.dltfpool[layer][2]
            self.fpool[layer][3] = self.fpool[layer][3] + self.dltfpool[layer][3]
            self.fom[layer] = self.fpool[layer][1] + self.fpool[layer][2] + self.fpool[layer][3]
            self.somlit[layer] = self.ssomc[layer] / HUMUSCFRAC + self.fom[layer]  # kg[OM]/ha

            self.litc[layer] = self.fom[layer] * FOMCFRAC
            self.somlitc[layer] = self.ssomc[layer] + self.litc[layer]

            if n_elems > 0:
                self.ssome[layer] = self.ssome[layer] + self.dlthume[layer]
                self.fon[layer] = self.fon[layer] + self.dltfon[layer]
                self.somlite[layer] = self.ssome[layer] + self.fon[layer]

        # NCHECK_organic: values that are almost nothing are set to zero.
        for layer in range(1, s.nlayr + 1):
            if self.fom[layer] < 0.00001:
                self.fom[layer] = 0.0
            if self.ssomc[layer] < 0.00001:
                self.ssomc[layer] = 0.0
            for pool in (1, 2, 3):
                if self.fpool[layer][pool] < 0.00001:
                    self.fpool[layer][pool] = 0.0
            if n_elems > 0:
                if self.fon[layer] < 0.00001:
                    self.fon[layer] = 0.0
                if self.ssome[layer] < 0.00001:
                    self.ssome[layer] = 0.0

        # Totals of the profile
        self.tlite = 0.0
        self.tlitc = 0.0
        self.tsomc = 0.0
        self.tsome = 0.0
        for layer in range(1, s.nlayr + 1):
            self.tlite = self.tlite + self.fon[layer]
            self.tlitc = self.tlitc + self.litc[layer]
            self.tsomc = single(self.tsomc + self.ssomc[layer])  # In single precision too
            self.tsome = self.tsome + self.ssome[layer]

        # Surface residue: the properties of the mulch are the mass-weighted means.
        dltsrf = self.dltsrf
        if dltsrf > 1.0e-6:
            total = mulch.mulchmass + dltsrf
            mulch.mulch_am = (mulch.mulch_am * mulch.mulchmass + self.dltsrf_am * dltsrf) / total
            mulch.mul_extfac = (
                mulch.mul_extfac * mulch.mulchmass + self.dltsrf_extfac * dltsrf
            ) / total
            mulch.mul_watfac = (
                mulch.mul_watfac * mulch.mulchmass + self.dltsrf_watfac * dltsrf
            ) / total
            mulch.newmulch = dltsrf
        mulch.mulchmass = mulch.mulchmass + dltsrf
        if n_elems > 0:
            mulch.mulchn = mulch.mulchn + self.dltsrfn  # kg/ha
        self.somlitc[0] = mulch.mulchmass * FOMCFRAC
        self.litc[0] = mulch.mulchmass * FOMCFRAC
        self.somlite[0] = mulch.mulchn

        mulchlayer(mulch)

    def summary(self, cumres: float = 0.0) -> dict[str, float]:
        """Return the end-of-season values that ``OpSoilOrg`` sends to ``Summary.OUT``.

        ``cumres`` is the organic matter applied during the season, kg/ha.
        """
        values = {
            "RECM": cumres,
            "OCTAM": self.somlitc[0] + self.tsomc + self.tlitc,
            "OCAM": self.tsomc + self.tlitc,
        }
        if self.iswnit == "Y":
            values["ONTAM"] = self.somlite[0] + self.tsome + self.tlite
            values["ONAM"] = self.tsome + self.tlite
        return values
