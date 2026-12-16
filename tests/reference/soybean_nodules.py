"""Common soybean coefficients for isolated CROPGRO calls."""

from cropsimpy.core.fortran import single
from cropsimpy.crops.crgro.state import State


def soybean_nodules():
    """Shared soybean coefficients and preceding eight days without drought."""
    s = State(nr7=10000, agrnod=single(0.952589989))
    c = s.nfix
    c.sdwnod = 1
    c.swmem[1:9] = [1.0] * 8
    c.cnodcr, c.snactm, c.efnfix = 0.05, 0.045, 1.0
    c.ndthmx, c.rfixn, c.nodrgm, c.efinoc = 0.07, 2.83, 0.17, 1.0
    c.typfxt = c.typngt = c.typfxw = c.typfxd = "LIN"
    c.typfxa = "INL"
    c.fnfxt[1:] = [4.0, 20.0, 35.0, 44.0]
    c.fnngt[1:] = [6.0, 22.0, 35.0, 44.0]
    c.fnfxw[1:] = [-0.02, 0.001, 1.0, 2.0]
    c.fnfxd[1:] = [0.0, 0.85, 1.0, 10.0]
    c.fnfxa[1:] = [0.0, 0.1, 1.0, 0.0]
    return s
