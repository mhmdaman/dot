"""
Winter Lakeside Swing — halftone Pygame scene
---------------------------------------------
A crisp, dot-matrix winter afternoon scene inspired by the reference artwork.

Performance:
- The static halftone background (sky, afternoon sun, mountain, crystal-clear
  lake, snowbank, and oak/willow tree) is rendered once and cached.
- Each frame only updates the dynamic halftone cells affected by the gently
  oscillating swing, its soft snow shadow, and calm falling snowflakes.

Controls:
- F11 : Toggle fullscreen
- Esc : Quit

Install:
    python -m pip install pygame

Run:
    python first.py
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import Sequence

import pygame


# ---------------------------------------------------------------------
# Display & grid configuration
# ---------------------------------------------------------------------
COLS = 160
ROWS = 194
CELL = 7
DOT_RADIUS = 3

WIDTH = COLS * CELL
HEIGHT = ROWS * CELL
FPS = 60

SKY_END = 0.445
LAKE_END = 0.735

SUN_U = 0.275
SUN_V = 0.145

SWING_LEFT_U = 0.505
SWING_RIGHT_U = 0.680
SWING_SEAT_V = 0.698

Color = tuple[int, int, int]
Point = tuple[float, float]


@dataclass(frozen=True)
class Palette:
    """Cohesive winter-afternoon color palette."""

    sky_top: Color = (148, 182, 218)
    sky_bottom: Color = (206, 226, 244)
    sun_core: Color = (255, 252, 238)
    sun_halo: Color = (250, 232, 198)

    mountain_lit: Color = (182, 202, 224)
    mountain_shade: Color = (146, 168, 194)
    treeline: Color = (38, 50, 68)
    treeline_frost: Color = (212, 226, 240)

    lake_deep: Color = (40, 78, 114)
    lake_mid: Color = (68, 126, 164)
    lake_shallow: Color = (128, 184, 208)
    lake_sun_glow: Color = (255, 244, 210)
    lake_sparkle: Color = (255, 253, 242)

    snow_bright: Color = (254, 255, 255)
    snow_mid: Color = (242, 247, 253)
    snow_bottom: Color = (224, 234, 247)
    snow_shadow: Color = (184, 202, 226)

    bark_dark: Color = (32, 24, 20)
    bark_mid: Color = (58, 44, 34)
    bark_rim: Color = (88, 69, 53)
    moss: Color = (118, 114, 84)

    rope_core: Color = (214, 194, 140)
    rope_shade: Color = (164, 144, 98)
    seat_snow: Color = (252, 254, 255)
    seat_wood: Color = (148, 122, 84)
    seat_under: Color = (98, 82, 62)

    flake: Color = (253, 254, 255)
    letterbox: Color = (12, 15, 21)


PALETTE = Palette()


# ---------------------------------------------------------------------
# Color & geometry helpers
# ---------------------------------------------------------------------
def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = clamp((x - edge0) / (edge1 - edge0))
    return t * t * (3.0 - 2.0 * t)


def mix(c1: Color, c2: Color, amount: float) -> Color:
    t = clamp(amount)
    return (
        round(c1[0] + (c2[0] - c1[0]) * t),
        round(c1[1] + (c2[1] - c1[1]) * t),
        round(c1[2] + (c2[2] - c1[2]) * t),
    )


def luminance(col: Color) -> float:
    return (0.2126 * col[0] + 0.7152 * col[1] + 0.0722 * col[2]) / 255.0


def dot_gap_color(col: Color) -> Color:
    """Compute the subtle cell-backdrop color so snow stays bright white."""
    lum = luminance(col)
    backdrop_weight = 0.34 + 0.44 * (lum ** 1.15)
    return mix((16, 21, 29), col, backdrop_weight)


def draw_halftone_dot(surface: pygame.Surface, gx: int, gy: int, col: Color) -> None:
    """Draw one halftone dot cell at grid coordinates (gx, gy)."""
    x0 = gx * CELL
    y0 = gy * CELL
    surface.fill(dot_gap_color(col), (x0, y0, CELL, CELL))
    pygame.draw.circle(surface, col, (x0 + CELL // 2, y0 + CELL // 2), DOT_RADIUS)


def point_segment_distance(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> tuple[float, float]:
    """Return (distance, projection_t) from point (px, py) to segment AB."""
    dx = bx - ax
    dy = by - ay
    denom = dx * dx + dy * dy
    if denom <= 1e-9:
        return math.hypot(px - ax, py - ay), 0.0
    t = clamp(((px - ax) * dx + (py - ay) * dy) / denom)
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy)), t


# ---------------------------------------------------------------------
# Tree geometry (normalized coordinates, evaluated cleanly in grid space)
# ---------------------------------------------------------------------
@dataclass(frozen=True)
class BranchSegment:
    ax: float
    ay: float
    bx: float
    by: float
    ra: float
    rb: float


# Main sweeping limb supporting the swing and hanging moss.
MAIN_BRANCH_CURVE: tuple[tuple[float, float, float], ...] = (
    (-0.05, 0.282, 0.011),
    (0.10, 0.232, 0.013),
    (0.26, 0.205, 0.015),
    (0.42, 0.198, 0.016),
    (0.56, 0.211, 0.017),
    (0.68, 0.238, 0.019),
    (0.80, 0.285, 0.022),
    (0.90, 0.345, 0.025),
)

# Secondary canopy branches (normalized (u, v, thickness)).
SECONDARY_BRANCH_CURVES: tuple[tuple[tuple[float, float, float], ...], ...] = (
    # Upper canopy: sweeping asymmetrically from the trunk and tapering across the top
    (
        (-0.04, 0.024, 0.008),
        (0.14, 0.014, 0.011),
        (0.34, 0.022, 0.013),
        (0.54, 0.036, 0.016),
        (0.73, 0.072, 0.020),
        (0.89, 0.140, 0.026),
    ),
    # Upper-left gnarled limbs reaching up and out (leaving the sun pocket clear)
    ((-0.03, 0.185, 0.009), (0.05, 0.142, 0.008), (0.11, 0.095, 0.007), (0.16, 0.042, 0.005)),
    ((0.03, 0.252, 0.010), (0.09, 0.198, 0.008), (0.13, 0.152, 0.006), (0.14, 0.092, 0.004)),
    ((0.12, 0.228, 0.008), (0.17, 0.182, 0.007), (0.20, 0.142, 0.005), (0.21, 0.098, 0.003)),
    # Central branching forks (gnarled, tapering into fine upper twigs)
    ((0.33, 0.201, 0.010), (0.37, 0.152, 0.008), (0.39, 0.102, 0.006), (0.38, 0.048, 0.004)),
    ((0.37, 0.152, 0.006), (0.43, 0.118, 0.005), (0.48, 0.088, 0.003)),
    ((0.48, 0.203, 0.010), (0.53, 0.155, 0.008), (0.59, 0.116, 0.006), (0.64, 0.070, 0.004)),
    ((0.53, 0.155, 0.006), (0.54, 0.105, 0.004), (0.52, 0.062, 0.003)),
    # Right-side limbs growing out from trunk and main bough
    ((0.63, 0.225, 0.010), (0.69, 0.175, 0.008), (0.75, 0.142, 0.006), (0.81, 0.115, 0.005)),
    ((0.76, 0.266, 0.012), (0.81, 0.212, 0.010), (0.85, 0.178, 0.009), (0.89, 0.165, 0.010)),
    ((0.68, 0.098, 0.007), (0.75, 0.118, 0.010), (0.83, 0.132, 0.014), (0.90, 0.142, 0.018)),
    ((0.83, 0.298, 0.011), (0.87, 0.258, 0.013), (0.90, 0.232, 0.015)),
    # Delicate secondary twigs
    ((0.25, 0.206, 0.005), (0.28, 0.178, 0.004), (0.30, 0.155, 0.003)),
    ((0.69, 0.175, 0.005), (0.66, 0.132, 0.004), (0.64, 0.095, 0.003)),
    ((0.79, 0.088, 0.006), (0.73, 0.045, 0.004), (0.68, 0.015, 0.003)),
)


def _to_grid_segments(
    curves: Sequence[Sequence[tuple[float, float, float]]],
) -> list[BranchSegment]:
    segments: list[BranchSegment] = []
    for curve in curves:
        pts = [(u * COLS, v * ROWS, t * ROWS) for u, v, t in curve]
        for (ax, ay, ra), (bx, by, rb) in zip(pts[:-1], pts[1:]):
            segments.append(BranchSegment(ax, ay, bx, by, ra, rb))
    return segments


BRANCH_SEGMENTS = _to_grid_segments((MAIN_BRANCH_CURVE, *SECONDARY_BRANCH_CURVES))


def eval_curve_at_u(
    curve: Sequence[tuple[float, float, float]], u: float
) -> tuple[float, float]:
    """Interpolate (v, thickness) along a polyline curve at normalized horizontal u."""
    if u <= curve[0][0]:
        return curve[0][1], curve[0][2]
    for (u0, v0, t0), (u1, v1, t1) in zip(curve[:-1], curve[1:]):
        if u <= u1:
            alpha = (u - u0) / max(1e-6, u1 - u0)
            return v0 + (v1 - v0) * alpha, t0 + (t1 - t0) * alpha
    return curve[-1][1], curve[-1][2]


def main_branch_bottom_gy(gx: float) -> float:
    """Exact grid-Y of the underside of the main sweeping branch at grid-X gx."""
    v, thickness = eval_curve_at_u(MAIN_BRANCH_CURVE, gx / COLS)
    return (v + thickness * 0.72) * ROWS


def branch_color_at(gx: float, gy: float) -> Color | None:
    """Return bark color if (gx, gy) falls on a branch, otherwise None."""
    best_ratio = 1.0
    best_segment: BranchSegment | None = None

    for seg in BRANCH_SEGMENTS:
        pad = max(seg.ra, seg.rb) + 0.5
        if (
            gx < min(seg.ax, seg.bx) - pad
            or gx > max(seg.ax, seg.bx) + pad
            or gy < min(seg.ay, seg.by) - pad
            or gy > max(seg.ay, seg.by) + pad
        ):
            continue
        dist, t = point_segment_distance(gx, gy, seg.ax, seg.ay, seg.bx, seg.by)
        radius = seg.ra + (seg.rb - seg.ra) * t
        if radius > 0.0 and dist < radius:
            ratio = dist / radius
            if ratio < best_ratio:
                best_ratio = ratio
                best_segment = seg

    if best_segment is None:
        return None

    # Subtle afternoon sun rim-light on sun-facing upper-left branch edges
    u = gx / COLS
    v = gy / ROWS
    sun_proximity = math.exp(-(((u - SUN_U) / 0.35) ** 2 + ((v - SUN_V) / 0.25) ** 2))
    shade = mix(PALETTE.bark_dark, PALETTE.bark_mid, best_ratio * 0.65)
    if best_ratio > 0.68 and sun_proximity > 0.15:
        shade = mix(shade, PALETTE.bark_rim, sun_proximity * 0.45)
    return shade


def trunk_bounds_u(v: float) -> float:
    """Left edge of the tree trunk at normalized height v."""
    root_flare = 0.064 * math.exp(-((v - 0.775) / 0.085) ** 2)
    taper = 0.012 * v
    organic_edge = 0.0035 * math.sin(v * 32.0) + 0.002 * math.cos(v * 67.0)
    return 0.882 - taper - root_flare + organic_edge


def trunk_bottom_v(u: float) -> float:
    """Natural uneven root-base height where the trunk meets the snow."""
    return 0.790 + 0.005 * math.sin(u * 95.0) + 0.004 * math.cos(u * 42.0)


# ---------------------------------------------------------------------
# Scene layer samplers
# ---------------------------------------------------------------------
def mountain_ridge_v(u: float) -> float:
    """Normalized vertical coordinate of the distant mountain ridge."""
    main_peak = 0.205 * math.exp(-((u - 0.415) / 0.235) ** 2)
    shoulder = 0.028 * math.exp(-((u - 0.19) / 0.13) ** 2)
    crags = 0.007 * math.sin(u * 23.0) + 0.0035 * math.sin(u * 53.0)
    return 0.345 - main_peak - shoulder + crags


def shore_v(u: float) -> float:
    """Normalized vertical coordinate of the foreground snowy lakeshore."""
    return LAKE_END + 0.0045 * math.sin(u * 11.0 + 0.4) + 0.0020 * math.sin(u * 27.0)


def sample_sky_and_mountain(gx: int, gy: int) -> Color:
    u = gx / COLS
    v = gy / ROWS

    col = mix(PALETTE.sky_top, PALETTE.sky_bottom, (v / SKY_END) ** 0.85)

    # Crisp afternoon sun and soft atmospheric glow
    aspect = HEIGHT / WIDTH
    sun_dist = math.hypot(u - SUN_U, (v - SUN_V) * aspect)
    halo = math.exp(-((sun_dist / 0.16) ** 2))
    corona = math.exp(-((sun_dist / 0.055) ** 2))
    col = mix(col, PALETTE.sun_halo, halo * 0.34)
    col = mix(col, PALETTE.sun_core, corona * 0.84)
    if sun_dist < 0.022:
        col = PALETTE.sun_core

    # Mountain silhouette behind the branches (sunlit left slope, cool right slope)
    ridge = mountain_ridge_v(u)
    if v > ridge:
        slope_light = smoothstep(0.56, 0.24, u)
        mountain_col = mix(PALETTE.mountain_shade, PALETTE.mountain_lit, slope_light)
        haze = smoothstep(ridge, SKY_END, v) * 0.25
        mountain_col = mix(mountain_col, PALETTE.sky_bottom, haze)
        col = mix(col, mountain_col, 0.82)

    # Far pine treeline with organic snow-frosted shoreline
    tree_h = (
        0.022
        + 0.008 * math.sin(gx * 0.31)
        + 0.006 * math.sin(gx * 0.77 + 1.1)
        + 0.004 * math.cos(gx * 1.37)
    )
    if v > SKY_END - tree_h:
        col = PALETTE.treeline
        bank_band = smoothstep(SKY_END - 0.012, SKY_END, v)
        frost_hash = math.sin(gx * 12.9898 + gy * 78.233) * 43758.5453
        frost_frac = frost_hash - math.floor(frost_hash)
        if bank_band > 0.20 and frost_frac > 0.62 - 0.28 * bank_band:
            col = mix(col, PALETTE.treeline_frost, bank_band * 0.80)

    return col


def sample_crystal_lake(gx: int, gy: int, shore: float) -> Color:
    u = gx / COLS
    v = gy / ROWS
    lake_pos = clamp((v - SKY_END) / max(1e-4, shore - SKY_END))

    # Crystal-clear alpine gradient: deep reflected blue -> clear mid teal -> shallow ice
    if lake_pos < 0.55:
        col = mix(PALETTE.lake_deep, PALETTE.lake_mid, smoothstep(0.05, 0.55, lake_pos))
    else:
        col = mix(PALETTE.lake_mid, PALETTE.lake_shallow, smoothstep(0.55, 1.0, lake_pos))

    # Subtle inverted reflection of the dark distant treeline near the far shore
    if lake_pos < 0.16:
        refl_strength = (1.0 - lake_pos / 0.16) * 0.55
        col = mix(col, PALETTE.treeline, refl_strength)

    # Subtle perspective water ripples (tighter far away, broader near the snowbank)
    depth_coord = (lake_pos ** 0.65) * 42.0
    wave = (
        0.60 * math.sin(depth_coord * 1.45 + math.sin(gx * 0.09) * 1.8)
        + 0.40 * math.sin(depth_coord * 2.65 - math.cos(gx * 0.16 + gy * 0.05) * 1.3)
    )
    if wave > 0.35:
        ripple_amt = smoothstep(0.35, 1.0, wave) * (0.20 + 0.18 * lake_pos)
        col = mix(col, (148, 198, 224), ripple_amt)

    # Afternoon sun-path shimmer across the crystal-clear lake
    sun_path_u = SUN_U + 0.050 * lake_pos
    sun_width = 0.045 + 0.110 * lake_pos
    sun_band = math.exp(-(((u - sun_path_u) / sun_width) ** 2))

    # Warm afternoon sheen in the sun corridor
    col = mix(col, PALETTE.lake_sun_glow, sun_band * (0.14 + 0.16 * (1.0 - lake_pos)))

    # Crisp sun-glint sparkles concentrated along wave crests in the sun path
    glint_hash = math.sin(gx * 12.9898 + gy * 78.233) * 43758.5453
    glint_frac = glint_hash - math.floor(glint_hash)
    glint_threshold = 0.9965 - 0.165 * sun_band * max(0.0, wave)
    if glint_frac > glint_threshold:
        intensity = smoothstep(glint_threshold, 1.0, glint_frac)
        glint_col = mix((198, 226, 244), PALETTE.lake_sparkle, clamp(0.45 + 0.55 * sun_band))
        col = mix(col, glint_col, 0.55 + 0.45 * intensity)

    # Translucent crystal-clear water edge meeting the snowbank
    if lake_pos > 0.945:
        edge_t = smoothstep(0.945, 1.0, lake_pos)
        col = mix(col, (206, 228, 244), edge_t * 0.72)

    return col


def sample_snowbank(gx: int, gy: int, shore: float) -> Color:
    u = gx / COLS
    v = gy / ROWS
    snow_pos = clamp((v - shore) / max(1e-4, 1.0 - shore))

    # Crisp pure-white snow with gentle afternoon light and cool foreground gradient
    col = mix(PALETTE.snow_bright, PALETTE.snow_mid, smoothstep(0.0, 0.55, snow_pos))
    col = mix(col, PALETTE.snow_bottom, smoothstep(0.50, 1.0, snow_pos) * 0.85)

    # Subtle sunlit warmth on the left-center snowbank
    sun_kiss = math.exp(-(((u - 0.34) / 0.25) ** 2 + ((snow_pos - 0.28) / 0.45) ** 2))
    col = mix(col, (255, 254, 249), sun_kiss * 0.40)

    # Soft cool shadow cast by the trunk on the right snowbank
    trunk_shadow = math.hypot((u - 0.83) / 0.085, (v - 0.798) / 0.032)
    if trunk_shadow < 1.0:
        col = mix(col, PALETTE.snow_shadow, (1.0 - trunk_shadow) * 0.42)

    # Very subtle crystalline snow texture
    fleck = math.sin(gx * 37.2 + gy * 91.5)
    if fleck > 0.96:
        col = mix(col, (214, 226, 242), 0.35)

    return col


def make_background() -> tuple[pygame.Surface, list[list[Color]]]:
    """Render and cache the static halftone scene and its per-cell color table."""
    surface = pygame.Surface((WIDTH, HEIGHT)).convert()
    bg_colors: list[list[Color]] = [[(0, 0, 0)] * COLS for _ in range(ROWS)]

    rng = random.Random(24)
    moss_strands: list[tuple[float, float, float, float]] = []
    for _ in range(18):
        mx = rng.uniform(5, COLS * 0.82)
        my = main_branch_bottom_gy(mx) - 0.3
        length = rng.uniform(7.0, 21.0)
        moss_strands.append((mx, my, length, rng.uniform(-0.6, 0.6)))

    for gy in range(ROWS):
        v = gy / ROWS
        for gx in range(COLS):
            u = gx / COLS

            if v < SKY_END:
                col = sample_sky_and_mountain(gx, gy)
            else:
                shore = shore_v(u)
                if v < shore:
                    col = sample_crystal_lake(gx, gy, shore)
                else:
                    col = sample_snowbank(gx, gy, shore)

            # Hanging moss anchored directly to the main branch underside with natural sway
            for mx, my, length, phase in moss_strands:
                if my < gy < my + length:
                    progress = (gy - my) / length
                    strand_x = mx + math.sin((gy - my) * 0.16 + phase) * (0.45 + 0.65 * progress)
                    if abs(gx - strand_x) < 0.50 - 0.12 * progress:
                        col = mix(col, PALETTE.moss, 0.90 - 0.30 * progress)

            # Branch network
            bcol = branch_color_at(gx, gy)
            if bcol is not None:
                col = bcol

            # Large tree trunk on the right with natural bark grain and root base
            trunk_edge = trunk_bounds_u(v)
            if u > trunk_edge and v < trunk_bottom_v(u):
                grain = math.sin(gx * 1.65 + math.sin(gy * 0.13) * 2.1)
                col = PALETTE.bark_dark if grain < 0.12 else PALETTE.bark_mid
                if u < trunk_edge + 0.011:
                    col = PALETTE.bark_rim

            bg_colors[gy][gx] = col
            draw_halftone_dot(surface, gx, gy, col)

    return surface, bg_colors


# ---------------------------------------------------------------------
# Dynamic halftone overlays (swing + falling snowflakes)
# ---------------------------------------------------------------------
def blend_grid_dot(
    surface: pygame.Surface,
    bg_colors: list[list[Color]],
    frame_dots: dict[tuple[int, int], Color],
    gx: int,
    gy: int,
    overlay_col: Color,
    alpha: float,
) -> None:
    """Blend an overlay color onto halftone cell (gx, gy), preserving grid harmony."""
    if not (0 <= gx < COLS and 0 <= gy < ROWS) or alpha <= 0.01:
        return
    base = frame_dots.get((gx, gy), bg_colors[gy][gx])
    blended = mix(base, overlay_col, alpha)
    frame_dots[(gx, gy)] = blended
    draw_halftone_dot(surface, gx, gy, blended)


def draw_swing(
    surface: pygame.Surface,
    bg_colors: list[list[Color]],
    frame_dots: dict[tuple[int, int], Color],
    time_seconds: float,
) -> None:
    """Draw the gently swinging rope swing and its snow shadow in halftone dots."""
    # Preserve the gentle pendulum motion from the original code
    angle = 0.035 * math.sin(time_seconds * 0.82)
    seat_gy = ROWS * SWING_SEAT_V

    anchor_xs = (COLS * SWING_LEFT_U, COLS * SWING_RIGHT_U)
    seat_ends: list[Point] = []

    for ax in anchor_xs:
        # Tuck top of rope slightly inside the branch underside so it never floats
        ay = main_branch_bottom_gy(ax) - 0.4
        rope_len = seat_gy - ay
        sx = ax + rope_len * math.sin(angle)
        sy = ay + rope_len * math.cos(angle)
        seat_ends.append((sx, sy))

        y_start = max(0, math.ceil(ay))
        y_end = min(ROWS - 1, math.floor(sy))
        for gy in range(y_start, y_end + 1):
            t = (gy - ay) / max(1e-4, sy - ay)
            rx = ax + (sx - ax) * t
            base_gx = math.floor(rx)
            for dx in (-1, 0, 1):
                gx = base_gx + dx
                dist = abs(rx - gx)
                if dist < 1.12:
                    weight = clamp((1.0 - dist / 1.12) * 1.10, 0.0, 0.96)
                    rope_col = PALETTE.rope_core if dist < 0.55 else PALETTE.rope_shade
                    blend_grid_dot(surface, bg_colors, frame_dots, gx, gy, rope_col, weight)

    (lx, ly), (rx, ry) = seat_ends
    seat_cx = 0.5 * (lx + rx)

    # Soft aligned shadow directly on the snow beneath the swing seat
    shadow_cy = ROWS * 0.772
    shadow_rx = 11.5
    shadow_ry = 2.6
    for gy in range(int(shadow_cy - shadow_ry), int(shadow_cy + shadow_ry) + 2):
        for gx in range(int(seat_cx - shadow_rx), int(seat_cx + shadow_rx) + 2):
            d = math.hypot((gx - seat_cx) / shadow_rx, (gy - shadow_cy) / shadow_ry)
            if d < 1.0:
                blend_grid_dot(
                    surface,
                    bg_colors,
                    frame_dots,
                    gx,
                    gy,
                    PALETTE.snow_shadow,
                    (1.0 - d) * 0.38,
                )

    # Snow-topped wooden seat aligned between the two rope ends
    x_min = max(0, math.floor(min(lx, rx)) - 2)
    x_max = min(COLS - 1, math.ceil(max(lx, rx)) + 2)
    seat_layers = (
        (-1, PALETTE.seat_snow, 0.96),
        (0, PALETTE.seat_wood, 0.94),
        (1, PALETTE.seat_under, 0.55),
    )
    for gx in range(x_min, x_max + 1):
        t = clamp((gx - lx) / max(1e-4, rx - lx))
        edge_fade = smoothstep(0.0, 1.0, 1.0 - max(0.0, abs(gx - seat_cx) - (rx - lx) * 0.5 - 0.3))
        if edge_fade <= 0.05:
            continue
        base_gy = round(ly + (ry - ly) * t)
        for gy_off, layer_col, layer_alpha in seat_layers:
            blend_grid_dot(
                surface,
                bg_colors,
                frame_dots,
                gx,
                base_gy + gy_off,
                layer_col,
                layer_alpha * edge_fade,
            )


def create_snowflakes(count: int = 25) -> list[dict[str, float | int]]:
    rng = random.Random()
    flakes: list[dict[str, float | int]] = []
    for _ in range(count):
        flakes.append(
            {
                "x": rng.uniform(0, WIDTH),
                "y": rng.uniform(0, HEIGHT),
                "speed": rng.uniform(24.0, 48.0),
                "size": rng.choice((1, 1, 2)),
                "phase": rng.uniform(0, math.tau),
                "drift": rng.uniform(5.0, 10.0),
            }
        )
    return flakes


def update_and_draw_snowflakes(
    surface: pygame.Surface,
    bg_colors: list[list[Color]],
    frame_dots: dict[tuple[int, int], Color],
    flakes: list[dict[str, float | int]],
    dt: float,
    elapsed: float,
    rng: random.Random,
) -> None:
    """Advance snowflakes with the original gentle drift and render onto the dot grid."""
    for flake in flakes:
        flake["y"] += flake["speed"] * dt
        flake["x"] += math.sin(elapsed * 0.7 + flake["phase"]) * flake["drift"] * dt

        if flake["y"] > HEIGHT + 4:
            flake["y"] = -4
            flake["x"] = rng.uniform(0, WIDTH)

        if flake["x"] < -4:
            flake["x"] = WIDTH + 4
        elif flake["x"] > WIDTH + 4:
            flake["x"] = -4

        gx_f = float(flake["x"]) / CELL - 0.5
        gy_f = float(flake["y"]) / CELL - 0.5
        radius = 0.85 if flake["size"] == 1 else 1.25

        gx0 = math.floor(gx_f)
        gy0 = math.floor(gy_f)
        for gy in range(gy0 - 1, gy0 + 2):
            for gx in range(gx0 - 1, gx0 + 2):
                dist = math.hypot(gx - gx_f, gy - gy_f)
                if dist < radius:
                    alpha = (1.0 - dist / radius) * 0.95
                    blend_grid_dot(surface, bg_colors, frame_dots, gx, gy, PALETTE.flake, alpha)


# ---------------------------------------------------------------------
# Window / main loop
# ---------------------------------------------------------------------
def fit_size(available_w: int, available_h: int) -> tuple[int, int]:
    """Largest scene size that fits while preserving the original aspect ratio."""
    scale = min(available_w / WIDTH, available_h / HEIGHT)
    return max(1, round(WIDTH * scale)), max(1, round(HEIGHT * scale))


def main() -> None:
    pygame.init()
    pygame.display.set_caption("Winter Lakeside Swing")

    display_info = pygame.display.Info()
    screen_w = display_info.current_w or 1440
    screen_h = display_info.current_h or 900
    initial_w, initial_h = fit_size(int(screen_w * 0.90), int(screen_h * 0.86))

    screen = pygame.display.set_mode((initial_w, initial_h), pygame.RESIZABLE | pygame.DOUBLEBUF)
    clock = pygame.time.Clock()

    scene = pygame.Surface((WIDTH, HEIGHT)).convert()
    background, bg_colors = make_background()

    rng = random.Random()
    flakes = create_snowflakes(25)

    elapsed = 0.0
    running = True
    fullscreen = False
    windowed_size = (initial_w, initial_h)

    while running:
        dt = min(clock.tick(FPS) / 1000.0, 0.04)
        elapsed += dt

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False

            elif event.type == pygame.VIDEORESIZE and not fullscreen:
                windowed_size = (max(320, event.w), max(320, event.h))

            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_F11:
                    fullscreen = not fullscreen
                    if fullscreen:
                        windowed_size = screen.get_size()
                        screen = pygame.display.set_mode(
                            (0, 0), pygame.FULLSCREEN | pygame.DOUBLEBUF
                        )
                    else:
                        screen = pygame.display.set_mode(
                            windowed_size, pygame.RESIZABLE | pygame.DOUBLEBUF
                        )

        scene.blit(background, (0, 0))
        frame_dots: dict[tuple[int, int], Color] = {}

        draw_swing(scene, bg_colors, frame_dots, elapsed)
        update_and_draw_snowflakes(scene, bg_colors, frame_dots, flakes, dt, elapsed, rng)

        win_w, win_h = screen.get_size()
        target_w, target_h = fit_size(win_w, win_h)
        scaled_scene = pygame.transform.smoothscale(scene, (target_w, target_h))

        screen.fill(PALETTE.letterbox)
        screen.blit(scaled_scene, ((win_w - target_w) // 2, (win_h - target_h) // 2))
        pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    main()
