# Georeferencing Accuracy Evaluation Report (D8)

**Provenance:** `SIMULATED` (Monte Carlo sensor-noise simulation; NOT field measurements)
**Verdict:** Target <= 10.0 m mean error met in 9 of 9 simulated conditions
**Seed:** `20251201` · **Trials per condition:** `1000` · **Total trials:** `9000`
**Target:** Mean horizontal positional error `<= 10.0 m`

## Sensor Noise Model (1-sigma Gaussian)

| Parameter | 1-sigma Value | Unit |
|---|---:|---|
| GNSS horizontal (radial RMS) | 1.50 | m |
| GNSS vertical | 2.00 | m |
| AGL altitude sensor | 1.20 | m |
| Airframe yaw | 2.00 | deg |
| Airframe pitch | 1.00 | deg |
| Airframe roll | 1.00 | deg |
| Pixel detection centre | 2.00 | px |

## Results by Flight Condition

| Altitude AGL (m) | Off-nadir (deg) | Valid Trials | Mean Error (m) | Median (m) | P95 (m) | RMSE (m) | Max (m) | Target <= 10.0 m |
|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 60.0 | 0.0 | 1000/1000 | 1.884 | 1.770 | 3.782 | 2.139 | 5.349 | PASS |
| 60.0 | 20.0 | 1000/1000 | 2.217 | 2.054 | 4.498 | 2.518 | 6.753 | PASS |
| 60.0 | 40.0 | 1000/1000 | 3.215 | 3.007 | 6.244 | 3.619 | 9.201 | PASS |
| 100.0 | 0.0 | 1000/1000 | 2.558 | 2.404 | 4.988 | 2.887 | 7.599 | PASS |
| 100.0 | 20.0 | 1000/1000 | 3.052 | 2.862 | 5.986 | 3.459 | 9.393 | PASS |
| 100.0 | 40.0 | 1000/1000 | 4.714 | 4.462 | 9.067 | 5.303 | 15.535 | PASS |
| 120.0 | 0.0 | 1000/1000 | 2.991 | 2.837 | 5.730 | 3.356 | 10.010 | PASS |
| 120.0 | 20.0 | 1000/1000 | 3.529 | 3.278 | 6.818 | 3.952 | 9.924 | PASS |
| 120.0 | 40.0 | 1000/1000 | 5.379 | 5.077 | 10.332 | 6.048 | 17.327 | PASS |

## Methodology & Honest Notes

- All horizontal errors are measured in metres on a WGS84 Azimuthal Equidistant local tangent plane (`backend/app/geo/crs.py`).
- Flat-ground intersection is assumed; terrain slope, lever-arm offset, and shutter-telemetry latency are excluded from this simulation.
- To evaluate real flight data with surveyed Ground-Control Points, run `backend/app/eval/georef_gcp.py::evaluate_gcp_csv()`.
- Generated reproducibly via `python3 -m backend.app.eval.report`.
