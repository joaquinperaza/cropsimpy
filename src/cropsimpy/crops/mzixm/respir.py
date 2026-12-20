"""Maintenance respiration and conversion costs by plant organ.

Fortran source: Plant/CERES-IXIM-Maize/MZ_IX_RESPIR.for.
"""

from cropsimpy.core.fortran import single as f
from cropsimpy.crops.mzcer.state import State


def respir_seasinit(s: State) -> None:
    s.cvf = 0.0
    s.mainr = 0.0
    s.rcea = 0.0
    s.rcgr = 0.0
    s.rclf = 0.0
    s.rcrt = 0.0
    s.rcst = 0.0
    s.ro = 0.0
    s.rp = 0.0
    s.trsfac = 0.0


def respir(s: State) -> None:
    s.trsfac = 0.0
    s.sclts = f(24.0 / 24)
    for h in range(1, 24 + 1):
        s.trsfac = f(
            s.trsfac
            + f(
                f(
                    f(f(0.044) + f(f(0.0019) * s.tairhr[h]))
                    + f(f(0.001) * f(s.tairhr[h] * s.tairhr[h]))
                )
                * s.sclts
            )
        )
    s.trsfac = f(s.trsfac * 1.0)
    s.ro = f(s.res30c * s.trsfac)
    s.rp = f(s.r30c2 * s.trsfac)
    s.mainr = f(f(s.ro * s.wtmain) + f(s.rp * s.pg))
    s.rclf = f(
        f(
            f(
                f(f(f(s.pliplf * f(3.189)) + f(s.pliglf * f(2.231))) + f(s.poalf * f(0.954)))
                + f(s.pminlf * f(0.12))
            )
            + f(s.pcarlf * f(1.275))
        )
        + f(s.pprolf * f(1.887))
    )
    s.rcst = f(
        f(
            f(
                f(f(f(s.plipst * f(3.189)) + f(s.pligst * f(2.231))) + f(s.poast * f(0.954)))
                + f(s.pminst * f(0.12))
            )
            + f(s.pcarst * f(1.275))
        )
        + f(s.pprost * f(1.887))
    )
    s.rcrt = f(
        f(
            f(
                f(f(f(s.pliprt * f(3.189)) + f(s.pligrt * f(2.231))) + f(s.poart * f(0.954)))
                + f(s.pminrt * f(0.12))
            )
            + f(s.pcarrt * f(1.275))
        )
        + f(s.pprort * f(1.887))
    )
    s.rcea = f(
        f(
            f(
                f(f(f(s.plipea * f(3.189)) + f(s.pligea * f(2.231))) + f(s.poaea * f(0.954)))
                + f(s.pminea * f(0.12))
            )
            + f(s.pcarea * f(1.275))
        )
        + f(s.pproea * f(1.887))
    )
    s.rcgr = f(
        f(
            f(
                f(f(f(s.plipsd * f(3.189)) + f(s.pligsd * f(2.231))) + f(s.poasd * f(0.954)))
                + f(s.pminsd * f(0.12))
            )
            + f(s.pcarsd * f(1.275))
        )
        + f(s.pprosd * f(1.887))
    )
    if f(f(f(f(s.grlf + s.grstm) + s.grrt) + s.grear) + s.grgrn) == 0.0:
        s.cvf = 0.0
    else:
        s.cvf = f(
            f(
                f(
                    f(f(f(s.grlf * s.rclf) + f(s.grstm * s.rcst)) + f(s.grrt * s.rcrt))
                    + f(s.grear * s.rcea)
                )
                + f(s.grgrn * s.rcgr)
            )
            / f(f(f(f(s.grlf + s.grstm) + s.grrt) + s.grear) + s.grgrn)
        )
