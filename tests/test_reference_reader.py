"""The reader of the references: lines of DSSAT-CSM whose columns touch.

The reports are read as words, and by the positions of the headings when a line has fewer words than
headings, because a number as wide as its column touches the one before it.
"""

from reference.validate_soybean import read_reference

ENVIRONMENT = """*DSSAT Cropping System Model Ver. 4.8.6.004
@   RUNNO   TRNO CR EXNAME..    HDAT  CH4EM  TCEQM   NDCH
        9      1 RI UYFL6605 1971204  3237.105074.    220
"""
CARBON = """*RUN   1        : MZ                        MZIXM048 UYAB6638    1
@Run FILEX               TN CR       SC0Di      SOMCTi    CH4COC      CUMBAL
   1 UYAB6638.SQX         1 MZ        0.00  2367323.25      0.00-210647.0000
   2 UYAB6638.SQX         2 CN        3.16  2159843.25      0.00 -70539.9766
"""


def test_the_at_sign_of_the_environment_is_not_a_column(tmp_path):
    (tmp_path / "EnvSum.OUT").write_text(ENVIRONMENT, encoding="latin-1")
    row = read_reference(tmp_path)[9]["EnvSum"]
    assert (row["EXNAME"], row["CH4EM"], row["TCEQM"], row["NDCH"]) == (
        "UYFL6605",
        "3237.",
        "105074.",
        "220",
    )


def test_the_name_of_the_file_is_longer_than_its_heading(tmp_path):
    (tmp_path / "SoilCBalSum.OUT").write_text(CARBON, encoding="latin-1")
    tables = read_reference(tmp_path)
    first, second = tables[1]["SoilCBalSum"], tables[2]["SoilCBalSum"]
    assert (first["FILEX"], first["TN"], first["CR"]) == ("UYAB6638.SQX", "1", "MZ")
    assert (first["CH4COC"], first["CUMBAL"]) == ("0.00", "-210647.0000")
    assert (second["FILEX"], second["TN"], second["CUMBAL"]) == ("UYAB6638.SQX", "2", "-70539.9766")
