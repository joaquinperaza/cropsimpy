"""Routines that the CERES models of DSSAT-CSM share.

DSSAT-CSM keeps two routines for every CERES model in ``Plant/CERES-SharedFiles``, and
several models call routines of CERES-Maize as they are:

| Module                              | Fortran routine              | Called by                            |
| ----------------------------------- | ---------------------------- | ------------------------------------ |
| `cropsimpy.crops.ceres.output`      | ``MZ_OPGROW``                | ``MZ_CERES``, ``SG_CERES``           |
| `cropsimpy.crops.ceres.output`      | ``MZ_OPNIT``                 | ``MZ_CERES``, ``SG_CERES``, ``ML_CERES`` |
| `cropsimpy.crops.ceres.residues`    | ``HRes_Ceres``               | maize, sorghum, millet, rice, NWheat and others |
| `cropsimpy.crops.ceres.lignin`      | ``SenLig_Ceres``             | the same models, and ``HRes_Ceres``  |
| `cropsimpy.crops.ceres.nitrogen`    | ``MZ_NUPTAK``, ``SG_NUPTAK`` | ``MZ_GROSUB``, ``SG_GROSUB``         |
| `cropsimpy.crops.ceres.potassium`   | ``MZ_KUPTAK``                | ``MZ_GROSUB``, ``RI_GROSUB``, ``TEFF_GROSUB`` |

They are functions of the state of the crop model: an object whose attributes are the
Fortran variables in lowercase, with arrays that keep their Fortran indices (see
`cropsimpy.crops.mzcer.state.State`). Each function names the attributes it reads and
writes. The arithmetic is that of a Fortran ``REAL``, rounded at each operation, so that
every model that uses a routine gets the digits that DSSAT-CSM gets.

A crop model that exposes ``state``, ``pest``, ``opstress``, ``opview``, ``report``,
``overview_day``, ``output``, ``summary`` and ``evaluation`` as CERES-Maize does
(`cropsimpy.crops.mzcer.model.Mzcer`) is reached by the driver through
`cropsimpy.crops.plant.Plant.ceres`.

Fortran source: ``Plant/CERES-SharedFiles/HResCeres.for`` and ``SLigCeres.for``,
``Plant/CERES-Maize/MZ_OPGROW.for``, ``MZ_OPNIT.for``, ``MZ_NUPTAK.for`` and
``MZ_KUPTAK.for``, and ``Plant/CERES-Sorghum/SG_NUPTAK.for``.
"""

from cropsimpy.crops.ceres.lignin import SenLig, senlig_ceres
from cropsimpy.crops.ceres.nitrogen import nuptak
from cropsimpy.crops.ceres.output import OpGrow, opgrow, opnit
from cropsimpy.crops.ceres.potassium import kuptak
from cropsimpy.crops.ceres.residues import hres_ceres

__all__ = [
    "OpGrow",
    "SenLig",
    "hres_ceres",
    "kuptak",
    "nuptak",
    "opgrow",
    "opnit",
    "senlig_ceres",
]
