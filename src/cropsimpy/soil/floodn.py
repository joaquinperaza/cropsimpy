"""The nitrogen of the flood water (DSSAT-CSM ``FLOOD_CHEM``, ``FCHEM``, ``FLOODI``).

In a field with bunds the flood water holds urea, ammonium and nitrate: the fertilizer that the
application method leaves on the surface, and what diffuses from the top soil layer. Through
the day, hour by hour while the algae are active or in the ten days after an application, and
in one step otherwise, the urea hydrolyses, the algae immobilize nitrogen (and give it back
when they die or the flood dries up), the pH of the water swings with the activity of the
algae, ammonia volatilizes with the wind over the water, ammonium nitrifies in the oxidized
layer at the surface of the soil, and the three forms move between the flood water, the
oxidized layer and the soil (`cropsimpy.soil.oxlayer.equil2`). The flood water loses nitrogen
with the water that percolates into the soil and with the water that goes over the bunds.

The nitrogen switch of the simulation controls (``NSWIT``) turns off the loss of ammonia from
the flood water (7) and the loss of N with the water over the bunds (10).

The routines share with the oxidized layer of an upland soil (`cropsimpy.soil.oxlayer.OxLayer`)
its nitrogen, its thickness and the ammonia lost.

Fortran source: ``Soil/FloodN/Flood_Chem.for`` (``FLOOD_CHEM``, ``DRYUP``, ``NRUNOFF``,
``PERC_N``), ``Soil/FloodN/FCHEM.for`` (``FCHEM``), ``Soil/FloodN/FLOODI.for`` (``FLOODI``)
and the daily values that ``Soil/FloodN/OPFLOODN.for`` (``OpFloodN``) writes to
``FloodN.OUT``; ``FloodNType`` of ``Utilities/ModuleDefs.for``.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from cropsimpy.core import precision
from cropsimpy.core.precision import rounded as r32
from cropsimpy.core.precision import soil_kernel
from cropsimpy.management.flood import FloodWat
from cropsimpy.soil.oxlayer import AMMONIUM, NITRATE, UREA, OxLayer, equil2
from cropsimpy.soil.soildyn import SoilProp


@dataclass
class FloodN:
    """The nitrogen of the flood water, as the modules share it (``FloodNType``), kg N/ha."""

    ndat: int = 0  # Days after transplanting (rice only)
    algfon: float = 0.0  # N of the algae that died or dried up today, to the top layer
    fldh4c: float = 0.0  # Ammonium and nitrate of the flood water, mg/l
    fldn3c: float = 0.0
    fldu: float = 0.0  # Urea, ammonium and nitrate of the flood water
    fldn3: float = 0.0
    fldh4: float = 0.0
    frnh4u: float = 0.0  # Uptake by the crop from the flood water (rice only)
    frno3u: float = 0.0
    dltfurea: float = 0.0  # Today's changes
    dltfnh4: float = 0.0
    dltfno3: float = 0.0

    def keep(self, old: "FloodN") -> None:
        """Take what only the rice model writes from the record of the run before."""
        self.ndat = old.ndat
        self.frnh4u = old.frnh4u
        self.frno3u = old.frno3u


class FChem:
    """The chemistry of the flood water through the day (``FCHEM``)."""

    def __init__(self) -> None:
        self.seasinit()
        self.kill = 0  # Days the activity of the algae has fallen
        self.fldh3c = 0.0  # Ammonia of the flood water, mg/l
        self.hef = 0.0  # Evaporation of the hour, mm
        # What the daily output shows
        self.fldh4c = 0.0  # Ammonium and nitrate of the flood water, mg/l
        self.fldn3c = 0.0
        self.fuhydr = 0.0  # Urea hydrolysed in the last step, kg N/ha
        self.amloss = 0.0  # Ammonia lost today, kg N/ha
        self.oxrntrf = 0.0  # Nitrified in the oxidized layer today, kg N/ha

    def keep(self, old: "FChem") -> None:
        """Copy FCHEM's saved locals that SEASINIT leaves untouched.

        Until FCHEM next runs its RATE phase, OPFLOODN prints the last flooded
        day's concentrations and rates, even across treatments. These are
        distinct from the nitrogen pools FLOOD_CHEM resets for each season.
        """
        self.kill = old.kill
        self.hef = old.hef
        self.fldh3c = old.fldh3c
        self.fldh4c = old.fldh4c
        self.fldn3c = old.fldn3c
        self.fuhydr = old.fuhydr
        self.amloss = old.amloss
        self.oxrntrf = old.oxrntrf

    def seasinit(self) -> None:
        self.fpi = 0.5
        self.yalga = r32(0.1)  # Yesterday's activity of the algae
        self.algact = r32(0.1)  # Activity of the algae, 0-1
        self.fti = 1.0  # Temperature index, 0-1
        self.fph = 7.0  # pH of the flood water

    @soil_kernel
    def rate(self, chem: "FloodChem", floodwat: FloodWat, soil: "FloodSoil") -> None:
        """Today's changes of the flood water, the oxidized layer and the top soil layer."""
        s = soil.soilprop
        ox = chem.oxlayr
        floodn = chem.floodn
        flood = floodwat.flood
        bd1 = chem.bd1
        oxlt = ox.oxlt
        dlayr = s.dlayr
        surcec = chem.surcec
        oxmin3 = chem.oxmin3
        oxmin4 = chem.oxmin4
        sw1 = r32(soil.sw[1])
        yrdoy = soil.yrdoy
        yrdry = floodwat.yrdry
        tmin = r32(soil.tmin)
        tmax = r32(soil.tmax)
        xhlai = r32(soil.xhlai)

        # The flood N, the top layer and the oxidized layer with today's changes so far
        tmpfurea = r32(floodn.fldu + floodn.dltfurea)
        tmpfno3 = r32(floodn.fldn3 + floodn.dltfno3)
        tmpfnh4 = r32(floodn.fldh4 + floodn.dltfnh4)

        tmpurea = r32(soil.urea[1] + soil.dlturea[1])
        tmpno3 = r32(soil.sno3[1] + soil.dltsno3[1])
        tmpnh4 = r32(soil.snh4[1] + soil.dltsnh4[1])

        tmpoxu = r32(ox.oxu + ox.dltoxu)
        tmpoxn3 = r32(ox.oxn3 + ox.dltoxn3)
        tmpoxh4 = r32(ox.oxh4 + ox.dltoxh4)

        # Concentrations of N in the flood water
        self.fldh4c = r32(r32(tmpfnh4 * 100.0) / flood)
        self.fldn3c = r32(r32(tmpfno3 * 100.0) / flood)

        oxfac = r32(1.00 / (r32(r32(bd1 * oxlt) * r32(1.0e-01))))
        algaln = 0.0
        walb = r32(0.1)
        frad = r32(r32(r32(soil.srad) * (r32(1.0 - walb))) * precision.exp(r32(-r32(0.65) * xhlai)))
        chem.ali = r32(1.0 - precision.exp(r32(-frad / 5.0)))

        # Potential hydrolysis
        ak = r32(r32(0.008) + r32(r32(0.005) * r32(s.oc[1])))
        ak = min(ak, 1.0)

        # The evaporation of the flood water by hour (AMPEF is 0.38 of the day's)
        ampef = r32(r32(0.38) * floodwat.ef)
        self.amloss = 0.0
        self.oxrntrf = 0.0
        ftemp = r32((r32(tmax + tmin)) * 0.5)

        if ftemp < 30.0:
            self.fti = r32((r32(ftemp - 15.0)) * r32(0.1))
        elif ftemp >= 30.0:
            self.fti = r32(1.0 - r32((r32(ftemp - 30.0)) * r32(0.05)))
        self.fti = min(self.fti, 1.0)

        # Biological activity of the flood water
        elag = min(chem.fni, self.fpi, chem.ali, self.fti)
        self.algact = r32(r32(elag * (r32(3.0 - self.algact))) * self.algact)
        if xhlai > 1.0:
            self.algact = min(self.algact, chem.ali)
        self.algact = min(self.algact, 1.00)
        self.algact = max(self.algact, r32(0.10))
        fldni = r32(tmpfnh4 + tmpfno3)

        if not chem.akill:
            if not chem.immobil:
                if algaln > fldni:
                    chem.algfix = algaln
                algaln = fldni
                algaln = max(algaln, chem.algfix)
                # The N in the algae at the peak of their growth: at most 8 kg N/ha
                if algaln >= chem.algfix and algaln > r32(0.8):
                    algaln = min(algaln, 8.0)
                    tmpfno3 = r32(tmpfno3 - r32(r32(algaln * tmpfno3) / fldni))
                    tmpfnh4 = r32(tmpfnh4 - r32(r32(algaln * tmpfnh4) / fldni))
                    chem.immobil = True
                    chem.algfix = algaln
                elif self.kill == 1 and fldni > 0.0:
                    tmpfno3 = r32(tmpfno3 - r32(r32(algaln * tmpfno3) / fldni))
                    tmpfnh4 = r32(tmpfnh4 - r32(r32(algaln * tmpfnh4) / fldni))
                    chem.immobil = True
                    chem.algfix = algaln
            if self.yalga <= self.algact:
                self.kill = 0
            else:
                self.kill = self.kill + 1
                if self.kill == 2:
                    # The algae die: their N goes to the soil.
                    chem.akill = True
                    chem.algfon = r32(chem.algfon + chem.algfix)
                    chem.algfix = 0.0

        self.yalga = self.algact

        if self.algact >= r32(0.2) or yrdoy < chem.lfd10:
            ox.dailycalc = False
            ihday = 12
            ist = 1
            ihr = 12
        else:
            ox.dailycalc = True
            ihday = 1
            ist = 6
            ihr = 6

        for i in range(ist, ihr + 1):
            k = r32(7 - i)
            if i > 6:
                k = i - 6
            htmfac = r32(
                r32(r32(r32(0.931) + r32(r32(0.114) * k)) - r32(r32(0.0703) * r32(k**2)))
                + r32(r32(0.0053) * r32(k**3))
            )
            # First approximation of the temperature of the flood water
            ftemp = r32(tmin + r32(htmfac * (r32(r32(tmax + 2.0) - tmin))))
            if i == 13:
                ftemp = tmin

            # The evaporation of the hour (the hours 7 to 9 keep that of hour 6)
            if i <= 6 or i > 9:
                self.hef = r32(
                    r32(ampef * precision.sin(r32(r32(r32(3.141593) * float(i)) / 12.0)))
                    + r32(0.08)
                )
            self.hef = abs(self.hef)

            # Indices of the biological activity
            if i == 6:
                chem.fni = r32(r32((r32(self.fldh4c + self.fldn3c)) / 15.0) + r32(0.10))
            chem.fni = min(chem.fni, 1.0)
            phshift = r32(0.5 + r32(2.0 * self.algact))

            # Hydrolysis of urea, by the organic carbon of the top layer or by the activity of
            # the algae, whichever is greater
            tempfu = r32(r32(r32(0.04) * ftemp) - r32(0.2))
            tempfu = min(tempfu, r32(0.9))
            ualgct = r32(r32(0.1) * self.algact)
            self.fuhydr = r32(r32(max(ak, ualgct) * tempfu) * tmpfurea)
            tmpfurea = r32(tmpfurea - self.fuhydr)
            tmpfnh4 = r32(tmpfnh4 + self.fuhydr)

            if i <= 6 or i > 8:
                self.fph = r32(
                    7.0 + r32(phshift * precision.sin(r32(r32(r32(3.1412) * float(i)) / 12.0)))
                )
                # The hydrolysis of urea raises the pH of the flood water.
                if self.fuhydr > r32(0.05):
                    fuhydrc = r32(r32(self.fuhydr * 100.0) / flood)
                    fuhydrm = r32(r32(fuhydrc * r32(0.001)) / 14.0)
                    phfuhyd = min(10.0, -precision.log10(fuhydrm))
                    self.fph = r32(self.fph + r32(r32(chem.ali * (r32(10.0 - phfuhyd))) / 10.0))
            self.fph = max(self.fph, 7.0)

            # Loss of ammonia: the ammonia of the flood water
            tk = r32(ftemp + 273.0)
            self.fldh4c = r32(r32(tmpfnh4 * 100.0) / flood)
            self.fldn3c = r32(r32(tmpfno3 * 100.0) / flood)
            if i <= 6 or i > 9 or self.fldh3c >= self.fldh4c:
                self.fldh3c = r32(
                    self.fldh4c
                    / (
                        r32(
                            1.0
                            + precision.power(
                                10.0,
                                (r32(r32(r32(0.09018) + r32(r32(2729.92) / tk)) - self.fph)),
                            )
                        )
                    )
                )
                self.fldh3c = max(0.0, self.fldh3c)
            fldh3 = r32(r32(self.fldh3c * flood) * r32(0.01))
            wind = r32(r32(7.15) * self.hef)
            if xhlai > 1.0:
                wind = r32(r32(5.75 * self.hef) / (r32(xhlai * 1.5)))
            aloghk = r32(
                r32(
                    r32(r32(155.559) - r32(r32(8621.06) / tk))
                    - r32(r32(25.6767) * precision.log(tk))
                )
                + r32(r32(0.035388) * tk)
            )
            hk = precision.exp(aloghk)
            fnh3m = r32(r32(self.fldh3c * r32(0.001)) / 14.0)
            fnh3p = max(0.0, r32(r32(10.0 * fnh3m) / hk))
            amlos1 = 0.0
            if fnh3p > 0.0:
                amlos1 = r32(
                    r32(r32(r32(0.036) * fnh3p) + r32(r32(0.0082) * wind))
                    + r32(r32(r32(r32(0.000036) * r32(fnh3p**2)) * wind) * flood)
                )
            if chem.nswitch == 7:
                amlos1 = 0.0  # Loss of ammonia from the flood water switched off
            if fnh3p <= 0.0:
                amlos1 = 0.0
            if self.fldh3c <= 0.0 or amlos1 <= 0.0:
                amlos1 = 0.0
            fldh3 = min(fldh3, tmpfnh4)
            amlos1 = min(amlos1, fldh3)
            tmpfnh4 = r32(tmpfnh4 - amlos1)
            self.amloss = r32(self.amloss + amlos1)
            ox.totaml = r32(ox.totaml + amlos1)
            self.fldh4c = r32(r32(tmpfnh4 * 100.0) / flood)

            # Nitrification in the oxidized layer, whose thickness comes from the flood
            tfactor = precision.exp(r32(r32(-6572 / tk) + r32(21.4)))
            wf2 = r32(0.15)
            phfact = r32(r32(r32(0.3) * r32(s.ph[1])) - r32(1.65))
            phfact = min(phfact, 1.0)
            phfact = max(phfact, 0.0)
            rntrfi = r32(r32(r32(tfactor * wf2) * phfact) / 13.0)
            rntrfi = min(rntrfi, r32(0.90))
            hoxrnt = r32(r32(r32(rntrfi * tmpnh4) * oxlt) / dlayr[1])
            xmin = r32(0.001)
            hoxrnt = max(0.0, min(hoxrnt, r32(tmpnh4 - xmin)))
            tmpnh4 = r32(tmpnh4 - hoxrnt)
            tmpno3 = r32(tmpno3 + hoxrnt)
            self.oxrntrf = r32(self.oxrntrf + hoxrnt)

            tmpoxn3 = r32(tmpno3 / oxfac)
            tmpoxu = r32(tmpurea / oxfac)
            tmpoxh4 = r32(tmpnh4 / oxfac)

            # The equilibria after the nitrification
            tmpfurea, tmpoxu, tmpurea = equil2(
                bd1, surcec, dlayr, flood, ihday, UREA, oxlt, oxmin3, oxmin4, sw1, yrdoy, yrdry,
                tmpfurea, tmpoxu, tmpurea,
            )  # fmt: skip
            tmpfno3, tmpoxn3, tmpno3 = equil2(
                bd1, surcec, dlayr, flood, ihday, NITRATE, oxlt, oxmin3, oxmin4, sw1, yrdoy,
                yrdry, tmpfno3, tmpoxn3, tmpno3,
            )  # fmt: skip
            tmpfnh4, tmpoxh4, tmpnh4 = equil2(
                bd1, surcec, dlayr, flood, ihday, AMMONIUM, oxlt, oxmin3, oxmin4, sw1, yrdoy,
                yrdry, tmpfnh4, tmpoxh4, tmpnh4,
            )  # fmt: skip

        # The changes of the day: flood water
        floodn.dltfurea = r32(max(0.0, tmpfurea) - floodn.fldu)
        if r32(floodn.dltfurea + floodn.fldu) < r32(1.0e-9) and floodn.fldu > r32(1.0e-5):
            floodn.dltfurea = -floodn.fldu
        floodn.dltfno3 = r32(max(0.0, tmpfno3) - floodn.fldn3)
        if r32(floodn.dltfno3 + floodn.fldn3) < r32(1.0e-9) and floodn.fldn3 > r32(1.0e-5):
            floodn.dltfno3 = -floodn.fldn3
        floodn.dltfnh4 = r32(max(0.0, tmpfnh4) - floodn.fldh4)
        if r32(floodn.dltfnh4 + floodn.fldh4) < r32(1.0e-9) and floodn.fldh4 > r32(1.0e-5):
            floodn.dltfnh4 = -floodn.fldh4

        # Oxidized layer
        ox.dltoxu = r32(max(0.0, tmpoxu) - ox.oxu)
        ox.dltoxh4 = r32(max(0.0, tmpoxh4) - ox.oxh4)
        ox.dltoxn3 = r32(max(0.0, tmpoxn3) - ox.oxn3)

        # Top soil layer
        soil.dlturea[1] = r32(max(0.0, tmpurea) - soil.urea[1])
        soil.dltsno3[1] = r32(max(0.0, tmpno3) - soil.sno3[1])
        soil.dltsnh4[1] = r32(max(0.0, tmpnh4) - soil.snh4[1])

    def daily_output(self, chem: "FloodChem", floodwat: FloodWat) -> dict[str, float]:
        """Return the values that ``OpFloodN`` writes to ``FloodN.OUT``.

        The activity and the concentrations are those of the last day the field was flooded.
        """
        return {
            "FLNI": chem.fni,
            "FALI": chem.ali,
            "FLTI": self.fti,
            "FALG": self.algact,
            "FLPH": self.fph,
            "FLUR": chem.floodn.fldu,
            "FL4N": chem.floodn.fldh4,
            "FL4C": self.fldh4c,
            "FL3C": self.fldh3c,
            "FL3N": self.fldn3c,
            "FUHY": self.fuhydr,
            "AMLS": self.amloss,
            "OXRN": self.oxrntrf,
            "EFAD": floodwat.ef,
            "FLBD": chem.bd1,
            "FLOD": floodwat.flood,
        }


@dataclass
class FloodSoil:
    """What the flood chemistry is told of the soil and the weather today."""

    soilprop: SoilProp
    yrdoy: int
    sw: Sequence[float]
    sno3: Sequence[float]
    snh4: Sequence[float]
    urea: Sequence[float]
    dltsno3: list[float]
    dltsnh4: list[float]
    dlturea: list[float]
    srad: float = 0.0
    tmax: float = 0.0
    tmin: float = 0.0
    xhlai: float = 0.0


class FloodChem:
    """The nitrogen of the flood water: one method per phase (``FLOOD_CHEM``).

    ``oxlayr`` is the oxidized layer of the inorganic N module, whose nitrogen, thickness and
    ammonia lost the flood shares; ``nswitch`` is the nitrogen switch and ``iswnit`` the
    nitrogen option.
    """

    def __init__(self, oxlayr: OxLayer, nswitch: int, iswnit: str = "Y") -> None:
        self.oxlayr = oxlayr
        self.nswitch = nswitch
        self.iswnit = iswnit
        self.floodn = FloodN()
        self.fchem = FChem()
        self.lfd10 = 0  # Tenth day after the last fertilizer application

    def seasinit(self, soilprop: SoilProp, nbund: int) -> None:
        """Start a season (``FLOOD_CHEM`` and, in a field with bunds, ``FCHEM``)."""
        s = soilprop
        f = self.floodn
        f.fldu = 0.0
        f.fldh4 = 0.0
        f.fldn3 = 0.0
        f.fldh4c = 0.0
        f.fldn3c = 0.0
        f.algfon = 0.0
        f.dltfurea = 0.0
        f.dltfno3 = 0.0
        f.dltfnh4 = 0.0
        self.oxlayr.totaml = 0.0
        self.fni = r32(0.1)  # Index of the N of the flood water, 0-1
        self.ali = 1.0  # Light index, 0-1
        self.immobil = False  # The algae have immobilized N
        self.akill = False  # The algae have died
        self.algfix = 0.0  # N in the algae, kg/ha
        self.algact = r32(0.1)
        self.algfon = 0.0
        self.bd1 = r32(s.bd[1])
        self.bd2 = r32(s.bd[2])
        self.surcec = r32(s.cec[1])
        self.oxlayr.oxlt = max(r32(0.50 - r32(r32(0.1) * r32(s.oc[1]))), r32(0.01))
        self.oxmin3 = 0.0
        self.oxmin4 = 0.0
        self.cumfnro = 0.0  # N lost in the water over the bunds, kg/ha
        self.cumpercn = 0.0  # N of the flood water that percolated, kg/ha
        self.cumfnu = 0.0  # N taken up from the flood water by the crop, kg/ha
        self.totfloodn = 0.0  # N in the flood water, kg/ha
        if nbund > 0:
            # FCHEM: its activity indices and the ammonia lost
            self.fchem.seasinit()
            self.oxlayr.totaml = 0.0
            self.fni = r32(0.1)
            self.immobil = False
            self.algfix = 0.0
            self.ali = 1.0

    @soil_kernel
    def rate(self, floodwat: FloodWat, soil: FloodSoil, lfd10: int) -> None:
        """Compute today's changes of the flood N and of its exchange with the soil."""
        s = soil.soilprop
        f = self.floodn
        ox = self.oxlayr
        self.lfd10 = lfd10
        self.algfon = 0.0  # N of the algae to the top layer today
        f.dltfnh4 = r32(f.dltfnh4 + f.frnh4u)
        f.dltfno3 = r32(f.dltfno3 + f.frno3u)
        self.surcec = max(r32(s.cec[1]), 0.0)

        po = [0.0] * len(s.bd)
        for layer in range(1, s.nlayr + 1):
            po[layer] = r32(1.0 - r32(r32(s.bd[layer]) / r32(2.65)))

        # Puddling compacts the top layers of a rice field (POROSITY)
        bdp = bdp2 = 0.0
        if floodwat.puddled:
            bdp = r32(r32(r32(s.bd[1]) * r32(s.bd[1])) / (r32(po[1] + r32(s.bd[1]))))
            bdp2 = r32(r32(r32(s.bd[2]) * r32(s.bd[2])) / (r32(po[2] + r32(s.bd[2]))))
            bdp = max(bdp, r32(0.40))
            bdp2 = max(bdp2, r32(0.40))
        if floodwat.puddled and f.ndat > 0:
            self.bd1 = r32(bdp + r32(r32((r32(r32(s.bd[1]) - bdp)) * f.ndat) / 65.0))
            self.bd2 = r32(bdp2 + r32(r32((r32(r32(s.bd[2]) - bdp2)) * f.ndat) / 65.0))
            self.bd1 = min(max(0.0, self.bd1), r32(s.bd[1]))
            self.bd2 = min(max(0.0, self.bd2), r32(s.bd[2]))
        else:
            self.bd1 = r32(s.bd[1])
            self.bd2 = r32(s.bd[2])
        ox.bd1 = self.bd1

        flood = floodwat.flood
        if flood > 0.0:
            self._perc_n(floodwat, soil)
            if floodwat.frunoff > 0.0 and self.nswitch != 10:
                self._nrunoff(floodwat)

        self.oxmin4 = 0.0
        self.oxmin3 = 0.0

        if soil.yrdoy == floodwat.yrdry:
            # The flood water has just dried up.
            self._dryup(soil)
        elif soil.yrdoy == floodwat.yrwet:
            # A new flood
            self._floodi(floodwat, soil)

        if flood > 0.0:
            self.fchem.rate(self, floodwat, soil)

        f.algfon = self.algfon

    @soil_kernel
    def _perc_n(self, floodwat: FloodWat, soil: FloodSoil) -> None:
        """The N of the flood water that percolates with the water (``PERC_N``)."""
        f = self.floodn
        ox = self.oxlayr
        infilt = floodwat.infilt
        if infilt > 0.0 and self.iswnit == "Y":
            percfrac = r32(infilt / floodwat.flood)
            percfrac = max(0.0, min(1.0, percfrac))
            perch4 = r32(percfrac * f.fldh4)
            percn3 = r32(percfrac * f.fldn3)
            percu = r32(percfrac * f.fldu)
            f.dltfnh4 = r32(f.dltfnh4 - perch4)
            f.dltfno3 = r32(f.dltfno3 - percn3)
            f.dltfurea = r32(f.dltfurea - percu)
            soil.dltsnh4[1] = r32(soil.dltsnh4[1] + perch4)
            soil.dltsno3[1] = r32(soil.dltsno3[1] + percn3)
            soil.dlturea[1] = r32(soil.dlturea[1] + percu)
            ox.dltoxu = r32(ox.dltoxu + percu)
            ox.dltoxn3 = r32(ox.dltoxn3 + percn3)
            ox.dltoxh4 = r32(ox.dltoxh4 + perch4)
            self.cumpercn = r32(r32(r32(self.cumpercn + percu) + percn3) + perch4)

    @soil_kernel
    def _nrunoff(self, floodwat: FloodWat) -> None:
        """The N of the flood water lost with the water over the bunds (``NRUNOFF``)."""
        f = self.floodn
        fracloss = max(0.0, min(1.0, r32(floodwat.frunoff / floodwat.flood)))
        f.dltfurea = max(-f.fldu, r32(f.dltfurea - r32(fracloss * f.fldu)))
        f.dltfno3 = max(-f.fldn3, r32(f.dltfno3 - r32(fracloss * f.fldn3)))
        f.dltfnh4 = max(-f.fldh4, r32(f.dltfnh4 - r32(fracloss * f.fldh4)))
        fnro = r32(fracloss * (r32(r32(f.fldu + f.fldn3) + f.fldh4)))
        self.cumfnro = r32(self.cumfnro + fnro)

    @soil_kernel
    def _dryup(self, soil: FloodSoil) -> None:
        """The flood N goes to the soil when the flood dries up (``DRYUP``)."""
        f = self.floodn
        ox = self.oxlayr
        # The N of the algae goes back to the soil.
        if not self.akill and self.immobil:
            self.algfon = r32(self.algfon + self.algfix)
        soil.dltsno3[1] = r32(soil.dltsno3[1] + f.fldn3)
        soil.dltsnh4[1] = r32(soil.dltsnh4[1] + f.fldh4)
        soil.dlturea[1] = r32(soil.dlturea[1] + f.fldu)
        ox.dltoxn3 = r32(ox.dltoxn3 + f.fldn3)
        ox.dltoxh4 = r32(ox.dltoxh4 + f.fldh4)
        ox.dltoxu = r32(ox.dltoxu + f.fldu)
        f.fldh4 = 0.0
        f.fldn3 = 0.0
        f.fldu = 0.0
        self.algact = r32(0.1)
        self.algfix = 0.0
        self.akill = False
        self.immobil = False
        if soil.yrdoy >= self.lfd10:
            ox.dailycalc = True

    @soil_kernel
    def _floodi(self, floodwat: FloodWat, soil: FloodSoil) -> None:
        """The first day of a new flood (``FLOODI``)."""
        s = soil.soilprop
        f = self.floodn
        ox = self.oxlayr
        bd1 = self.bd1
        perc = floodwat.perc
        oc1 = r32(s.oc[1])
        fac1 = r32(1.0 / (r32(r32(bd1 * r32(1.0e-01)) * r32(s.dlayr[1]))))

        ox.oxlt = r32(
            r32(r32(r32(0.078) + (r32(r32(0.94) * perc))) - r32(r32(0.03) * oc1))
            - r32(r32(r32(0.14) * perc) * oc1)
        )
        if ox.oxlt <= 0.0:
            ox.oxlt = r32(0.01)
        oxfac = r32(1.0 / (r32(r32(bd1 * ox.oxlt) * r32(1.0e-01))))

        self.immobil = False
        self.akill = False
        self.algfix = 0.0
        ox.dailycalc = True  # Daily calculations by default

        # The activity of the algae
        foci = r32(oc1 / 3.0)
        foci = min(foci, 1.0)
        self.algact = min(r32(0.2), foci)
        self.fni = r32(0.1)

        # The flood water (kg/ha)
        tmpfurea = f.dltfurea
        tmpfno3 = f.dltfno3
        tmpfnh4 = f.dltfnh4
        # The top layer (kg/ha)
        tmpurea = r32(soil.urea[1] + soil.dlturea[1])
        tmpno3 = r32(soil.sno3[1] + soil.dltsno3[1])
        tmpnh4 = r32(soil.snh4[1] + soil.dltsnh4[1])
        # The oxidized layer (kg/ha). DSSAT-CSM gives its ammonium the nitrate of the top
        # layer, and its nitrate the ammonium.
        tmpoxu = r32(r32(tmpurea * fac1) / oxfac)
        tmpoxh4 = r32(r32(tmpno3 * fac1) / oxfac)
        tmpoxn3 = r32(r32(tmpnh4 * fac1) / oxfac)

        ihday = 1 if ox.dailycalc else 12
        flood = floodwat.flood
        oxlt = ox.oxlt
        surcec = r32(s.cec[1])
        sw1 = r32(soil.sw[1])
        yrdoy = soil.yrdoy
        yrdry = floodwat.yrdry
        tmpfurea, tmpoxu, tmpurea = equil2(
            bd1, surcec, s.dlayr, flood, ihday, UREA, oxlt, self.oxmin3, self.oxmin4, sw1,
            yrdoy, yrdry, tmpfurea, tmpoxu, tmpurea,
        )  # fmt: skip
        tmpfno3, tmpoxn3, tmpno3 = equil2(
            bd1, surcec, s.dlayr, flood, ihday, NITRATE, oxlt, self.oxmin3, self.oxmin4, sw1,
            yrdoy, yrdry, tmpfno3, tmpoxn3, tmpno3,
        )  # fmt: skip
        tmpfnh4, tmpoxh4, tmpnh4 = equil2(
            bd1, surcec, s.dlayr, flood, ihday, AMMONIUM, oxlt, self.oxmin3, self.oxmin4, sw1,
            yrdoy, yrdry, tmpfnh4, tmpoxh4, tmpnh4,
        )  # fmt: skip

        # Changes of the top layer, the flood water and the oxidized layer
        soil.dlturea[1] = r32(max(0.0, tmpurea) - soil.urea[1])
        soil.dltsno3[1] = r32(max(0.0, tmpno3) - soil.sno3[1])
        soil.dltsnh4[1] = r32(max(0.0, tmpnh4) - soil.snh4[1])

        f.dltfurea = max(0.0, tmpfurea)
        f.dltfno3 = max(0.0, tmpfno3)
        f.dltfnh4 = max(0.0, tmpfnh4)

        ox.dltoxu = max(0.0, tmpoxu)
        ox.dltoxh4 = max(0.0, tmpoxh4)
        ox.dltoxn3 = max(0.0, tmpoxn3)

    @soil_kernel
    def integr(self, floodwat: FloodWat) -> None:
        """Update the flood N (``FLOOD_CHEM``, ``INTEGR``)."""
        f = self.floodn
        flood = floodwat.flood
        if flood > 0.0:
            f.fldu = max(0.0, r32(f.fldu + f.dltfurea))
            f.fldn3 = max(0.0, r32(f.fldn3 + f.dltfno3))
            f.fldh4 = max(0.0, r32(f.fldh4 + f.dltfnh4))
            self.totfloodn = r32(r32(f.fldu + f.fldn3) + f.fldh4)
            # Concentrations of N in the flood water, mg/l
            f.fldh4c = r32(r32(f.fldh4 * 100.0) / flood)
            f.fldn3c = r32(r32(f.fldn3 * 100.0) / flood)
        else:
            f.fldu = 0.0
            f.fldn3 = 0.0
            f.fldh4 = 0.0
            self.totfloodn = 0.0
            f.fldh4c = 0.0
            f.fldn3c = 0.0
        f.dltfurea = 0.0
        f.dltfno3 = 0.0
        f.dltfnh4 = 0.0
        self.cumfnu = r32(r32(self.cumfnu + f.frnh4u) + f.frno3u)

    def daily_output(self, floodwat: FloodWat) -> dict[str, float]:
        """Return today's values of the variables DSSAT writes to ``FloodN.OUT``."""
        return self.fchem.daily_output(self, floodwat)
