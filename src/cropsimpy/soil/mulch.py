"""The mulch: the layer of residues that lies on the soil surface.

The mulch intercepts part of the rain, holds water that evaporates before the water of the
soil does, shades the soil and increases what the surface can absorb before it runs off.

Fortran source: ``Soil/Mulch/MULCHLAYER.for`` (``MULCHLAYER``), ``Soil/Mulch/MULCHWAT.for``
(``MULCHWATER``) and ``Soil/Mulch/MULCHEVAP.for`` (``MULCH_EVAP``).
"""

from dataclasses import dataclass
from math import exp


@dataclass
class Mulch:
    """The state of the mulch (DSSAT-CSM's ``MulchType``)."""

    mulchmass: float = 0.0  # Dry matter, kg/ha
    mulchn: float = 0.0  # Nitrogen in it, kg/ha
    mulchp: float = 0.0  # Phosphorus in it, kg/ha
    mulchalb: float = 0.0  # Albedo
    mulchcover: float = 0.0  # Fraction of the surface that is covered
    mulchthick: float = 0.0  # Thickness, mm
    mulchwat: float = 0.0  # Water held, mm
    mulchevap: float = 0.0  # Evaporation from the mulch, mm/d
    mulchsat: float = 0.0  # Water held at saturation, mm
    newmulch: float = 0.0  # Mass added today, kg/ha
    newmulchwat: float = 0.0  # Water that came with the mass added today, mm
    mulch_am: float = 0.0  # Area covered per unit dry weight, cm2/g
    mul_extfac: float = 0.0  # Light extinction coefficient
    mul_watfac: float = 0.0  # Water held at saturation per unit dry weight, kg/kg


def mulchlayer(mulch: Mulch) -> None:
    """Work out the cover and the thickness of the mulch from its mass."""
    mulchmass = mulch.mulchmass
    am = mulch.mulch_am

    # Fraction of the surface covered by the mulch.
    mulchcover = 1.0 - exp(-am * 1.0e-5 * mulchmass)

    # Thickness: the residue is stacked in layers, each as thick as a single residue piece.
    mulchthick = 0.0
    athick = 1.5
    xmass = mulchmass
    surf = mulchcover
    while surf > 0.01:
        xmass = xmass - surf / (am * 1.0e-5)
        surf = surf * (1.0 - exp(-am * 1.0e-5 * xmass / surf))
        mulchthick = mulchthick + surf * athick

    mulch.mulchalb = 0.45
    mulch.mulchcover = mulchcover
    mulch.mulchthick = mulchthick


class MulchWater:
    """The water held by the mulch: one method per phase."""

    def __init__(self, meinf: str) -> None:
        self.meinf = meinf
        self.cnrain = 0.0  # Rain that reached the soil since the start of the season, mm
        self.nrain = 0.0  # Rain that reaches the soil today, mm
        self.mulchwat = 0.0
        self.mulwatadd = 0.0  # Rain taken up by the mulch today, mm
        self.reswatadd = 0.0  # Water that comes with the residues added today, mm

    def seasinit(self, mulch: Mulch, carry: bool = False) -> None:
        """Start a season.

        ``carry`` is a run of a sequence after the first: ``MULCHWATER`` initializes the water
        of the mulch only in the first run of a sequence, after setting it to zero. The mulch
        of a later run starts dry, with the saturation that the run before left.
        """
        self.cnrain = 0.0
        self.nrain = 0.0
        self.mulchwat = 0.0
        self.mulwatadd = 0.0
        self.reswatadd = 0.0
        if self.meinf not in ("R", "S", "M"):
            mulch.mulchwat = 0.0
            mulch.mulchsat = 0.0
            return
        if carry:
            mulchsat = mulch.mulchsat
        elif mulch.mulchmass > 0.0:
            # The initial mulch is half saturated.
            mulchsat = mulch.mul_watfac * 1.0e-4 * mulch.mulchmass
            self.mulchwat = mulchsat / 2.0
        else:
            self.mulchwat = 0.0
            mulchsat = 0.0
        mulch.mulchwat = self.mulchwat
        mulch.mulchsat = mulchsat
        mulch.newmulch = 0.0
        mulch.newmulchwat = 0.0

    def rate(self, watavl: float, mulch: Mulch) -> float:
        """Return the water that reaches the soil out of ``watavl`` (rain and snow melt), mm."""
        if self.meinf not in ("R", "S", "M"):
            return watavl
        mulchmass = mulch.mulchmass
        mulchcover = mulch.mulchcover
        mulchevap = mulch.mulchevap
        watfac = mulch.mul_watfac

        mulchsat = watfac * 1.0e-4 * mulchmass  # mm H2O

        # New residues are assumed to come half saturated.
        if mulch.newmulch > 1.0e-6:
            self.reswatadd = 0.5 * watfac * 1.0e-4 * mulch.newmulch
            mulch.newmulch = 0.0
            mulch.newmulchwat = self.reswatadd
        else:
            self.reswatadd = 0.0
            mulch.newmulch = 0.0
            mulch.newmulchwat = 0.0

        if mulchmass > 0.01 and watavl > 0.0:
            # What the mulch can still take, allowing for yesterday's evaporation.
            deficit = (
                mulchsat - (self.mulchwat + self.reswatadd) + min(self.mulchwat * 0.85, mulchevap)
            )
            # Only the rain that falls on the covered part of the surface can be intercepted.
            mulwatavl = watavl * mulchcover
            self.mulwatadd = max(min(deficit, mulwatavl), 0.0)
            self.nrain = max(watavl - self.mulwatadd, 0.0)
            watavl = self.nrain
        else:
            self.mulwatadd = 0.0
            self.nrain = watavl

        mulch.mulchsat = mulchsat
        return watavl

    def integr(self, mulch: Mulch) -> None:
        if self.meinf not in ("R", "S", "M"):
            return
        self.mulchwat = self.mulchwat + self.mulwatadd + self.reswatadd - mulch.mulchevap
        if self.mulchwat < 1.0e-4:
            self.mulchwat = 0.0
        self.cnrain = self.cnrain + self.nrain
        mulch.mulchwat = self.mulchwat


def mulch_evap(mulch: Mulch, eos: float) -> tuple[float, float]:
    """Evaporation from the mulch (the ``RATE`` phase of ``MULCH_EVAP``).

    ``eos`` is the potential soil evaporation, mm/d. Returns the evaporation from the mulch and
    the potential evaporation that is left for the soil under it, both in mm/d.
    """
    mulchmass = mulch.mulchmass
    if mulchmass > 0.1:
        mulchcover = mulch.mulchcover
        mulchwat = mulch.mulchwat
        am = mulch.mulch_am
        extfac = mulch.mul_extfac

        # Mulch area index: area of residue per unit of covered ground.
        mai = am * 1.0e-5 * mulchmass / mulchcover if mulchcover > 1.0e-6 else 0.0

        # Potential evaporation from the mulch, limited by the water it holds.
        eom = eos * (1.0 - exp(-extfac * mai))
        em2 = min(eom, mulchwat * 0.85)
        em2 = max(em2, 0.0) * mulchcover

        # Potential soil evaporation: what the mulch did not use, but not more than what
        # reaches the soil through the mulch and beside it.
        eos2 = eos - em2
        eos3 = eos * exp(-extfac * mai) * mulchcover + eos * (1.0 - mulchcover)
        eos3 = min(eos2, eos3)

        em = em2
        eos = eos3
    else:
        em = 0.0

    mulch.mulchevap = em
    return em, eos
