"""The vehicle as a wireframe 3D model, and the camera that looks at it (no widgets: view3d.py draws it).

Coordinates are the vehicle's own, as in its settings: meters, NED (x forward, y right, z down). Every part is a set of
line segments in a simple shape for its kind, placed where its settings put it: a link at its origin, a sensor or an
actuator at its origin from its link, a joint as a line from its parent link to its child link.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

Vec = tuple[float, float, float]
Segment = tuple[Vec, Vec]
Key = tuple[str, int]  # (section, index): which block of the design a part draws

UP: Vec = (0.0, 0.0, -1.0)  # NED: up is -z
START_YAW, START_ELEVATION = 0.0, 20.0  # in front of the drone, looking back at it slightly down (Chase camera, turned)
TURN_DEG_PER_PX = 0.4
ZOOM_STEP, MIN_DISTANCE_M, MAX_DISTANCE_M = 0.85, 0.15, 50.0
FOCAL_SHARE = 1.1  # the focal length as a share of the view's height (about a 50 degree field of view)
NEAR_M = 0.01


# ------------------------------------------------------------------------------------------------ vectors
def _add(a: Vec, b: Vec) -> Vec:
    return a[0] + b[0], a[1] + b[1], a[2] + b[2]


def _sub(a: Vec, b: Vec) -> Vec:
    return a[0] - b[0], a[1] - b[1], a[2] - b[2]


def _dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vec, b: Vec) -> Vec:
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def _unit(a: Vec) -> Vec:
    n = math.sqrt(_dot(a, a)) or 1.0
    return a[0] / n, a[1] / n, a[2] / n


def _rotate(p: Vec, rpy_deg: Vec) -> Vec:
    """`p` turned by roll (about x), then pitch (about y), then yaw (about z), in degrees."""
    r, pi, y = (math.radians(a) for a in rpy_deg)
    x0, y0, z0 = p
    y1, z1 = y0 * math.cos(r) - z0 * math.sin(r), y0 * math.sin(r) + z0 * math.cos(r)
    x2, z2 = x0 * math.cos(pi) + z1 * math.sin(pi), -x0 * math.sin(pi) + z1 * math.cos(pi)
    x3, y3 = x2 * math.cos(y) - y1 * math.sin(y), x2 * math.sin(y) + y1 * math.cos(y)
    return x3, y3, z2


def vec3(text: object) -> Vec:
    """A vector written "x y z" in the settings; (0, 0, 0) for anything else."""
    try:
        x, y, z = (float(v) for v in str(text).split())
        return x, y, z
    except (TypeError, ValueError):
        return 0.0, 0.0, 0.0


# ------------------------------------------------------------------------------------------------ shapes
def box(sx: float, sy: float, sz: float, center: Vec = (0.0, 0.0, 0.0)) -> list[Segment]:
    hx, hy, hz = sx / 2, sy / 2, sz / 2
    corners = [_add(center, (x, y, z)) for x in (-hx, hx) for y in (-hy, hy) for z in (-hz, hz)]
    return [(corners[a], corners[b]) for a in range(8) for b in range(a + 1, 8) if bin(a ^ b).count("1") == 1]


def circle(radius: float, plane: str = "xy", center: Vec = (0.0, 0.0, 0.0), sides: int = 16,
           arc_deg: float = 360.0) -> list[Segment]:
    """A circle (or an arc) in the plane "xy", "xz" or "yz", around `center`."""
    i, j = ("xyz".index(plane[0]), "xyz".index(plane[1]))

    def at(step: int) -> Vec:
        a = math.radians(arc_deg * step / sides)
        p = [0.0, 0.0, 0.0]
        p[i], p[j] = radius * math.cos(a), radius * math.sin(a)
        return _add(center, (p[0], p[1], p[2]))

    return [(at(k), at(k + 1)) for k in range(sides)]


def cylinder(radius: float, length: float, sides: int = 12) -> list[Segment]:
    """Along z, centered."""
    top = circle(radius, "xy", (0.0, 0.0, -length / 2), sides)
    bottom = circle(radius, "xy", (0.0, 0.0, length / 2), sides)
    return top + bottom + [(t[0], b[0]) for t, b in list(zip(top, bottom))[::sides // 4]]


def _ring(points: list[Vec]) -> list[Segment]:
    """The closed outline through these points."""
    return [(points[k], points[(k + 1) % len(points)]) for k in range(len(points))]


def _camera() -> list[Segment]:
    """A body with a lens barrel pointing forward."""
    front, tip, r = 0.025, 0.05, 0.017
    near, far = circle(r, "yz", (front, 0.0, 0.0), 10), circle(r, "yz", (tip, 0.0, 0.0), 10)
    return box(0.05, 0.06, 0.045) + near + far + [(a[0], b[0]) for a, b in list(zip(near, far))[::3]]


def _imu() -> list[Segment]:
    """A flat chip with pins along two sides."""
    pins = [((x, side * 0.02, 0.0), (x, side * 0.03, 0.0)) for x in (-0.012, 0.0, 0.012) for side in (-1, 1)]
    return box(0.04, 0.04, 0.008) + pins


def _lidar() -> list[Segment]:
    """A spinning puck sending beams around."""
    beams = [((0.035 * math.cos(a), 0.035 * math.sin(a), 0.0), (0.075 * math.cos(a), 0.075 * math.sin(a), 0.0))
             for a in (math.radians(d) for d in range(0, 360, 60))]
    return cylinder(0.035, 0.05) + circle(0.035, "xy", sides=12) + beams


def _distance() -> list[Segment]:
    """A small box sending a narrow beam forward."""
    return box(0.02, 0.025, 0.02) + [((0.01, 0.0, 0.0), (0.15, dy, dz)) for dy, dz in ((0.0, 0.0), (0.02, 0.0),
                                                                                       (-0.02, 0.0), (0.0, 0.02))]


def _gps() -> list[Segment]:
    """A flat puck under an antenna dome."""
    top = -0.006
    return (cylinder(0.03, 0.012) + _flip_z(circle(0.02, "xz", sides=8, arc_deg=180.0), top)
            + _flip_z(circle(0.02, "yz", sides=8, arc_deg=180.0), top))


def _flip_z(segments: list[Segment], lift: float) -> list[Segment]:
    """These segments turned upside down (an arc that bulges up, NED: -z) and raised to `lift`."""
    return [((a[0], a[1], lift - abs(a[2])), (b[0], b[1], lift - abs(b[2]))) for a, b in segments]


def _barometer() -> list[Segment]:
    """A round gauge facing forward, with its needle."""
    face = circle(0.025, "yz", sides=14)
    return face + [((0.0, 0.0, 0.0), (0.0, 0.015, -0.012))] + box(0.012, 0.012, 0.012, (-0.012, 0.0, 0.0))


def _magnetometer() -> list[Segment]:
    """A compass: a ring and its needle pointing north."""
    tip, tail, side = (0.03, 0.0, 0.0), (-0.03, 0.0, 0.0), 0.008
    return circle(0.03, "xy") + _ring([tip, (0.0, side, 0.0), tail, (0.0, -side, 0.0)]) + [((0.0, -side, 0.0),
                                                                                         (0.0, side, 0.0))]


def _airspeed() -> list[Segment]:
    """A pitot tube: a mast down, then a tube pointing forward."""
    low = (0.0, 0.0, 0.035)
    return [((0.0, 0.0, 0.0), low), (low, (0.08, 0.0, 0.035))] + circle(0.008, "yz", (0.08, 0.0, 0.035), 8)


def _radar() -> list[Segment]:
    """A dish with its feed."""
    rim = circle(0.04, "yz", (0.02, 0.0, 0.0), 12)
    back = (-0.02, 0.0, 0.0)
    return rim + [(back, rim[k][0]) for k in range(0, 12, 3)] + [(back, (0.05, 0.0, 0.0))]


def _battery() -> list[Segment]:
    """A pack with two terminals and a plus sign on top."""
    top = -0.015
    plus = [((0.03, -0.01, top), (0.03, 0.01, top)), ((0.02, 0.0, top), (0.04, 0.0, top))]
    return (box(0.12, 0.05, 0.03) + box(0.012, 0.012, 0.008, (-0.04, -0.012, top - 0.004))
            + box(0.012, 0.012, 0.008, (-0.04, 0.012, top - 0.004)) + plus)


def _rotor() -> list[Segment]:
    """A motor with two propeller blades, in the disk they sweep."""
    r, w = 0.11, 0.014

    def blade(sign: float) -> list[Segment]:
        return _ring([(0.0, 0.0, -0.012), (sign * 0.05, sign * w, -0.012), (sign * r, 0.0, -0.012),
                      (sign * 0.05, -sign * w, -0.012)])

    return circle(r, "xy", sides=20) + cylinder(0.015, 0.024, 8) + blade(1.0) + blade(-1.0)


def _control_surface() -> list[Segment]:
    """A wing section with its hinged flap."""
    wing = _ring([(0.04, -0.08, 0.0), (0.04, 0.08, 0.0), (-0.02, 0.08, 0.0), (-0.02, -0.08, 0.0)])
    flap = _ring([(-0.02, -0.06, 0.0), (-0.02, 0.06, 0.0), (-0.05, 0.06, 0.008), (-0.05, -0.06, 0.008)])
    return wing + flap


def _tilt() -> list[Segment]:
    """An arc with arrows at both ends: it turns something through an angle."""
    arc = circle(0.04, "xz", sides=8, arc_deg=180.0)
    ends = [(0.04, 0.0, 0.0), (-0.04, 0.0, 0.0)]
    return arc + [(e, (e[0] + dx, 0.0, dz)) for e in ends for dx, dz in ((0.012, 0.012), (-0.012, 0.012))]


def _wheel() -> list[Segment]:
    """A tire with a hub and spokes."""
    left, right = circle(0.06, "xz", (0.0, -0.015, 0.0)), circle(0.06, "xz", (0.0, 0.015, 0.0))
    spokes = [((0.0, 0.0, 0.0), (0.055 * math.cos(a), 0.0, 0.055 * math.sin(a)))
              for a in (math.radians(d) for d in range(0, 360, 72))]
    return left + right + [(a[0], b[0]) for a, b in list(zip(left, right))[::4]] + circle(0.012, "xz") + spokes


def _gimbal() -> list[Segment]:
    """Two crossed rings holding a small camera."""
    return circle(0.045, "xy") + circle(0.035, "xz") + box(0.02, 0.025, 0.02) + [((0.01, 0.0, 0.0), (0.025, 0.0, 0.0))]


def _steering() -> list[Segment]:
    """A steering wheel: an input to an Unreal vehicle."""
    spokes = [((0.0, 0.0, 0.0), (0.0, 0.03 * math.cos(a), 0.03 * math.sin(a)))
              for a in (math.radians(d) for d in (90, 210, 330))]
    return circle(0.03, "yz", sides=14) + circle(0.008, "yz", sides=6) + spokes


SHAPES = {  # (section, type) -> the part's shape around its origin
    ("sensors", "camera"): _camera,
    ("sensors", "imu"): _imu,
    ("sensors", "lidar"): _lidar,
    ("sensors", "distance-sensor"): _distance,
    ("sensors", "gps"): _gps,
    ("sensors", "barometer"): _barometer,
    ("sensors", "magnetometer"): _magnetometer,
    ("sensors", "airspeed"): _airspeed,
    ("sensors", "radar"): _radar,
    ("sensors", "battery"): _battery,
    ("actuators", "rotor"): _rotor,
    ("actuators", "lift-drag-control-surface"): _control_surface,
    ("actuators", "tilt"): _tilt,
    ("actuators", "wheel"): _wheel,
    ("actuators", "gimbal"): _gimbal,
    ("actuators", "unreal-vehicle"): _steering,
}
FAMILIES = {  # (section, type) -> the family it is colored as (view3d.part_color); links and joints are "frame"
    ("sensors", "camera"): "camera",
    ("sensors", "lidar"): "ranging", ("sensors", "radar"): "ranging", ("sensors", "distance-sensor"): "ranging",
    ("sensors", "imu"): "navigation", ("sensors", "gps"): "navigation", ("sensors", "barometer"): "navigation",
    ("sensors", "magnetometer"): "navigation", ("sensors", "airspeed"): "navigation",
    ("sensors", "battery"): "power",
    ("actuators", "rotor"): "rotor",
}


def family(section: str, kind: str) -> str:
    """Which family of parts this kind belongs to (its color): the other actuators are "moving"."""
    if section in ("links", "joints"):
        return "frame"
    return FAMILIES.get((section, kind), "moving" if section == "actuators" else "navigation")
LINK_MARK = 0.02  # the size of the cross that marks a link with no shape of its own


def shape(section: str, kind: str) -> list[Segment]:
    """The shape of a kind of part around its origin (a small cube for one that has no shape of its own)."""
    make = SHAPES.get((section, kind))
    return make() if make else box(0.02, 0.02, 0.02)


def link_shape(link: dict) -> list[Segment]:
    """A link's box or cylinder, from its physics shape; a small cross when it has none."""
    inertial = link.get("inertial") if isinstance(link.get("inertial"), dict) else {}
    for part in (inertial.get("aerodynamics"), inertial.get("inertia"), link.get("aerodynamics")):
        geometry = part.get("geometry") if isinstance(part, dict) else None
        if isinstance(geometry, dict) and isinstance(geometry.get("box"), dict):
            return box(*(max(v, 0.005) for v in vec3(geometry["box"].get("size"))))
        if isinstance(geometry, dict) and isinstance(geometry.get("cylinder"), dict):
            cyl = geometry["cylinder"]
            try:
                return cylinder(float(cyl.get("radius", 0.05)), float(cyl.get("length", 0.01)))
            except (TypeError, ValueError):
                break
    m = LINK_MARK
    return [((-m, 0.0, 0.0), (m, 0.0, 0.0)), ((0.0, -m, 0.0), (0.0, m, 0.0)), ((0.0, 0.0, -m), (0.0, 0.0, m))]


def _origin(item: dict, *keys: str) -> tuple[Vec, Vec]:
    """(position, rotation in degrees) of the first of these origins the item has: item["origin"] for "", else
    item[key]["origin"]."""
    for key in keys:
        holder = item if key == "" else item.get(key)
        origin = holder.get("origin") if isinstance(holder, dict) else None
        if isinstance(origin, dict):
            return vec3(origin.get("xyz")), vec3(origin.get("rpy-deg"))
    return (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)


def _placed(segments: list[Segment], position: Vec, rotation: Vec) -> list[Segment]:
    return [(_add(_rotate(a, rotation), position), _add(_rotate(b, rotation), position)) for a, b in segments]


@dataclass
class Part:
    key: Key
    segments: list[Segment]
    family: str = "frame"
    enabled: bool = True


def parts(doc: dict) -> list[Part]:
    """Every part of a vehicle design document as segments in the vehicle's coordinates."""
    found: list[Part] = []
    where: dict[str, Vec] = {}  # each link's position, by name
    for index, link in enumerate(doc.get("links", []) if isinstance(doc.get("links"), list) else []):
        if not isinstance(link, dict):
            continue
        position, rotation = _origin(link, "visual", "inertial")
        where[str(link.get("name", ""))] = position
        found.append(Part(("links", index), _placed(link_shape(link), position, rotation)))
    for index, joint in enumerate(doc.get("joints", []) if isinstance(doc.get("joints"), list) else []):
        if isinstance(joint, dict) and joint.get("parent-link") in where and joint.get("child-link") in where:
            found.append(Part(("joints", index), [(where[joint["parent-link"]], where[joint["child-link"]])]))
    for section in ("sensors", "actuators"):
        items = doc.get(section) if isinstance(doc.get(section), list) else []
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            position, rotation = _origin(item, "")
            base = where.get(str(item.get("parent-link", "")), (0.0, 0.0, 0.0))
            segments = _placed(shape(section, str(item.get("type", ""))), _add(base, position), rotation)
            kind = str(item.get("type", ""))
            found.append(Part((section, index), segments, family(section, kind), item.get("enabled") is not False))
    return found


# ------------------------------------------------------------------------------------------------ the camera
@dataclass
class Camera:
    """Orbits `target`: `yaw` is where it stands around the vehicle (0: in front), `elevation` how far above the
    vehicle's level, `distance` how far away (meters)."""
    target: Vec = (0.0, 0.0, 0.0)
    yaw: float = START_YAW
    elevation: float = START_ELEVATION
    distance: float = 1.0

    def fit(self, all_parts: list[Part]) -> None:
        """Look at the middle of the vehicle's body (its links and actuators; all its parts when it has none of those),
        from far enough to see it all. A sensor far from the body (a chase camera) is seen by zooming out."""
        body = [part for part in all_parts if part.key[0] in ("links", "actuators")] or all_parts
        points = [p for part in body for segment in part.segments for p in segment]
        if not points:
            self.target, self.distance = (0.0, 0.0, 0.0), 1.0
            return
        low = [min(p[i] for p in points) for i in range(3)]
        high = [max(p[i] for p in points) for i in range(3)]
        self.target = tuple((a + b) / 2 for a, b in zip(low, high))  # type: ignore[assignment]
        radius = math.dist(low, high) / 2
        self.distance = min(max(radius * 2.4, MIN_DISTANCE_M * 2), MAX_DISTANCE_M)

    def turn(self, dx_px: float, dy_px: float) -> None:
        """Dragging: sideways turns around the vehicle, up and down goes over or under it."""
        self.yaw = (self.yaw + dx_px * TURN_DEG_PER_PX) % 360
        self.elevation = max(-89.0, min(89.0, self.elevation + dy_px * TURN_DEG_PER_PX))

    def zoom(self, notches: int) -> None:
        """The scroll wheel: each notch up comes closer."""
        self.distance = max(MIN_DISTANCE_M, min(MAX_DISTANCE_M, self.distance * ZOOM_STEP ** notches))

    @property
    def position(self) -> Vec:
        yaw, el = math.radians(self.yaw), math.radians(self.elevation)
        offset = (math.cos(el) * math.cos(yaw), math.cos(el) * math.sin(yaw), -math.sin(el))
        return _add(self.target, tuple(self.distance * v for v in offset))  # type: ignore[arg-type]

    def project(self, point: Vec, width: int, height: int) -> tuple[float, float] | None:
        """Where `point` is on a view `width` x `height` pixels; None behind the camera."""
        eye = self.position
        forward = _unit(_sub(self.target, eye))
        right = _unit(_cross(forward, UP))
        up = _cross(right, forward)
        v = _sub(point, eye)
        depth = _dot(v, forward)
        if depth < NEAR_M:
            return None
        focal = FOCAL_SHARE * height
        return width / 2 + focal * _dot(v, right) / depth, height / 2 - focal * _dot(v, up) / depth


def _distance_to_segment(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    ax, ay = b[0] - a[0], b[1] - a[1]
    length = ax * ax + ay * ay
    t = 0.0 if length == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * ax + (p[1] - a[1]) * ay) / length))
    return math.dist(p, (a[0] + t * ax, a[1] + t * ay))


def pick(all_parts: list[Part], camera: Camera, width: int, height: int, x: float, y: float,
         reach_px: float) -> Key | None:
    """The part whose lines pass nearest to the point (x, y) of the view, within `reach_px`; None when none does."""
    best: tuple[float, Key] | None = None
    for part in all_parts:
        for a, b in part.segments:
            pa, pb = camera.project(a, width, height), camera.project(b, width, height)
            if pa is None or pb is None:
                continue
            d = _distance_to_segment((x, y), pa, pb)
            if d <= reach_px and (best is None or d < best[0]):
                best = (d, part.key)
    return best[1] if best else None


def icon(section: str, kind: str, size: float) -> list[tuple[float, float, float, float]]:
    """A part's shape as flat lines (x1, y1, x2, y2) fitted in a `size` square: the minimalist icon of its tile."""
    if section == "links":
        segments = box(0.06, 0.04, 0.02)
    elif section == "joints":
        segments = box(0.02, 0.02, 0.02, (-0.03, 0.0, 0.0)) + box(0.02, 0.02, 0.02, (0.03, 0.0, 0.0)) + [
            ((-0.02, 0.0, 0.0), (0.02, 0.0, 0.0))]
    else:
        segments = shape(section, kind)
    camera = Camera(yaw=35.0, elevation=25.0)
    camera.fit([Part((section, 0), segments)])
    flat = [(camera.project(a, 1000, 1000), camera.project(b, 1000, 1000)) for a, b in segments]
    flat = [(a, b) for a, b in flat if a is not None and b is not None]
    xs = [v for a, b in flat for v in (a[0], b[0])]
    ys = [v for a, b in flat for v in (a[1], b[1])]
    span = max(max(xs) - min(xs), max(ys) - min(ys)) or 1.0
    scale, mx, my = size * 0.9 / span, (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    return [(size / 2 + (a[0] - mx) * scale, size / 2 + (a[1] - my) * scale,
             size / 2 + (b[0] - mx) * scale, size / 2 + (b[1] - my) * scale) for a, b in flat]
