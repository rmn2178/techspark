"""Lightweight multi-frame IoU object tracker assigning persistent track IDs.

Inputs/Outputs: Stateful IoUTracker consuming per-frame RawDetections and emitting TrackedDetections.
Conventions: Greedy highest-IoU matching constrained to matching object classes.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from backend.app.perception.nms import compute_iou
from backend.app.perception.types import RawDetection, TrackedDetection


@dataclass
class _TrackState:
    track_id: int
    class_name: str
    bbox_px: tuple[float, float, float, float]
    missed_frames: int = 0


class IoUTracker:
    """Assigns persistent integer track IDs across video frames via IoU matching."""

    def __init__(self, iou_threshold: float = 0.25, max_missed_frames: int = 5) -> None:
        self._iou_threshold = iou_threshold
        self._max_missed_frames = max_missed_frames
        self._next_id = 1
        self._tracks: list[_TrackState] = []

    def reset(self) -> None:
        self._next_id = 1
        self._tracks.clear()

    def update(self, detections: Sequence[RawDetection]) -> list[TrackedDetection]:
        """Match incoming detections to active tracks and return TrackedDetections."""
        if not detections:
            self._age_tracks(matched_track_ids=set())
            return []

        # Build candidate (iou, track_idx, det_idx) pairs for same-class matches
        candidates: list[tuple[float, int, int]] = []
        for t_idx, track in enumerate(self._tracks):
            for d_idx, det in enumerate(detections):
                if track.class_name != det.class_name:
                    continue
                iou = compute_iou(track.bbox_px, det.bbox_px)
                if iou >= self._iou_threshold:
                    candidates.append((iou, t_idx, d_idx))

        candidates.sort(key=lambda item: -item[0])

        matched_tracks: set[int] = set()
        matched_dets: set[int] = set()
        det_to_track_id: dict[int, int] = {}

        for _iou, t_idx, d_idx in candidates:
            if t_idx in matched_tracks or d_idx in matched_dets:
                continue
            matched_tracks.add(t_idx)
            matched_dets.add(d_idx)
            track = self._tracks[t_idx]
            track.bbox_px = detections[d_idx].bbox_px
            track.missed_frames = 0
            det_to_track_id[d_idx] = track.track_id

        matched_track_ids = {self._tracks[i].track_id for i in matched_tracks}
        self._age_tracks(matched_track_ids=matched_track_ids)

        # Spawn new tracks for unmatched detections
        for d_idx, det in enumerate(detections):
            if d_idx not in det_to_track_id:
                new_id = self._next_id
                self._next_id += 1
                self._tracks.append(
                    _TrackState(
                        track_id=new_id,
                        class_name=det.class_name,
                        bbox_px=det.bbox_px,
                        missed_frames=0,
                    )
                )
                det_to_track_id[d_idx] = new_id

        results: list[TrackedDetection] = []
        for d_idx, det in enumerate(detections):
            results.append(
                TrackedDetection(
                    class_name=det.class_name,
                    confidence=det.confidence,
                    bbox_px=det.bbox_px,
                    frame_index=det.frame_index,
                    backend=det.backend,
                    source=det.source,
                    track_id=det_to_track_id[d_idx],
                )
            )
        return results

    def _age_tracks(self, matched_track_ids: set[int]) -> None:
        kept: list[_TrackState] = []
        for track in self._tracks:
            if track.track_id not in matched_track_ids:
                track.missed_frames += 1
            if track.missed_frames <= self._max_missed_frames:
                kept.append(track)
        self._tracks = kept
