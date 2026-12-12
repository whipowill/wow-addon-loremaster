"""Where a spot inside an instance is on the client's own instance map (the world map you see inside a dungeon). Used by make-lore-master-data.py.
The numbers come from the game CLIENT (patch-M.mpq: DungeonMap.dbc), not from the server's stock DBC: the client has a map for every instance."""
import os, struct

DIR = os.environ.get("LM_CLIENT_DBC_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "client-dbc"))


def _load(name):
    d = open(os.path.join(DIR, name), "rb").read()
    magic, n, f, rs, ss = struct.unpack("<4sIIII", d[:20])
    assert magic == b"WDBC"
    return [struct.unpack_from("<%dI" % f, d, 20 + i * rs) for i in range(n)]


def _fl(v):
    return struct.unpack("<f", struct.pack("<I", v))[0]


FLOORS = {}   # instance map id -> [(floor, yMin, yMax, xMin, xMax)]
for r in _load("DungeonMap.dbc"):
    FLOORS.setdefault(r[1], []).append((r[2], _fl(r[3]), _fl(r[4]), _fl(r[5]), _fl(r[6])))


def place(mid, x, y):
    """-> (floor, x %, y %) on the instance map, or None. Screen right = decreasing world y, screen down = decreasing world x.
    A spot that lies on several floors' rectangles goes on the floor it is nearest the middle of."""
    best = None
    for floor, y0, y1, x0, x1 in FLOORS.get(mid, []):
        if not (y0 <= y <= y1 and x0 <= x <= x1):
            continue
        px, py = (y1 - y) / (y1 - y0), (x1 - x) / (x1 - x0)
        mid_d = max(abs(px - 0.5), abs(py - 0.5))
        if best is None or mid_d < best[0]:
            best = (mid_d, floor, px * 100, py * 100)
    return best[1:] if best else None
