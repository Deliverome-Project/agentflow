"""Pure-math helpers for 2D elliptical gates compiled to FlowKit EllipsoidGate.

An Agentflow ellipse gate is parameterized in transformed gate coordinates by:
- ``center``: ``[cx, cy]``
- ``radii``: ``[rx, ry]`` (strictly positive semi-axis lengths)
- ``angle``: counterclockwise rotation in degrees from the +x axis

This maps bijectively to a GatingML / FlowKit ``EllipsoidGate`` with
``coordinates = center``, ``distance_square = 1.0``, and symmetric positive-definite
covariance matrix ``R @ diag(rx^2, ry^2) @ R.T``.
"""

from __future__ import annotations

import math

import numpy as np

ELLIPSE_KEYS = ("center", "radii", "angle")


def validate_ellipse(gate: dict) -> tuple[list[float], list[float], float]:
    """Validate and return ``(center, radii, angle)`` for an ellipse gate."""
    center = np.asarray(gate.get("center"), dtype=float)
    radii = np.asarray(gate.get("radii"), dtype=float)
    angle = gate.get("angle")
    if center.shape != (2,) or not np.isfinite(center).all():
        raise ValueError("Ellipse requires a finite 2D center [cx, cy]")
    if radii.shape != (2,) or not np.isfinite(radii).all() or (radii <= 0).any():
        raise ValueError("Ellipse requires two strictly positive finite radii [rx, ry]")
    if angle is None or isinstance(angle, bool) or not np.isfinite(float(angle)):
        raise ValueError("Ellipse requires a finite rotation angle in degrees")
    return [float(center[0]), float(center[1])], [float(radii[0]), float(radii[1])], float(angle)


def ellipse_covariance(radii, angle: float) -> list[list[float]]:
    """Return the 2x2 GatingML covariance matrix for ``distance_square = 1.0``."""
    rx, ry = float(radii[0]), float(radii[1])
    theta = math.radians(float(angle))
    cos_t, sin_t = math.cos(theta), math.sin(theta)
    rx2, ry2 = rx * rx, ry * ry
    c00 = rx2 * cos_t * cos_t + ry2 * sin_t * sin_t
    c01 = (rx2 - ry2) * cos_t * sin_t
    c11 = rx2 * sin_t * sin_t + ry2 * cos_t * cos_t
    return [[float(c00), float(c01)], [float(c01), float(c11)]]


def ellipse_boundary_points(center, radii, angle: float, n: int = 128, *, closed: bool = True) -> np.ndarray:
    """Return ``(n+1, 2)`` (if closed) or ``(n, 2)`` points along the ellipse perimeter."""
    cx, cy = float(center[0]), float(center[1])
    rx, ry = float(radii[0]), float(radii[1])
    theta = math.radians(float(angle))
    cos_t, sin_t = math.cos(theta), math.sin(theta)
    t = np.linspace(0.0, 2.0 * np.pi, n + 1 if closed else n, endpoint=closed)
    u = rx * np.cos(t)
    v = ry * np.sin(t)
    x = cx + u * cos_t - v * sin_t
    y = cy + u * sin_t + v * cos_t
    return np.column_stack([x, y])


def ellipse_bounds(center, radii, angle: float) -> list[float]:
    """Return exact axis-aligned bounding box ``[xmin, xmax, ymin, ymax]``."""
    cx, cy = float(center[0]), float(center[1])
    rx, ry = float(radii[0]), float(radii[1])
    theta = math.radians(float(angle))
    cos_t, sin_t = math.cos(theta), math.sin(theta)
    hx = math.hypot(rx * cos_t, ry * sin_t)
    hy = math.hypot(rx * sin_t, ry * cos_t)
    return [cx - hx, cx + hx, cy - hy, cy + hy]


def ellipse_from_bounds(bounds) -> dict:
    """Inscribe an axis-aligned ellipse inside ``[xmin, xmax, ymin, ymax]``."""
    x0, x1, y0, y1 = [float(v) for v in bounds]
    xmin, xmax = min(x0, x1), max(x0, x1)
    ymin, ymax = min(y0, y1), max(y0, y1)
    return {
        "center": [0.5 * (xmin + xmax), 0.5 * (ymin + ymax)],
        "radii": [0.5 * (xmax - xmin), 0.5 * (ymax - ymin)],
        "angle": 0.0,
    }


def ellipse_contains_point(center, radii, angle: float, point) -> bool:
    """Return True if 2D ``point`` lies on or inside the ellipse (for UI hit-testing only)."""
    dx = float(point[0]) - float(center[0])
    dy = float(point[1]) - float(center[1])
    theta = math.radians(float(angle))
    cos_t, sin_t = math.cos(theta), math.sin(theta)
    u = dx * cos_t + dy * sin_t
    v = -dx * sin_t + dy * cos_t
    rx, ry = float(radii[0]), float(radii[1])
    return (u / rx) ** 2 + (v / ry) ** 2 <= 1.0


def migrate_ellipse(geometry: dict, converters) -> dict:
    """Migrate an ellipse across detector transform changes via perimeter covariance fit.

    Sampling ``N`` uniform parametric points around the ellipse yields an exact
    covariance identity ``2 * cov(pts) == R @ diag(rx^2, ry^2) @ R.T`` under affine
    maps and the closest smooth ellipse under nonlinear monotonic transforms.
    """
    pts = ellipse_boundary_points(geometry["center"], geometry["radii"], geometry["angle"], n=96, closed=False)
    mapped = np.column_stack([converters[0][0](pts[:, 0]), converters[1][0](pts[:, 1])])
    center = mapped.mean(axis=0)
    centered = mapped - center
    cov = 2.0 * (centered.T @ centered) / len(mapped)
    eigvals, eigvecs = np.linalg.eigh(cov)
    # Order major axis first so angle is well-defined.
    order = np.argsort(eigvals)[::-1]
    eigvals = np.maximum(eigvals[order], np.finfo(float).tiny)
    major = eigvecs[:, order[0]]
    radii = [float(math.sqrt(eigvals[0])), float(math.sqrt(eigvals[1]))]
    angle = float(math.degrees(math.atan2(major[1], major[0])))
    if angle > 90.0:
        angle -= 180.0
    elif angle <= -90.0:
        angle += 180.0
    return {
        "center": [float(center[0]), float(center[1])],
        "radii": radii,
        "angle": angle,
    }
