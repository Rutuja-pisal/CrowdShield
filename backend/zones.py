"""Normalized polygons for recorded video. Boundaries belong to the zone."""

import cv2
import numpy as np


def validate_zones(zones):
    if not isinstance(zones, list):
        raise ValueError("Zones must be a list.")
    names = set()
    for zone in zones:
        if not isinstance(zone, dict):
            raise ValueError("Invalid zone.")
        name = zone.get("name")
        if not isinstance(name, str) or not name.strip() or len(name) > 40 or not name.isprintable():
            raise ValueError("Give each zone a name of 1–40 printable characters.")
        zone["name"] = name = name.strip()
        if name.casefold() in names:
            raise ValueError("Zone names must be unique.")
        names.add(name.casefold())
        capacity = zone.get("capacity")
        if type(capacity) is not int or not 1 <= capacity <= 9007199254740991:
            raise ValueError("Zone capacity must be a positive whole number.")
        points = zone.get("points")
        if not isinstance(points, list) or len(points) < 3 or any(
            not isinstance(p, list) or len(p) != 2 or
            any(type(v) not in (int, float) or not 0 <= v <= 1 for v in p)
            for p in points
        ):
            raise ValueError("Draw at least three points within the video.")
        if not cv2.contourArea(np.asarray(points, np.float32)):
            raise ValueError(f"Redraw {name} to enclose an area.")


class Zone:
    def __init__(self, config, width, height):
        self.name = config["name"]
        self.capacity = config["capacity"]
        self.polygon = np.asarray(config["points"], np.float32) * np.array([width, height], np.float32)
        self.outline = np.minimum(np.rint(self.polygon), [width-1, height-1]).astype(np.int32)

    def measure(self, feet):
        count = sum(cv2.pointPolygonTest(self.polygon, point, False) >= 0 for point in feet)
        return dict(name=self.name, capacity=self.capacity, people_count=count,
                    occupancy_pct=round(100 * count / self.capacity, 2))

    def draw(self, frame, stats, occupied):
        color = (255, 215, 45)
        cv2.polylines(frame, [self.outline], True, color, 2, cv2.LINE_AA)
        h, w = frame.shape[:2]
        label = f"{self.name}  {stats['people_count']}/{self.capacity}  {stats['occupancy_pct']:g}%"
        scale = min(.62, max(.42, w / 1800))
        width = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)[0][0]
        scale *= min(1, (w-10) / max(1, width))
        x = max(0, min(int(self.outline[:, 0].min()), w-width-10))
        y = min(int(self.outline[:, 1].min()), h-26)
        for offset in range(0, h, 26):
            top = (y + offset) % max(1, h-25)
            if all(x > b or x+width+10 < a or top > d or top+25 < c for a,b,c,d in occupied):
                y = top
                break
        occupied.append((x, x+width+10, y, y+25))
        cv2.rectangle(frame, (x, y), (x+width+10, y+25), (25, 25, 25), -1)
        cv2.putText(frame, label, (x+5, y+18), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv2.LINE_AA)
