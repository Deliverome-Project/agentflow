"""Interactive Matplotlib ellipse gate tool (drag to draw, resize, move, rotate)."""

from __future__ import annotations

import math

import numpy as np
from matplotlib.patches import Polygon
from matplotlib.widgets import AxesWidget

from .ellipse import ellipse_boundary_points, ellipse_contains_point, ellipse_from_bounds
from .gate_selectors import _data_coords
from .theme import BERRY, CORAL

ELLIPSE_HELP = (
    "Drag axis handles to resize, drag the outer knob to rotate, "
    "drag inside to move, or drag outside to draw a new ellipse."
)


class GateEllipseSelector(AxesWidget):
    """Draw and edit a rotated 2D ellipse directly in transformed recipe coordinates.

    Hit-testing uses display pixels so handles stay easy to grab even when the X and Y
    detectors span vastly different numeric scales (e.g., linear scatter vs. logicle).
    """

    def __init__(
        self,
        ax,
        onselect,
        *,
        interactive: bool = True,
        edgecolor: str = BERRY,
        facecolor: str = CORAL,
        grab_range: float = 14.0,
    ):
        super().__init__(ax)
        self.onselect = onselect
        self.interactive = interactive
        self.grab_range = float(grab_range)
        self._center: list[float] | None = None
        self._radii: list[float] | None = None
        self._angle: float = 0.0
        self._mode: str | None = None
        self._press_data: tuple[float, float] | None = None
        self._orig_center: list[float] | None = None
        self._visible = True

        self._patch = Polygon(
            np.empty((0, 2)),
            closed=True,
            facecolor=facecolor,
            edgecolor=edgecolor,
            alpha=0.18,
            linewidth=0,
            visible=False,
            zorder=4,
        )
        ax.add_patch(self._patch)
        (self._outline,) = ax.plot([], [], color=edgecolor, linewidth=2.0, visible=False, zorder=5)
        (self._rot_stem,) = ax.plot(
            [], [], color=edgecolor, linewidth=1.2, linestyle="--", visible=False, zorder=5
        )
        (self._axis_handles,) = ax.plot(
            [],
            [],
            linestyle="none",
            marker="o",
            markersize=7.5,
            markerfacecolor="white",
            markeredgecolor=edgecolor,
            markeredgewidth=1.6,
            visible=False,
            zorder=6,
        )
        (self._rot_handle,) = ax.plot(
            [],
            [],
            linestyle="none",
            marker="o",
            markersize=8.0,
            markerfacecolor=facecolor,
            markeredgecolor=edgecolor,
            markeredgewidth=1.6,
            visible=False,
            zorder=6,
        )

        self.connect_event("button_press_event", self._on_press)
        self.connect_event("motion_notify_event", self._on_move)
        self.connect_event("button_release_event", self._on_release)

    @property
    def ellipse(self) -> dict | None:
        if self._center is None or self._radii is None:
            return None
        return {
            "center": [float(self._center[0]), float(self._center[1])],
            "radii": [float(self._radii[0]), float(self._radii[1])],
            "angle": float(self._angle),
        }

    def set_ellipse(self, center, radii, angle: float = 0.0):
        self._center = [float(center[0]), float(center[1])]
        self._radii = [float(radii[0]), float(radii[1])]
        self._angle = float(angle)
        self._redraw()

    def clear(self):
        self._center = None
        self._radii = None
        self._angle = 0.0
        self._mode = None
        self._redraw()

    def set_visible(self, visible: bool):
        self._visible = bool(visible)
        self._redraw()

    def _axis_points(self) -> np.ndarray:
        cx, cy = self._center
        rx, ry = self._radii
        theta = math.radians(self._angle)
        c, s = math.cos(theta), math.sin(theta)
        return np.array(
            [
                [cx + rx * c, cy + rx * s],
                [cx - rx * c, cy - rx * s],
                [cx - ry * s, cy + ry * c],
                [cx + ry * s, cy - ry * c],
            ],
            dtype=float,
        )

    def _rotation_point(self) -> np.ndarray:
        """Place the rotation handle 22 screen pixels past the +rx vertex."""
        axes_pts = self._axis_points()
        p_center = self.ax.transData.transform(self._center)
        p_plus = self.ax.transData.transform(axes_pts[0])
        delta = p_plus - p_center
        norm = float(np.hypot(delta[0], delta[1]))
        direction = delta / norm if norm > 1e-6 else np.array([1.0, 0.0])
        rot_px = p_plus + direction * 22.0
        return np.asarray(self.ax.transData.inverted().transform(rot_px), dtype=float)

    def _redraw(self):
        show = self._visible and self._center is not None and self._radii is not None
        if not show:
            for artist in (self._patch, self._outline, self._rot_stem, self._axis_handles, self._rot_handle):
                artist.set_visible(False)
            self.ax.figure.canvas.draw_idle()
            return
        pts = ellipse_boundary_points(self._center, self._radii, self._angle, n=128)
        self._patch.set_xy(pts)
        self._patch.set_visible(True)
        self._outline.set_data(pts[:, 0], pts[:, 1])
        self._outline.set_visible(True)
        show_handles = self.interactive
        if show_handles:
            axis_pts = self._axis_points()
            rot_pt = self._rotation_point()
            self._axis_handles.set_data(axis_pts[:, 0], axis_pts[:, 1])
            self._rot_handle.set_data([rot_pt[0]], [rot_pt[1]])
            self._rot_stem.set_data([axis_pts[0, 0], rot_pt[0]], [axis_pts[0, 1], rot_pt[1]])
        for artist in (self._axis_handles, self._rot_handle, self._rot_stem):
            artist.set_visible(show_handles)
        self.ax.figure.canvas.draw_idle()

    def _min_radii(self) -> tuple[float, float]:
        x0, x1 = self.ax.get_xlim()
        y0, y1 = self.ax.get_ylim()
        return max(abs(x1 - x0) * 1e-4, 1e-9), max(abs(y1 - y0) * 1e-4, 1e-9)

    def _on_press(self, event):
        if not self.active or event.button != 1 or event.inaxes != self.ax:
            return
        x, y = _data_coords(self.ax, event)
        if x is None or y is None:
            return
        self._press_data = (float(x), float(y))

        if self.interactive and self._center is not None and self._radii is not None:
            cursor_px = np.array([event.x, event.y], dtype=float)
            rot_px = self.ax.transData.transform(self._rotation_point())
            if float(np.hypot(*(cursor_px - rot_px))) <= self.grab_range:
                self._mode = "rotate"
                return
            axis_px = self.ax.transData.transform(self._axis_points())
            dists = np.hypot(axis_px[:, 0] - cursor_px[0], axis_px[:, 1] - cursor_px[1])
            nearest = int(np.argmin(dists))
            if float(dists[nearest]) <= self.grab_range:
                self._mode = "resize_x" if nearest in (0, 1) else "resize_y"
                return
            if ellipse_contains_point(self._center, self._radii, self._angle, (x, y)):
                self._mode = "move"
                self._orig_center = list(self._center)
                return

        self._mode = "create"
        self._center = [float(x), float(y)]
        min_rx, min_ry = self._min_radii()
        self._radii = [min_rx, min_ry]
        self._angle = 0.0
        self._redraw()

    def _on_move(self, event):
        if not self.active or self._mode is None or self._press_data is None:
            return
        x, y = _data_coords(self.ax, event)
        if x is None or y is None or not (np.isfinite(x) and np.isfinite(y)):
            return
        min_rx, min_ry = self._min_radii()
        if self._mode == "create":
            x0, y0 = self._press_data
            spec = ellipse_from_bounds([x0, x, y0, y])
            self._center = spec["center"]
            self._radii = [max(spec["radii"][0], min_rx), max(spec["radii"][1], min_ry)]
            self._angle = 0.0
        elif self._mode == "move":
            dx = float(x) - self._press_data[0]
            dy = float(y) - self._press_data[1]
            self._center = [self._orig_center[0] + dx, self._orig_center[1] + dy]
        elif self._mode == "rotate":
            dx = float(x) - self._center[0]
            dy = float(y) - self._center[1]
            if dx != 0.0 or dy != 0.0:
                self._angle = float(math.degrees(math.atan2(dy, dx)))
        elif self._mode == "resize_x":
            theta = math.radians(self._angle)
            proj = abs((float(x) - self._center[0]) * math.cos(theta) + (float(y) - self._center[1]) * math.sin(theta))
            self._radii = [max(proj, min_rx), self._radii[1]]
        elif self._mode == "resize_y":
            theta = math.radians(self._angle)
            proj = abs(-(float(x) - self._center[0]) * math.sin(theta) + (float(y) - self._center[1]) * math.cos(theta))
            self._radii = [self._radii[0], max(proj, min_ry)]
        self._redraw()

    def _on_release(self, event):
        if not self.active or self._mode is None:
            return
        mode = self._mode
        self._mode = None
        if mode == "create" and self._press_data is not None:
            x, y = _data_coords(self.ax, event)
            if x is not None and y is not None and np.isfinite(x) and np.isfinite(y):
                x0, y0 = self._press_data
                spec = ellipse_from_bounds([x0, x, y0, y])
                if spec["radii"][0] <= 0 or spec["radii"][1] <= 0:
                    self.clear()
                    return
                self._center = spec["center"]
                self._radii = spec["radii"]
                self._angle = 0.0
                self._redraw()
        if self.ellipse is not None:
            self.onselect(self.ellipse)
