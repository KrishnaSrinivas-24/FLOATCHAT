"""Read ARGO single-profile NetCDF files into clean depth-level rows.

One output row is one depth reading of the primary profile (N_PROF index 0) of one file.
Rules (from the ARGO user manual):
- DATA_MODE 'D' or 'A': use the *_ADJUSTED variables and their *_ADJUSTED_QC flags.
- DATA_MODE 'R': use the raw PRES/TEMP/PSAL variables and their *_QC flags.
- Keep a value only if its QC flag is '1' (good) or '2' (probably good); otherwise it becomes NULL.
- Drop a level when pressure is missing or bad. Drop the profile when the date QC is bad or the
  position QC is not 1, 2, 5 (changed) or 8 (interpolated).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator, List, Optional

import numpy as np
import netCDF4

GOOD_QC = {"1", "2"}
GOOD_POSITION_QC = {"1", "2", "5", "8"}  # 5 changed, 8 interpolated (e.g. under ice)
ARGO_EPOCH = datetime(1950, 1, 1, tzinfo=timezone.utc)
PROFILE_FILE = re.compile(r"^([DR])(\d+)_(\d+)(D?)\.nc$")

COLUMNS = (
    "float_id",
    "cycle_number",
    "data_mode",
    "profile_date",
    "latitude",
    "longitude",
    "pressure",
    "temperature",
    "salinity",
)


@dataclass
class Profile:
    float_id: int
    cycle_number: int
    data_mode: str
    profile_date: datetime
    latitude: float
    longitude: float
    pressure: List[float]
    temperature: List[Optional[float]]
    salinity: List[Optional[float]]

    def rows(self) -> Iterator[tuple]:
        for p, t, s in zip(self.pressure, self.temperature, self.salinity):
            yield (
                self.float_id,
                self.cycle_number,
                self.data_mode,
                self.profile_date,
                self.latitude,
                self.longitude,
                p,
                t,
                s,
            )


def is_core_profile_file(path: Path) -> bool:
    """True for core single-profile files (D/R prefix). BGC files start with B or S."""
    return PROFILE_FILE.match(path.name) is not None


def _char(value) -> str:
    if np.ma.is_masked(value):
        return ""
    if isinstance(value, np.ndarray):
        value = np.ma.getdata(value).item() if value.size == 1 else b""
    if isinstance(value, (bytes, np.bytes_)):
        return value.decode("ascii", "ignore").strip()
    if np.ma.is_masked(value):
        return ""
    return str(value).strip()


def _qc_row(ds: netCDF4.Dataset, name: str, n_levels: int) -> List[str]:
    if name not in ds.variables:
        return [""] * n_levels
    raw = ds.variables[name][0]
    return [_char(v) for v in np.ma.getdata(raw)][:n_levels]


def _values(ds: netCDF4.Dataset, var: str, qc_var: str, n_levels: int) -> List[Optional[float]]:
    if var not in ds.variables:
        return [None] * n_levels
    data = ds.variables[var][0]
    flags = _qc_row(ds, qc_var, n_levels)
    out: List[Optional[float]] = []
    for value, flag in zip(data, flags):
        if np.ma.is_masked(value) or flag not in GOOD_QC or not np.isfinite(value):
            out.append(None)
        else:
            out.append(float(value))
    return out


def read_profile(path: Path) -> Optional[Profile]:
    """Return the primary profile of one file, or None if it has no usable data."""
    with netCDF4.Dataset(path) as ds:
        ds.set_auto_mask(True)
        mode = _char(ds.variables["DATA_MODE"][0]) or path.name[0]
        juld = ds.variables["JULD"][0]
        lat = ds.variables["LATITUDE"][0]
        lon = ds.variables["LONGITUDE"][0]
        if np.ma.is_masked(juld) or np.ma.is_masked(lat) or np.ma.is_masked(lon):
            return None
        if _char(ds.variables["JULD_QC"][0]) not in GOOD_QC:
            return None
        if _char(ds.variables["POSITION_QC"][0]) not in GOOD_POSITION_QC:
            return None

        n_levels = ds.dimensions["N_LEVELS"].size
        suffix = "_ADJUSTED" if mode in ("A", "D") else ""
        pres = _values(ds, f"PRES{suffix}", f"PRES{suffix}_QC", n_levels)
        temp = _values(ds, f"TEMP{suffix}", f"TEMP{suffix}_QC", n_levels)
        psal = _values(ds, f"PSAL{suffix}", f"PSAL{suffix}_QC", n_levels)

        keep = [i for i, p in enumerate(pres) if p is not None and (temp[i] is not None or psal[i] is not None)]
        if not keep:
            return None

        return Profile(
            float_id=int(PROFILE_FILE.match(path.name).group(2)),
            cycle_number=int(ds.variables["CYCLE_NUMBER"][0]),
            data_mode=mode,
            profile_date=(ARGO_EPOCH + timedelta(days=float(juld))).replace(tzinfo=None, microsecond=0),
            latitude=float(lat),
            longitude=float(lon),
            pressure=[pres[i] for i in keep],
            temperature=[temp[i] for i in keep],
            salinity=[psal[i] for i in keep],
        )


def iter_profile_files(root: Path) -> Iterator[Path]:
    for path in sorted(root.rglob("*.nc")):
        if is_core_profile_file(path):
            yield path
