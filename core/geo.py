"""
Turns latitude/longitude into x/y positions on the home page's hero map (an SVG).

The outline is a simplified, hand-traced shape of Bangladesh: it is decoration,
not a survey map. Positions of depots and emergencies come from the database.
"""
WIDTH, HEIGHT = 440, 600
LON_MIN, LON_MAX = 87.9, 92.9
LAT_MIN, LAT_MAX = 20.5, 26.8

OUTLINE = [
    (88.40, 26.63), (88.98, 26.24), (89.85, 26.38), (89.80, 25.95), (90.60, 25.18), (91.60, 25.15),
    (92.38, 25.00), (92.05, 24.40), (91.90, 24.15), (91.40, 24.10), (91.15, 23.60), (91.40, 23.05),
    (91.80, 23.10), (92.20, 23.70), (92.35, 23.25), (92.60, 22.00), (92.67, 21.30), (92.30, 20.75),
    (92.05, 21.20), (91.80, 22.30), (91.40, 22.80), (90.95, 22.55), (90.60, 22.30), (90.30, 21.85),
    (89.50, 21.90), (89.05, 21.65), (88.98, 22.20), (89.00, 22.90), (88.60, 23.30), (88.75, 24.20),
    (88.05, 24.60), (88.45, 25.20), (88.10, 25.80),
]


def project(lat, lon):
    x = (float(lon) - LON_MIN) / (LON_MAX - LON_MIN) * WIDTH
    y = (LAT_MAX - float(lat)) / (LAT_MAX - LAT_MIN) * HEIGHT
    return round(x, 1), round(y, 1)


def outline_path():
    points = [project(lat, lon) for lon, lat in OUTLINE]
    return "M" + " L".join(f"{x},{y}" for x, y in points) + " Z"


def hero_map(locations, events):
    """Positions for depots, emergencies and the supply routes between them."""
    sites = []
    by_id = {}
    for loc in locations:
        if not loc.has_coordinates:
            continue
        x, y = project(loc.latitude, loc.longitude)
        site = {"x": x, "y": y, "name": loc.name, "kind": loc.location_type}
        sites.append(site)
        by_id[loc.id] = site
    storms, routes = [], []
    for event in events:
        target = by_id.get(event.response_location_id)
        if event.has_coordinates:
            x, y = project(event.latitude, event.longitude)
            storms.append({"x": x, "y": y, "name": event.name, "type": event.event_type})
        if target is None:
            continue
        for site in sites:
            if site is target:
                continue
            # A gentle curve from each depot to the response site.
            mx, my = (site["x"] + target["x"]) / 2, (site["y"] + target["y"]) / 2
            dx, dy = target["x"] - site["x"], target["y"] - site["y"]
            cx, cy = mx - dy * 0.18, my + dx * 0.18
            routes.append(f"M{site['x']},{site['y']} Q{cx:.1f},{cy:.1f} {target['x']},{target['y']}")
    return {"width": WIDTH, "height": HEIGHT, "outline": outline_path(), "sites": sites, "storms": storms,
            "routes": routes}
