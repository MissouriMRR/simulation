"""Where each panel of the window is: the layout as data, with no widgets, so all of it is tested without a window.

The window has four areas. Left and right run the full height; center and bottom share the middle column. Each area
shows its panels as tabs, one of them active. A closed panel remembers the area it was in, so reopening puts it back.
Every function returns a new `Layout` and leaves the one it was given as it was.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field

AREAS = ("left", "center", "right", "bottom")
FORMAT = 1  # the version written in the layout file; another version is not read
MAX_SHARE = 0.4  # a side area never starts wider (or the bottom taller) than this share of the screen


@dataclass(frozen=True)
class PanelSpec:
    """A panel: its id, its tab's title, and the area it starts in."""
    id: str
    title: str
    area: str


@dataclass
class AreaState:
    """An area's tabs in order, the active one, and its size across the split (a width for left and right, a height
    for bottom; center takes what is left)."""
    panels: list[str] = field(default_factory=list)
    active: str | None = None
    size: int = 0


@dataclass
class Layout:
    areas: dict[str, AreaState]
    closed: dict[str, str] = field(default_factory=dict)  # a closed panel -> the area it was in
    geometry: str = ""     # the window's normal (not maximized) size and position, "WxH+X+Y"; "" lets the window choose
    zoomed: bool = False   # the window was maximized

    def area_of(self, panel: str) -> str | None:
        """The area showing `panel`; None when it is closed."""
        return next((name for name, area in self.areas.items() if panel in area.panels), None)


def default_sizes(scale: float) -> dict[str, int]:
    """The areas' starting sizes in pixels, grown with the screen's scaling."""
    return {"left": round(360 * scale), "center": 0, "right": round(220 * scale), "bottom": round(230 * scale)}


def default_layout(specs: list[PanelSpec], scale: float = 1.0, active: dict[str, str] | None = None) -> Layout:
    """Every panel in its starting area, in the order of `specs`; `active` picks the active tab of an area (else the
    first)."""
    sizes = default_sizes(scale)
    areas = {name: AreaState(size=sizes[name]) for name in AREAS}
    for spec in specs:
        areas[spec.area].panels.append(spec.id)
    for name, area in areas.items():
        wanted = (active or {}).get(name)
        area.active = wanted if wanted in area.panels else (area.panels[0] if area.panels else None)
    return Layout(areas)


def _fix_active(area: AreaState, fallback_index: int = 0) -> None:
    """After a tab left: the active tab is still one of the area's, the neighbor of the one that left if need be."""
    if area.active not in area.panels:
        area.active = area.panels[min(fallback_index, len(area.panels) - 1)] if area.panels else None


def _take_out(layout: Layout, panel: str) -> str | None:
    """Remove `panel` from its area (the layout given is changed); returns that area."""
    where = layout.area_of(panel)
    if where is not None:
        area = layout.areas[where]
        index = area.panels.index(panel)
        area.panels.remove(panel)
        _fix_active(area, max(index - 1, 0) if index == len(area.panels) else index)
    return where


def move(layout: Layout, panel: str, area: str, index: int | None = None) -> Layout:
    """`panel` as a tab of `area` at `index` (the end when None), and active there. A closed panel is opened."""
    if area not in AREAS:
        raise ValueError(f"no area {area!r}")
    new = copy.deepcopy(layout)
    old_area = new.area_of(panel)
    old_index = new.areas[old_area].panels.index(panel) if old_area else None
    if index is None:
        index = len(new.areas[area].panels)
    if old_area == area and old_index is not None and old_index < index:
        index -= 1  # the tab itself was before the place it is dropped at
    _take_out(new, panel)
    new.closed.pop(panel, None)
    target = new.areas[area]
    target.panels.insert(min(max(index, 0), len(target.panels)), panel)
    target.active = panel
    return new


def activate(layout: Layout, panel: str) -> Layout:
    """`panel` becomes the active tab of its area (nothing changes for a closed panel)."""
    new = copy.deepcopy(layout)
    where = new.area_of(panel)
    if where is not None:
        new.areas[where].active = panel
    return new


def close(layout: Layout, panel: str) -> Layout:
    """`panel` closed; it remembers its area. Its neighbor becomes the active tab there."""
    new = copy.deepcopy(layout)
    where = _take_out(new, panel)
    if where is not None:
        new.closed[panel] = where
    return new


def reopen(layout: Layout, panel: str, specs: list[PanelSpec]) -> Layout:
    """A closed panel back as the last tab of the area it was closed in (its starting area if that is unknown), and
    active. An open panel is only made active."""
    if layout.area_of(panel) is not None:
        return activate(layout, panel)
    return move(layout, panel, layout.closed.get(panel) or next(s.area for s in specs if s.id == panel))


def is_showing(layout: Layout, panel: str) -> bool:
    """Is `panel` the active tab of its area (so it is on screen)?"""
    where = layout.area_of(panel)
    return where is not None and layout.areas[where].active == panel


def reconcile(layout: Layout, specs: list[PanelSpec], scale: float = 1.0, room: tuple[int, int] | None = None) -> Layout:
    """A layout from an older or edited file made to fit the panels there are now: unknown and repeated ids are
    dropped, a panel that is nowhere goes to its starting area, a bad active tab or size is fixed. With `room` (the
    screen's usable width and height), a side area is never more than MAX_SHARE of it."""
    known = {s.id for s in specs}
    new = copy.deepcopy(layout)
    sizes = default_sizes(scale)
    seen: set[str] = set()
    for name in AREAS:
        area = new.areas.setdefault(name, AreaState(size=sizes[name]))
        kept = []
        for panel in area.panels:
            if panel in known and panel not in seen:
                kept.append(panel)
                seen.add(panel)
        area.panels = kept
        _fix_active(area)
        if area.size <= 0 and name != "center":
            area.size = sizes[name]
        if room and name != "center":
            area.size = min(area.size, int(room[1 if name == "bottom" else 0] * MAX_SHARE))
    for extra in [name for name in new.areas if name not in AREAS]:
        del new.areas[extra]
    new.closed = {p: a for p, a in new.closed.items() if p in known and p not in seen and a in AREAS}
    for spec in specs:
        if spec.id not in seen and spec.id not in new.closed:
            new.areas[spec.area].panels.append(spec.id)
            _fix_active(new.areas[spec.area])
    return new


# ------------------------------------------------------------------------------------------------ to and from JSON
def to_json(layout: Layout) -> dict:
    return {
        "version": FORMAT,
        "geometry": layout.geometry,
        "zoomed": layout.zoomed,
        "areas": {name: {"panels": list(a.panels), "active": a.active, "size": a.size} for name, a in layout.areas.items()},
        "closed": dict(layout.closed),
    }


def from_json(data: object) -> Layout:
    """The layout a file holds. Raises ValueError when it is another version or not shaped like a layout."""
    if not isinstance(data, dict) or data.get("version") != FORMAT:
        raise ValueError("not a layout of this version")
    areas_in, closed = data.get("areas"), data.get("closed", {})
    geometry, zoomed = data.get("geometry", ""), data.get("zoomed", False)
    if not isinstance(areas_in, dict) or not isinstance(closed, dict) or not isinstance(geometry, str) \
            or not isinstance(zoomed, bool):
        raise ValueError("not shaped like a layout")
    areas = {}
    for name, area in areas_in.items():
        panels, active, size = (area.get("panels"), area.get("active"), area.get("size", 0)) if isinstance(area, dict) \
            else (None, None, None)
        if not isinstance(panels, list) or not all(isinstance(p, str) for p in panels) \
                or not (active is None or isinstance(active, str)) or not isinstance(size, int) or isinstance(size, bool):
            raise ValueError(f"area {name!r} is not shaped like an area")
        areas[str(name)] = AreaState(list(panels), active, size)
    if not all(isinstance(k, str) and isinstance(v, str) for k, v in closed.items()):
        raise ValueError("closed panels are not shaped like a layout's")
    return Layout(areas, dict(closed), geometry, zoomed)
