from pathlib import Path

import netCDF4
import numpy as np
import pytest

from data_pipeline.argo_reader import is_core_profile_file, read_profile

DATA = Path(__file__).resolve().parents[1] / "nc files"
D_FILE = DATA / "2902272" / "profiles" / "D2902272_001.nc"

needs_data = pytest.mark.skipif(not D_FILE.exists(), reason="ARGO NetCDF files not present")


def test_core_profile_file_names():
    assert is_core_profile_file(Path("D2902272_001.nc"))
    assert is_core_profile_file(Path("R2902201_156.nc"))
    assert is_core_profile_file(Path("D2902272_001D.nc"))
    assert not is_core_profile_file(Path("BD2902272_001.nc"))
    assert not is_core_profile_file(Path("SD2902272_001.nc"))
    assert not is_core_profile_file(Path("2902272_prof.nc"))


@needs_data
def test_one_row_per_level_of_primary_profile():
    profile = read_profile(D_FILE)
    with netCDF4.Dataset(D_FILE) as ds:
        pres = ds.variables["PRES_ADJUSTED"][0]
        qc = [q.decode() for q in np.ma.getdata(ds.variables["PRES_ADJUSTED_QC"][0])]
    good = sum(1 for p, q in zip(pres, qc) if not np.ma.is_masked(p) and q in ("1", "2"))
    rows = list(profile.rows())
    # never more rows than good pressure levels (the old ETL produced 27x more)
    assert 0 < len(rows) <= good
    assert profile.float_id == 2902272 and profile.data_mode == "D"
    assert len({r[6] for r in rows}) == len(rows)  # pressures are unique: no duplicated levels


@needs_data
def test_real_time_file_uses_raw_values():
    r_files = sorted((DATA / "2902201" / "profiles").glob("R*.nc"))
    profile = read_profile(r_files[0])
    assert profile is not None and profile.data_mode == "R"
    assert any(t is not None for t in profile.temperature)
