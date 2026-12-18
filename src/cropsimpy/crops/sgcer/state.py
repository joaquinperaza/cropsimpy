"""Inputs and saved variables of CERES-Sorghum.

Fortran sources: Plant/CERES-Sorghum/SG_CERES.for, SG_PHENOL.for,
SG_PHASEI.for, SG_NFACT.for, SG_NUPTAK.for, SG_ROOTGR.for, SG_OPHARV.for and SG_GROSUB.for.
Arrays use the original one-based indices.
"""

from typing import TYPE_CHECKING, Any

from cropsimpy.core.fortran import NL

_REALS = str.split("""
p1 p2 p2o p2r panth p3 p4 p5 phint g1 g2 pbase psat tbase topt ropt gdde rue kcan
stpc rtpc tilfac plam parsr fslfw fslfn fslfp dsgt dget swcg pormin rwumx rlwr rwuep1
sla1 sla2 sla3 pliglf pligst pligrt pligsh pligsd pltpop rowspc sdepth slpf kep
co2 dayl srad tmax tmin twilen snow eop trwup tempcr xanc aptnup totnup
agefac biomas bioms1 bioms2 cannaa canwaa cnsd1 cnsd2 csd1 csd2 cumdep cumdtt cumph
cump2 cump4 dtt emat gnup gpp gpsm grainn grnwt grolf grort grostm lai lfwt lwmin
maxlai mgrolf mgropan mgrostm mlfwt mpanwt mstmwt nstres p9 paf panwt pdtt pflowr
pgc pgrnwt pla plan plao plato play plamx ptf ranc ratein rootn rtdep rtwt seedfrac
seedrv senla sind skerwt slan stmwt stover stovn stovwt sumdtt sumdtt_2 sumdtt_3 sumrtr
swfac swmax swmin swsd tanc tcarbo tcnp tdur tgrolf tgropan tgrostm tiln tlfwt tlno
tmnc tpanwt tpsm tsize tstmwt turfac vanc vegfrac vmnc xgnp xnti xstage yield_ yieldb
depmax rlnew rnfac rnlf swdf trldf nfac ndef3 rcnp
arealf asmdot bwah canht canwh carbo cumsensurf cumsensoil cumsensurfn cumsensoiln dm
ep1 grf gropan hi hip laidot lifac nsink ozon7 par pcarb pcngrn pcnl pcnrt pcnst pcnveg
pco2 pdwi pgrort plag podno podwt ppltd prft rgfill rmnc rtwto sdsize sdwt sdwtah seedno
shelpc sla stmwto sumex sumrl swidot temf tempm topwt trnu vstage wlidot wridot wsidot
wtco wtlf wtlo wtnlf wtnsd wtnst wtnveg wtso xhlai xlai
xn ti slw xtn gcs rtr stem2ear cumleafsenes satfac wtnup wtncan earwt
""")


class State:
    """Values shared by the sorghum routines, including the current day's weather and soil."""

    if TYPE_CHECKING:

        def __getattr__(self, name: str) -> Any: ...

    def __init__(self) -> None:
        for name in _REALS:
            setattr(self, name, 0.0)
        self.crop = "SG"
        self.tiln = self.pstres1 = self.pstres2 = self.kstres = 1.0
        self.iswwat = self.iswnit = self.iswpho = self.iswpot = self.iswdis = "N"
        self.yrsim = self.yrplt = self.yrdoy = 0
        self.istage = self.icsdur = self.idur1 = self.iprint = self.leafno = 0
        self.mdate = self.isdate = self.cropstatus = -99
        self.nlayr = self.l0 = 0
        self.rstage = self.das = self.count_opgrow = 0
        self.yremrg = self.yrend = -99
        self.stgdoy = [-99] * 21
        self.harvfrac = [0.0, 1.0, 0.0]
        self.prftc = [0.0] * 5
        self.rgfil = [0.0] * 5
        self.co2x = [0.0] * 11
        self.co2y = [0.0] * 11
        self.si1 = [0.0] * 7
        self.si2 = [0.0] * 7
        self.si3 = [0.0] * 7
        self.si4 = [0.0] * 7
        for name in (
            "kg2ppm",
            "tss",
            "uno3",
            "unh4",
            "kuptake",
            "puptake",
            "fracrts",
            "ski_avail",
            "spi_avail",
            "senesce_reswt",
            "senesce_reslig",
            "senesce_rese",
            "senesce_resp",
            "harvres_reswt",
            "harvres_reslig",
            "harvres_rese",
            "harvres_resp",
            "dlayr",
            "ds",
            "dul",
            "ll",
            "sat",
            "shf",
            "sw",
            "no3",
            "nh4",
            "rlv",
            "rwu",
            "esw",
            "rldf",
        ):
            setattr(self, name, [0.0] * (NL + 1))
