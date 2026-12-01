#!/usr/bin/env python3
"""Generate deterministic demo data for Floodline (clearly labelled SIMULATED).

Creates:
  data/demo/aoi.geojson
  data/demo/roads.geojson
  data/demo/buildings.geojson
  data/demo/facilities.geojson
  data/demo/resources.json
  data/demo/assumptions.json
  data/demo/satellite/before.npz, after.npz, metadata.json
  data/demo/uav/camera.json, telemetry.csv, ground_truth.json, mission_clip.mp4

All coordinates use WGS84 (RFC 7946 [lon, lat] order in GeoJSON).
Scenario: Simulated flood sector around Adyar Basin (13.005N, 80.245E), Chennai.
All data is explicitly tagged provenance="simulated" with known ground truth.
"""

from __future__ import annotations

import csv
import json
import math
import subprocess
from pathlib import Path
from typing import Any

import cv2
import imageio_ffmpeg
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "data" / "demo"

# Reference origin: Adyar Basin sector (simulated scenario)
ORIGIN_LAT = 13.0050
ORIGIN_LON = 80.2450
M_PER_DEG_LAT = 110630.0
M_PER_DEG_LON = 108450.0  # cos(13 deg) * 111320


def en_to_lonlat(east_m: float, north_m: float) -> list[float]:
    """Convert local (east_m, north_m) offset to RFC 7946 [lon, lat]."""
    lat = ORIGIN_LAT + north_m / M_PER_DEG_LAT
    lon = ORIGIN_LON + east_m / M_PER_DEG_LON
    return [round(lon, 7), round(lat, 7)]


def rect_poly(cx: float, cy: float, w: float, h: float) -> list[list[list[float]]]:
    """Axis-aligned rectangle in local metres -> GeoJSON Polygon coordinates."""
    hw, hh = w / 2.0, h / 2.0
    pts = [
        en_to_lonlat(cx - hw, cy - hh),
        en_to_lonlat(cx + hw, cy - hh),
        en_to_lonlat(cx + hw, cy + hh),
        en_to_lonlat(cx - hw, cy + hh),
        en_to_lonlat(cx - hw, cy - hh),
    ]
    return [pts]


def generate_aoi() -> dict[str, Any]:
    return {
        "type": "FeatureCollection",
        "name": "floodline_demo_aoi",
        "properties": {"provenance": "simulated", "scenario": "Adyar Sector Flood (Simulated)"},
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "id": "aoi-01",
                    "name": "Adyar South Survey Sector (Simulated)",
                    "area_km2": 0.64,
                    "provenance": "simulated",
                },
                "geometry": {"type": "Polygon", "coordinates": rect_poly(0.0, 0.0, 800.0, 800.0)},
            }
        ],
    }


def generate_roads() -> dict[str, Any]:
    # Grid road network with river crossing in the central-east flood zone
    nodes: dict[str, tuple[float, float]] = {
        "N0": (-340, 300), "N1": (-120, 300), "N2": (120, 300), "N3": (340, 300),
        "N4": (-340, 100), "N5": (-120, 100), "N6": (120, 100), "N7": (340, 100),
        "N8": (-340, -100), "N9": (-120, -100), "N10": (120, -100), "N11": (340, -100),
        "N12": (-340, -300), "N13": (-120, -300), "N14": (120, -300), "N15": (340, -300),
    }
    edges = [
        ("R01", "N0", "N1", "primary", "Sardar Patel Rd (Sim)", 50.0),
        ("R02", "N1", "N2", "primary", "River North Causeway (Sim)", 40.0),
        ("R03", "N2", "N3", "primary", "Adyar East Arterial (Sim)", 50.0),
        ("R04", "N4", "N5", "secondary", "Kottur Main Rd (Sim)", 35.0),
        ("R05", "N5", "N6", "secondary", "Low-Level Bridge Rd (Sim)", 30.0),
        ("R06", "N6", "N7", "secondary", "Canal Bank Rd (Sim)", 30.0),
        ("R07", "N8", "N9", "secondary", "Gandhi Nagar 1st Ave (Sim)", 35.0),
        ("R08", "N9", "N10", "residential", "Floodplain Cross St (Sim)", 25.0),
        ("R09", "N10", "N11", "residential", "East Basin Lane (Sim)", 25.0),
        ("R10", "N12", "N13", "primary", "South Relief Rd (Sim)", 50.0),
        ("R11", "N13", "N14", "primary", "South Embankment Rd (Sim)", 45.0),
        ("R12", "N14", "N15", "secondary", "Estuary Link Rd (Sim)", 35.0),
        # North-South connectors
        ("R13", "N0", "N4", "primary", "West Bypass North (Sim)", 50.0),
        ("R14", "N4", "N8", "primary", "West Bypass Mid (Sim)", 50.0),
        ("R15", "N8", "N12", "primary", "West Bypass South (Sim)", 50.0),
        ("R16", "N1", "N5", "secondary", "Central West Ave N (Sim)", 35.0),
        ("R17", "N5", "N9", "secondary", "Central West Ave M (Sim)", 35.0),
        ("R18", "N9", "N13", "secondary", "Central West Ave S (Sim)", 35.0),
        ("R19", "N2", "N6", "secondary", "Basin Spine North (Sim)", 30.0),
        ("R20", "N6", "N10", "residential", "Basin Spine Mid (Sim)", 25.0),
        ("R21", "N10", "N14", "secondary", "Basin Spine South (Sim)", 30.0),
        ("R22", "N3", "N7", "secondary", "East Ridge North (Sim)", 35.0),
        ("R23", "N7", "N11", "residential", "East Ridge Mid (Sim)", 25.0),
        ("R24", "N11", "N15", "secondary", "East Ridge South (Sim)", 35.0),
    ]
    features = []
    for rid, u, v, rclass, name, speed_kmh in edges:
        x1, y1 = nodes[u]
        x2, y2 = nodes[v]
        length_m = round(math.hypot(x2 - x1, y2 - y1), 1)
        # Add intermediate vertex for accurate flood intersection sampling
        xm, ym = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        features.append({
            "type": "Feature",
            "properties": {
                "id": rid,
                "u": u,
                "v": v,
                "road_class": rclass,
                "name": name,
                "speed_kmh": speed_kmh,
                "length_m": length_m,
                "provenance": "simulated",
            },
            "geometry": {
                "type": "LineString",
                "coordinates": [en_to_lonlat(x1, y1), en_to_lonlat(xm, ym), en_to_lonlat(x2, y2)],
            },
        })
    return {"type": "FeatureCollection", "features": features}


def generate_buildings() -> dict[str, Any]:
    # 24 buildings across dry west, partially flooded central, and heavily inundated east basin
    specs = [
        # West (mostly dry)
        ("B01", -280, 230, 32, 22, "residential", 3),
        ("B02", -220, 170, 28, 24, "residential", 2),
        ("B03", -290, 40, 36, 26, "commercial", 2),
        ("B04", -210, -40, 30, 22, "residential", 2),
        ("B05", -270, -210, 34, 24, "residential", 3),
        ("B06", -190, -240, 26, 20, "residential", 2),
        # Central-West (minor/major edge of flood)
        ("B07", -70, 220, 30, 22, "residential", 2),
        ("B08", -50, 140, 28, 24, "school", 2),
        ("B09", -60, 40, 32, 26, "residential", 3),
        ("B10", -40, -50, 34, 24, "residential", 2),
        ("B11", -75, -160, 28, 22, "commercial", 1),
        ("B12", -55, -245, 30, 20, "residential", 2),
        # Central-East (heavily inundated basin core)
        ("B13", 55, 165, 30, 24, "residential", 2),
        ("B14", 75, 70, 36, 26, "clinic", 2),
        ("B15", 45, -20, 32, 24, "residential", 3),
        ("B16", 90, -90, 30, 22, "residential", 2),
        ("B17", 155, 145, 34, 24, "residential", 2),
        ("B18", 175, 40, 38, 28, "shelter", 2),
        ("B19", 160, -55, 30, 22, "residential", 2),
        ("B20", 145, -175, 32, 24, "residential", 2),
        # Far East (isolated island pocket)
        ("B21", 265, 180, 30, 22, "residential", 2),
        ("B22", 280, 60, 34, 26, "residential", 3),
        ("B23", 255, -45, 30, 24, "commercial", 2),
        ("B24", 270, -210, 32, 22, "residential", 2),
    ]
    features = []
    for bid, cx, cy, w, h, btype, floors in specs:
        features.append({
            "type": "Feature",
            "properties": {
                "id": bid,
                "building_type": btype,
                "floors": floors,
                "footprint_m2": w * h,
                "provenance": "simulated",
            },
            "geometry": {"type": "Polygon", "coordinates": rect_poly(cx, cy, w, h)},
        })
    return {"type": "FeatureCollection", "features": features}


def generate_facilities() -> dict[str, Any]:
    items = [
        ("F01", "Adyar General Hospital (Sim)", "hospital", -320, 280, "N0"),
        ("F02", "Kottur Relief Shelter (Sim)", "shelter", -310, -280, "N12"),
        ("F03", "West Fire & Rescue Station (Sim)", "fire", -330, 80, "N4"),
        ("F04", "Central Police Outpost (Sim)", "police", -130, 290, "N1"),
        ("F05", "Basin Community Clinic (Sim)", "clinic", 75, 70, "N6"),
        ("F06", "East Basin Primary School Shelter (Sim)", "shelter", 175, 40, "N6"),
        ("F07", "Staging Depot West (Sim)", "depot", -340, -100, "N8"),
        ("F08", "Marine Boat Launch South (Sim)", "depot", -120, -300, "N13"),
    ]
    features = []
    for fid, name, ftype, x, y, node in items:
        features.append({
            "type": "Feature",
            "properties": {
                "id": fid,
                "name": name,
                "facility_type": ftype,
                "nearest_node": node,
                "provenance": "simulated",
            },
            "geometry": {"type": "Point", "coordinates": en_to_lonlat(x, y)},
        })
    return {"type": "FeatureCollection", "features": features}


def generate_resources() -> dict[str, Any]:
    return {
        "provenance": "simulated",
        "note": (
            "Sample response inventory for demonstration; "
            "capacities and speeds are planning assumptions."
        ),
        "units": [
            {
                "id": "UNIT-BOAT-01",
                "name": "Swiftwater Boat Team Alpha",
                "unit_type": "rescue_boat",
                "mobility": "boat",
                "capacity_people": 18,
                "speed_kmh": 18.0,
                "depot_id": "F08",
                "depot_node": "N13",
                "depot_lonlat": en_to_lonlat(-120, -300),
                "equipment": ["inflatable_hull", "life_jackets", "trauma_kit"],
            },
            {
                "id": "UNIT-BOAT-02",
                "name": "Swiftwater Boat Team Bravo",
                "unit_type": "rescue_boat",
                "mobility": "boat",
                "capacity_people": 14,
                "speed_kmh": 16.0,
                "depot_id": "F08",
                "depot_node": "N13",
                "depot_lonlat": en_to_lonlat(-120, -300),
                "equipment": ["inflatable_hull", "water_purifier", "radio_relay"],
            },
            {
                "id": "UNIT-TRUCK-01",
                "name": "High-Clearance Rescue Truck 1",
                "unit_type": "rescue_truck",
                "mobility": "road",
                "capacity_people": 24,
                "speed_kmh": 35.0,
                "depot_id": "F07",
                "depot_node": "N8",
                "depot_lonlat": en_to_lonlat(-340, -100),
                "equipment": ["dewatering_pump", "generator", "food_packs"],
            },
            {
                "id": "UNIT-AMB-01",
                "name": "Field Ambulance Unit 1",
                "unit_type": "ambulance",
                "mobility": "road",
                "capacity_people": 8,
                "speed_kmh": 42.0,
                "depot_id": "F01",
                "depot_node": "N0",
                "depot_lonlat": en_to_lonlat(-320, 280),
                "equipment": ["als_medkit", "stretchers", "oxygen"],
            },
            {
                "id": "UNIT-AIR-01",
                "name": "Utility Helicopter Medevac 1",
                "unit_type": "helicopter",
                "mobility": "air",
                "capacity_people": 10,
                "speed_kmh": 140.0,
                "depot_id": "F07",
                "depot_node": "N8",
                "depot_lonlat": en_to_lonlat(-340, -100),
                "equipment": ["hoist", "medevac_rig", "satcom"],
            },
        ],
    }


def generate_assumptions() -> dict[str, Any]:
    return {
        "provenance": "simulated",
        "editable": True,
        "note": "Explicit planning assumptions for estimated occupancy. Not census facts.",
        "occupancy_per_floor": {
            "residential": 6.0,
            "commercial": 10.0,
            "school": 25.0,
            "clinic": 18.0,
            "shelter": 35.0,
        },
        "exposure_occupancy_multiplier": {
            "none": 0.0,
            "minor": 0.35,
            "major": 0.75,
            "inundated": 1.0,
        },
    }


def generate_satellite_rasters() -> None:
    """Create synthetic Sentinel-1 VV dB before/after rasters (160x160, 5 m/px)."""
    sat_dir = DEMO / "satellite"
    sat_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(42)

    # 160x160 pixels covering [-400, 400] m in East and [-400, 400] m in North (5 m/pixel)
    size = 160
    xs = np.linspace(-397.5, 397.5, size)  # East
    ys = np.linspace(397.5, -397.5, size)  # North (row 0 = north)
    xx, yy = np.meshgrid(xs, ys)

    # Normal dry urban backscatter around -9.5 dB, narrow river channel around -19.0 dB
    before_db = rng.normal(-9.5, 1.2, size=(size, size)).astype(np.float32)
    river_mask = np.abs(xx - 110.0 + 35.0 * np.sin(yy / 180.0)) < 22.0
    before_db[river_mask] = rng.normal(-19.5, 0.9, size=int(river_mask.sum())).astype(np.float32)

    # After flood: wide inundation lobe over central-east basin and across N5-N6, N6-N10, N9-N10
    after_db = rng.normal(-9.6, 1.2, size=(size, size)).astype(np.float32)
    flood_lobe_1 = ((xx - 115.0) / 145.0) ** 2 + ((yy - 15.0) / 195.0) ** 2 <= 1.0
    flood_lobe_2 = ((xx + 25.0) / 85.0) ** 2 + ((yy + 20.0) / 120.0) ** 2 <= 1.0
    flood_mask = river_mask | flood_lobe_1 | flood_lobe_2
    after_db[flood_mask] = rng.normal(-20.2, 1.0, size=int(flood_mask.sum())).astype(np.float32)

    np.savez_compressed(sat_dir / "before.npz", vv_db=before_db)
    np.savez_compressed(sat_dir / "after.npz", vv_db=after_db)

    west, south = en_to_lonlat(-400.0, -400.0)
    east, north = en_to_lonlat(400.0, 400.0)
    meta = {
        "provenance": "simulated",
        "sensor": "Simulated Sentinel-1 C-band SAR (VV polarization)",
        "before_timestamp_utc": "2025-11-28T00:32:00Z",
        "after_timestamp_utc": "2025-12-01T00:32:00Z",
        "crs": "EPSG:4326",
        "units": "dB",
        "band_meaning": (
            "VV backscatter sigma0 in decibels; water exhibits low specular return (<-15 dB)"
        ),
        "width_px": size,
        "height_px": size,
        "pixel_size_m": 5.0,
        "bounds_lonlat": [west, south, east, north],
        "origin_lat_deg": ORIGIN_LAT,
        "origin_lon_deg": ORIGIN_LON,
        "local_bounds_m": [-400.0, -400.0, 400.0, 400.0],
        "licence": "CC0-1.0 (synthetically generated for Floodline demo)",
    }
    (sat_dir / "metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


def generate_uav_mission() -> None:
    """Create camera.json, telemetry.csv, ground_truth.json, and H.264 mission_clip.mp4."""
    uav_dir = DEMO / "uav"
    uav_dir.mkdir(parents=True, exist_ok=True)

    width_px, height_px = 640, 360
    fx, fy = 560.0, 560.0
    cx, cy = width_px / 2.0, height_px / 2.0
    camera = {
        "provenance": "simulated",
        "model": "Simulated 1-inch CMOS UAV Camera",
        "width_px": width_px,
        "height_px": height_px,
        "fx": fx,
        "fy": fy,
        "cx": cx,
        "cy": cy,
        "dist_coeffs": [0.0, 0.0, 0.0, 0.0, 0.0],
        "camera_to_body_convention": (
            "Camera frame: x right, y down, z forward (optical axis). "
            "At gimbal_pitch=-90 deg (nadir), camera z aligns with body +Z (down), "
            "camera y aligns with body -X (aft), camera x aligns with body +Y (right)."
        ),
        "notes": (
            "Lever arm and shutter-telemetry time offset are ignored in this simulated mission."
        ),
    }
    (uav_dir / "camera.json").write_text(json.dumps(camera, indent=2), encoding="utf-8")

    # Known ground objects (used ONLY for synthetic rendering & evaluation ground truth)
    gt_objects = [
        {"id": "GT-P01", "class": "person", "east_m": 45.0, "north_m": -15.0, "size_m": 2.2},
        {"id": "GT-P02", "class": "person", "east_m": 62.0, "north_m": 68.0, "size_m": 2.2},
        {"id": "GT-P03", "class": "person", "east_m": 168.0, "north_m": 45.0, "size_m": 2.2},
        {"id": "GT-V01", "class": "vehicle", "east_m": 15.0, "north_m": 85.0, "size_m": 4.8},
        {"id": "GT-V02", "class": "vehicle", "east_m": 110.0, "north_m": 100.0, "size_m": 4.8},
        {"id": "GT-V03", "class": "vehicle", "east_m": 150.0, "north_m": -45.0, "size_m": 4.8},
        {"id": "GT-B01", "class": "building", "east_m": 75.0, "north_m": 70.0, "size_m": 18.0},
        {"id": "GT-B02", "class": "building", "east_m": 175.0, "north_m": 40.0, "size_m": 18.0},
    ]

    num_frames = 30
    fps = 5.0
    alt_agl = 90.0
    telemetry_rows = []
    gt_frames: list[dict[str, Any]] = []
    frames_bgr: list[np.ndarray] = []

    # UAV flies West->East from (0, 20) to (180, 60) at 90 m AGL, nadir gimbal (-90 deg)
    for i in range(num_frames):
        frac = i / max(1, num_frames - 1)
        uav_e = 0.0 + 180.0 * frac
        uav_n = 15.0 + 45.0 * frac
        uav_lon, uav_lat = en_to_lonlat(uav_e, uav_n)
        t_s = round(i / fps, 2)
        telemetry_rows.append(
            {
                "t_s": t_s,
                "frame_index": i,
                "lat_deg": uav_lat,
                "lon_deg": uav_lon,
                "alt_msl_m": round(alt_agl + 12.0, 2),
                "rel_alt_m": alt_agl,
                "yaw_deg": 0.0,
                "pitch_deg": 0.0,
                "roll_deg": 0.0,
                "gimbal_pitch_deg": -90.0,
                "gimbal_yaw_deg": 0.0,
                "gimbal_roll_deg": 0.0,
            }
        )
        img, frame_obs = _render_uav_frame(
            uav_e=uav_e,
            uav_n=uav_n,
            alt_agl=alt_agl,
            width_px=width_px,
            height_px=height_px,
            fx=fx,
            fy=fy,
            cx=cx,
            cy=cy,
            gt_objects=gt_objects,
        )
        gt_frames.append({"frame_index": i, "t_s": t_s, "objects": frame_obs})
        frames_bgr.append(img)

    # Write telemetry.csv
    fieldnames = list(telemetry_rows[0].keys())
    with (uav_dir / "telemetry.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(telemetry_rows)

    # Write ground_truth.json (evaluation only)
    gt_payload = {
        "provenance": "simulated",
        "warning": "Evaluation ground truth only. Pipeline under test must not read this file.",
        "objects": [
            {
                "id": o["id"],
                "class": o["class"],
                "lon_deg": en_to_lonlat(o["east_m"], o["north_m"])[0],
                "lat_deg": en_to_lonlat(o["east_m"], o["north_m"])[1],
            }
            for o in gt_objects
        ],
        "frames": gt_frames,
    }
    (uav_dir / "ground_truth.json").write_text(json.dumps(gt_payload, indent=2), encoding="utf-8")

    _encode_demo_mp4(frames_bgr, uav_dir / "mission_clip.mp4", width_px, height_px, fps)


def _render_uav_frame(
    *,
    uav_e: float,
    uav_n: float,
    alt_agl: float,
    width_px: int,
    height_px: int,
    fx: float,
    fy: float,
    cx: float,
    cy: float,
    gt_objects: list[dict[str, Any]],
) -> tuple[np.ndarray, list[dict[str, Any]]]:
    """Render one synthetic nadir UAV frame and project visible ground truth objects."""
    img = np.full((height_px, width_px, 3), (125, 138, 128), dtype=np.uint8)

    for px_y in range(0, height_px, 8):
        world_n = uav_n - (px_y - cy) * alt_agl / fy
        for px_x in range(0, width_px, 8):
            world_e = uav_e + (px_x - cx) * alt_agl / fx
            in_lobe = ((world_e - 115.0) / 145.0) ** 2 + ((world_n - 15.0) / 195.0) ** 2 <= 1.0
            if in_lobe:
                img[px_y : px_y + 8, px_x : px_x + 8] = (140, 105, 70)

    for road_n in (-100.0, 100.0):
        v_road = int(round(cy - fy * (road_n - uav_n) / alt_agl))
        if 0 <= v_road < height_px:
            cv2.line(img, (0, v_road), (width_px - 1, v_road), (90, 90, 95), 6)

    frame_obs: list[dict[str, Any]] = []
    for obj in gt_objects:
        u = cx + fx * ((obj["east_m"] - uav_e) / alt_agl)
        v = cy - fy * ((obj["north_m"] - uav_n) / alt_agl)
        half_px = max(6.0, (obj["size_m"] / 2.0) * fx / alt_agl)
        if not (8 <= u <= width_px - 8 and 8 <= v <= height_px - 8):
            continue
        x1 = max(0, int(round(u - half_px)))
        y1 = max(0, int(round(v - half_px)))
        x2 = min(width_px - 1, int(round(u + half_px)))
        y2 = min(height_px - 1, int(round(v + half_px)))
        if obj["class"] == "person":
            center = (int(round(u)), int(round(v)))
            radius = max(6, int(half_px))
            cv2.circle(img, center, radius, (30, 85, 235), -1)
            cv2.circle(img, center, radius, (20, 20, 20), 1)
        elif obj["class"] == "vehicle":
            cv2.rectangle(img, (x1, y1), (x2, y2), (220, 220, 235), -1)
            cv2.rectangle(img, (x1, y1), (x2, y2), (30, 30, 35), 2)
        else:
            cv2.rectangle(img, (x1, y1), (x2, y2), (165, 175, 190), -1)
            cv2.rectangle(img, (x1, y1), (x2, y2), (45, 50, 55), 2)
        obj_lon, obj_lat = en_to_lonlat(obj["east_m"], obj["north_m"])
        frame_obs.append(
            {
                "id": obj["id"],
                "class": obj["class"],
                "u_px": round(u, 2),
                "v_px": round(v, 2),
                "bbox_px": [x1, y1, x2, y2],
                "lat_deg": obj_lat,
                "lon_deg": obj_lon,
            }
        )
    return img, frame_obs


def _encode_demo_mp4(
    frames_bgr: list[np.ndarray],
    out_mp4: Path,
    width_px: int,
    height_px: int,
    fps: float,
) -> None:
    """Encode synthetic BGR frames to browser-playable H.264 MP4."""
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ffmpeg_exe,
        "-y",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        f"{width_px}x{height_px}",
        "-r",
        str(fps),
        "-i",
        "-",
        "-an",
        "-vcodec",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    assert proc.stdin is not None
    for frame in frames_bgr:
        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    stderr_out = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"ffmpeg failed ({ret}): {stderr_out}")


def main() -> None:
    DEMO.mkdir(parents=True, exist_ok=True)
    outputs = {
        "aoi.geojson": generate_aoi(),
        "roads.geojson": generate_roads(),
        "buildings.geojson": generate_buildings(),
        "facilities.geojson": generate_facilities(),
        "resources.json": generate_resources(),
        "assumptions.json": generate_assumptions(),
    }
    for filename, payload in outputs.items():
        (DEMO / filename).write_text(json.dumps(payload, indent=2), encoding="utf-8")
    generate_satellite_rasters()
    generate_uav_mission()
    print(f"Demo data generated successfully in {DEMO}")


if __name__ == "__main__":
    main()
