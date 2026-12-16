"""Pre-DEMAND carbon from unformatted CROPGRO traces, DSSAT-CSM 4.8.6.4."""

from cropsimpy.core.fortran import single
from cropsimpy.crops.crgro.balance import _carbon_supply
from cropsimpy.crops.crgro.state import State


def test_carbon_supply_ufga7902():
    """UFGA7902 treatment 3, DAS 62. Inputs sampled before DEMAND."""
    s = State(
        pg=14.3661633,
        r30c2=0.00400000019,
        res30c=0.000349999988,
        wtmain=329.79895,
        cmobmx=0.0240000002,
        dtx=0.766296744,
        dxr57=0.152285114,
        wcrst=21.3880615,
        wcrrt=1.63553846,
        wcrsh=2.51733351,
        wcrlf=11.0393677,
    )
    s.tgro[1:25] = [
        19.258316,
        18.6935959,
        18.2270699,
        17.8416653,
        17.5232735,
        17.2602444,
        18.8204365,
        20.9555511,
        22.9697227,
        24.7980824,
        26.381752,
        27.6697273,
        28.6205349,
        29.2035503,
        29.3999996,
        29.2035561,
        28.6205444,
        27.6697426,
        26.2276287,
        24.4510765,
        22.9834347,
        21.7709866,
        20.7693615,
        19.9418983,
    ]

    _carbon_supply(s, single)

    assert s.cminep == single(0.806447983)
    assert s.ro == single(0.00545401964)
    assert s.rp == single(0.0623316616)
    assert s.mainr == single(2.6941967)
    assert s.pgavl == single(12.4784145)


def test_carbon_supply_lqbr1905():
    """LQBR1905 treatment 1, DAS 125. Inputs sampled before DEMAND."""
    s = State(
        pg=29.6182652,
        r30c2=0.00400000019,
        res30c=0.000349999988,
        wtmain=787.57489,
        cmobmx=0.0240000002,
        dtx=0.842490315,
        dxr57=0.843056738,
        wcrst=30.5619049,
        wcrrt=0,
        wcrsh=4.17151022,
        wcrlf=9.14140415,
    )
    s.tgro[1:25] = [
        22.0979176,
        21.5923176,
        21.1644764,
        20.802433,
        20.4960709,
        20.236824,
        20.0174484,
        22.0544548,
        24.2255096,
        26.2305946,
        27.9909534,
        29.4374428,
        30.5132484,
        31.1761112,
        31.3999996,
        31.1761169,
        30.513258,
        29.3915367,
        27.7642326,
        26.3871956,
        25.2219372,
        24.2358875,
        23.4014835,
        22.695406,
    ]

    _carbon_supply(s, single)

    assert s.cminep == single(1.77487373)
    assert s.ro == single(0.00633554254)
    assert s.rp == single(0.07240621)
    assert s.mainr == single(7.13426018)
    assert s.pgavl == single(24.2588787)
