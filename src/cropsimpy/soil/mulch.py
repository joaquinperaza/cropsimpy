"""The mulch: the layer of residues that lies on the soil surface.

The mulch intercepts part of the rain, holds water that evaporates before the water of the
soil does, shades the soil and increases what the surface can absorb before it runs off.

Fortran source: ``Soil/Mulch/MULCHLAYER.for`` (``MULCHLAYER``), ``Soil/Mulch/MULCHWAT.for``
(``MULCHWATER``) and ``Soil/Mulch/MULCHEVAP.for`` (``MULCH_EVAP``).
"""

from dataclasses import dataclass

from cropsimpy.core import precision
from cropsimpy.core.precision import rounded as r32
from cropsimpy.core.precision import soil_kernel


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


@soil_kernel
def mulchlayer(mulch: Mulch) -> None:
    """Work out the cover and the thickness of the mulch from its mass."""
    mulchmass = mulch.mulchmass
    am = mulch.mulch_am

    # Fraction of the surface covered by the mulch.
    mulchcover = r32(1.0 - precision.exp(r32(r32(r32(-am) * r32(1e-05)) * r32(mulchmass))))

    # Thickness: the residue is stacked in layers, each as thick as a single residue piece.
    mulchthick = 0.0
    athick = 1.5
    xmass = mulchmass
    surf = mulchcover
    while r32(surf) > r32(0.01):
        xmass = r32(r32(xmass) - r32(r32(surf) / r32(r32(am) * r32(1e-05))))
        surf = r32(
            r32(surf)
            * r32(
                1.0 - precision.exp(r32(r32(r32(r32(-am) * r32(1e-05)) * r32(xmass)) / r32(surf)))
            )
        )
        mulchthick = r32(r32(mulchthick) + r32(r32(surf) * r32(athick)))

    mulch.mulchalb = r32(0.45)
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
        elif r32(mulch.mulchmass) > 0.0:
            # The initial mulch is half saturated.
            mulchsat = r32(r32(r32(mulch.mul_watfac) * r32(0.0001)) * r32(mulch.mulchmass))
            self.mulchwat = r32(r32(mulchsat) / 2.0)
        else:
            self.mulchwat = 0.0
            mulchsat = 0.0
        mulch.mulchwat = self.mulchwat
        mulch.mulchsat = mulchsat
        mulch.newmulch = 0.0
        mulch.newmulchwat = 0.0

    @soil_kernel
    def rate(self, watavl: float, mulch: Mulch) -> float:
        """Return the water that reaches the soil out of ``watavl`` (rain and snow melt), mm."""
        if self.meinf not in ("R", "S", "M"):
            return watavl
        mulchmass = mulch.mulchmass
        mulchcover = mulch.mulchcover
        mulchevap = mulch.mulchevap
        watfac = mulch.mul_watfac

        mulchsat = r32(r32(r32(watfac) * r32(0.0001)) * r32(mulchmass))  # mm H2O

        # New residues are assumed to come half saturated.
        if r32(mulch.newmulch) > r32(1e-06):
            self.reswatadd = r32(r32(r32(0.5 * r32(watfac)) * r32(0.0001)) * r32(mulch.newmulch))
            mulch.newmulch = 0.0
            mulch.newmulchwat = self.reswatadd
        else:
            self.reswatadd = 0.0
            mulch.newmulch = 0.0
            mulch.newmulchwat = 0.0

        if r32(mulchmass) > r32(0.01) and r32(watavl) > 0.0:
            # What the mulch can still take, allowing for yesterday's evaporation.
            deficit = r32(
                r32(r32(mulchsat) - r32(r32(self.mulchwat) + r32(self.reswatadd)))
                + r32(min(r32(r32(self.mulchwat) * r32(0.85)), r32(mulchevap)))
            )
            # Only the rain that falls on the covered part of the surface can be intercepted.
            mulwatavl = r32(r32(watavl) * r32(mulchcover))
            self.mulwatadd = r32(max(r32(min(r32(deficit), r32(mulwatavl))), 0.0))
            self.nrain = r32(max(r32(r32(watavl) - r32(self.mulwatadd)), 0.0))
            watavl = self.nrain
        else:
            self.mulwatadd = 0.0
            self.nrain = watavl

        mulch.mulchsat = mulchsat
        return watavl

    @soil_kernel
    def integr(self, mulch: Mulch) -> None:
        if self.meinf not in ("R", "S", "M"):
            return
        self.mulchwat = r32(
            r32(r32(r32(self.mulchwat) + r32(self.mulwatadd)) + r32(self.reswatadd))
            - r32(mulch.mulchevap)
        )
        if r32(self.mulchwat) < r32(0.0001):
            self.mulchwat = 0.0
        self.cnrain = r32(r32(self.cnrain) + r32(self.nrain))
        mulch.mulchwat = self.mulchwat


@soil_kernel
def mulch_evap(mulch: Mulch, eos: float) -> tuple[float, float]:
    """Evaporation from the mulch (the ``RATE`` phase of ``MULCH_EVAP``).

    ``eos`` is the potential soil evaporation, mm/d. Returns the evaporation from the mulch and
    the potential evaporation that is left for the soil under it, both in mm/d.
    """
    mulchmass = mulch.mulchmass
    if r32(mulchmass) > r32(0.1):
        mulchcover = mulch.mulchcover
        mulchwat = mulch.mulchwat
        am = mulch.mulch_am
        extfac = mulch.mul_extfac

        # Mulch area index: area of residue per unit of covered ground.
        mai = (
            r32(r32(r32(r32(am) * r32(1e-05)) * r32(mulchmass)) / r32(mulchcover))
            if r32(mulchcover) > r32(1e-06)
            else 0.0
        )

        # Potential evaporation from the mulch, limited by the water it holds.
        eom = r32(r32(eos) * r32(1.0 - precision.exp(r32(r32(-extfac) * r32(mai)))))
        em2 = r32(min(r32(eom), r32(r32(mulchwat) * r32(0.85))))
        em2 = r32(r32(max(r32(em2), 0.0)) * r32(mulchcover))

        # Potential soil evaporation: what the mulch did not use, but not more than what
        # reaches the soil through the mulch and beside it.
        eos2 = r32(r32(eos) - r32(em2))
        eos3 = r32(
            r32(r32(r32(eos) * precision.exp(r32(r32(-extfac) * r32(mai)))) * r32(mulchcover))
            + r32(r32(eos) * r32(1.0 - r32(mulchcover)))
        )
        eos3 = r32(min(r32(eos2), r32(eos3)))

        em = em2
        eos = eos3
    else:
        em = 0.0

    mulch.mulchevap = em
    return em, eos
