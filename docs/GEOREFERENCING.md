# Photogrammetric Georeferencing Specification

Implemented in `backend/app/geo/georef.py`, `backend/app/geo/camera.py`, `backend/app/geo/crs.py`, and `backend/app/geo/dem.py`.

## 1. Datum & Coordinate Frame Definitions

- **Geodetic Datum:** WGS84 (`EPSG:4326`). All metric offsets and positional errors are computed in a centred Azimuthal Equidistant local tangent plane (`LocalTangentPlane` in `backend/app/geo/crs.py`) via `pyproj`, never in degrees.
- **Camera Frame ($c$):** $+x$ right (increasing column $u_\text{px}$), $+y$ down (increasing row $v_\text{px}$), $+z$ forward along the optical axis.
- **Airframe Body Frame ($b$):** $+x$ forward (nose), $+y$ right (starboard), $+z$ down.
- **Local Navigation Frame (NED, $n$):** $+x$ North, $+y$ East, $+z$ Down.

## 2. Rotation Order & Sign Conventions

All Euler angles are intrinsic $Z$-$Y$-$X$ (yaw $\psi \to$ pitch $\theta \to$ roll $\phi$) in degrees:

| Angle | Axis | Positive Sign Convention |
|-------|------|--------------------------|
| `yaw_deg` ($\psi$) | $+Z$ (down) | Clockwise from North ($+90^\circ$ points East) |
| `pitch_deg` ($\theta$) | $+Y$ (right) | Nose UP ($+45^\circ$ pitches $+X$ toward $-Z$) |
| `roll_deg` ($\phi$) | $+X$ (forward) | Right wing DOWN ($+90^\circ$ rolls $+Y$ toward $+Z$) |

### Camera-to-Body Mounting & Gimbal Rotation

At zero gimbal angles (`gimbal_yaw = gimbal_pitch = gimbal_roll = 0°`, level forward):

$$
R_{bc,0} = \begin{bmatrix} 0 & 0 & 1 \\ 1 & 0 & 0 \\ 0 & 1 & 0 \end{bmatrix}
$$

Applying gimbal rotations gives:

$$
R_{bc} = R_z(\psi_g)\, R_y(\theta_g)\, R_x(\phi_g)\, R_{bc,0}
$$

At nadir (`gimbal_pitch_deg = -90°`, zero yaw/roll): camera $+z$ aligns with body $+Z$ (down), camera $+y$ aligns with body $-X$ (aft), and camera $+x$ aligns with body $+Y$ (right).

### Body-to-NED Rotation

$$
R_{nb} = R_z(\psi)\, R_y(\theta)\, R_x(\phi)
$$

## 3. Back-Projection Equations

Given image pixel $(u_\text{px}, v_\text{px})$, intrinsics $(f_x, f_y, c_x, c_y)$, and distortion coefficients $[k_1, k_2, p_1, p_2, k_3]$:

1. **Undistort & normalize** via `cv2.undistortPoints`:
   $$\mathbf{r}_c = \begin{bmatrix} x_\text{norm} \\ y_\text{norm} \\ 1 \end{bmatrix}$$
2. **Rotate ray into NED:**
   $$\mathbf{d}_n = \begin{bmatrix} d_N \\ d_E \\ d_D \end{bmatrix} = R_{nb}\, R_{bc}\, \mathbf{r}_c$$
3. **Validate downward intersection:** Reject sky/horizon rays where $d_D \le \varepsilon$ (`MIN_DOWN_RAY_COMPONENT`) or where slant/ground range exceeds `GEOREF_MAX_RANGE_M`.
4. **Intersect ground plane** at height above ground level $h_\text{agl}$ (`pose.rel_alt_m`, with optional `ElevationModel` terrain hook in `dem.py`, defaulting to flat ground):
   $$t = \frac{h_\text{agl}}{d_D}, \qquad \Delta N = t\, d_N, \qquad \Delta E = t\, d_E$$
5. **Convert local tangent offsets $(\Delta E, \Delta N)$ to WGS84** $(\text{lat}, \text{lon})$ via `LocalTangentPlane.enu_to_wgs84`.

`pixels_to_ground_batch` vectorizes steps 1–5 over NumPy arrays for efficient batch frame processing.

## 4. First-Order Error Budget

For off-nadir angle $\alpha$ and altitude $h_\text{agl}$, ground positional error scales approximately as:

$$
\sigma_\text{pos}^2 \approx \sigma_\text{GNSS,h}^2 + \left(\tan\alpha\,\sigma_h\right)^2 + \left(\frac{h_\text{agl}}{\cos^2\alpha}\,\sigma_\text{att}\right)^2 + \left(\frac{h_\text{agl}}{f\,\cos^2\alpha}\,\sigma_\text{px}\right)^2
$$

where $\sigma_\text{GNSS,h}$ is horizontal GNSS error, $\sigma_h$ is AGL altitude uncertainty, $\sigma_\text{att}$ is attitude/gimbal angle error (radians), and $\sigma_\text{px}$ is pixel localization error. Because attitude and pixel errors grow as $\sec^2\alpha$, high-altitude oblique views ($h = 120\,\text{m}, \alpha = 40^\circ$) are the hardest conditions to keep under the **10 m mean positional error target**.

## 5. Verification

- Unit tests, Hypothesis round-trip property tests (`ground_to_pixel(pixel_to_ground(u, v))` < $10^{-6}$ m), and a **sign-convention canary test** live in `backend/tests/unit/geo/`.
- Monte Carlo accuracy evaluation across $\{60, 100, 120\}\,\text{m} \times \{0, 20, 40\}^\circ$ (1,000 trials per condition, fixed seed) is run via `make eval` and recorded in `docs/EVALUATION_REPORT.md`.
- Real-world ground-control-point (GCP) evaluation is supported by `backend/app/eval/georef_gcp.py`.
