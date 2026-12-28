#!/usr/bin/env python3
"""Puts every quest pin on the map of the zone it is really in. Run after make-lore-master-data.py and before make-needs-data.py:    python3 tools/fix-pins.py
The map rectangles of neighbours overlap (Ratchet lies in those of The Barrens and Durotar, Stormwind in that of Elwynn Forest), so the generator can pick the wrong one of the two.
The server's maps/ folder knows the area of every spot. The place itself stays the same, only the zone and the percentages change (pz / px / py: the giver, tz / tx / ty: the turn-in).
Changes Zones.lua, Data.lua and Chains.lua; running it again changes nothing. Reads LM_DBC_DIR (default ../dbc) and LM_MAPS_DIR (default maps/ beside it).
"""
import collections, os, re, struct
HERE = os.path.dirname(os.path.abspath(__file__))
ADDON = os.environ.get("LM_ADDON_DIR", os.path.join(HERE, "..", "WillScarlet_LoreMaster"))
DBC = os.environ.get("LM_DBC_DIR", os.path.join(HERE, "..", "dbc"))
MAPS = os.environ.get("LM_MAPS_DIR", os.path.join(DBC, "..", "maps"))
UNDERGROUND = {"Ironforge", "Undercity", "The Exodar"}      # they lie under another zone; the generator finds who is inside (people_in_cities)

def dbc(name):
    d = open(os.path.join(DBC, name), "rb").read()
    count, fields, size, _ = struct.unpack("<4I", d[4:20])
    text = d[20 + count * size:]
    return [struct.unpack_from("<%dI" % fields, d, 20 + i * size) for i in range(count)], lambda o: text[o:text.index(b"\0", o)].decode("utf8")

rows, text = dbc("AreaTable.dbc")
area = {r[0]: (text(r[11]), r[2]) for r in rows}
box = {}                                                     # zone name -> map, left, right (world y), top, bottom (world x)
for r in dbc("WorldMapArea.dbc")[0]:
    if r[2] in area and not area[r[2]][1] and r[1] in (0, 1, 530, 571):
        box[area[r[2]][0]] = (r[1],) + struct.unpack("<4f", struct.pack("<4I", *r[4:8]))
grids = {}

def zone_at(m, x, y):
    ix, iy = int(16 * (32 - x / 533.33333)), int(16 * (32 - y / 533.33333))
    key = (m, ix >> 4, iy >> 4)
    if key not in grids:
        grids[key], path = None, os.path.join(MAPS, "%03d%02d%02d.map" % key)
        if os.path.exists(path):
            d = open(path, "rb").read()
            off = struct.unpack_from("<I", d, 12)[0]
            if off:
                flags, whole = struct.unpack_from("<HH", d, off + 4)
                grids[key] = [whole] * 256 if flags & 1 else struct.unpack_from("<256H", d, off + 8)
    a = grids[key][(ix & 15) * 16 + (iy & 15)] if grids[key] else 0
    while a in area and area[a][1]:
        a = area[a][1]
    return area[a][0] if a in area else None

moved = collections.Counter()
PIN = r'pz="([^"]*)",px=([\d.]+),py=([\d.]+)'
# a dungeon keeps the zone it is known for (Uldaman: Badlands, though its door lies on the Loch Modan side), and so does who stands at its door
QUEST = re.compile(r"\{id=\d+,|\[\d+\]=")
doors = [(m[1], float(m[2]), float(m[3])) for l in open(os.path.join(ADDON, "Data.lua"), encoding="utf8") if not QUEST.match(l) for m in re.finditer(PIN, l)]

def better(zone, xp, yp):
    """-> the zone and percentages this pin should have, or None when it is fine"""
    if zone in UNDERGROUND or zone not in box or any(zone == d[0] and abs(xp - d[1]) + abs(yp - d[2]) < 2.5 for d in doors):
        return None
    m, left, right, top, bottom = box[zone]
    y, x = left - xp / 100 * (left - right), top - yp / 100 * (top - bottom)
    real = zone_at(m, x, y)
    if not real or real == zone or real not in box or box[real][0] != m:
        return None
    step = 25                                               # on a border the percentages are not exact enough to tell: leave it
    if any(zone_at(m, x + a, y + b) == zone for a, b in ((step, 0), (-step, 0), (0, step), (0, -step))):
        return None
    _, left, right, top, bottom = box[real]
    xp, yp = (left - y) / (left - right) * 100, (top - x) / (top - bottom) * 100
    if not (0 <= xp <= 100 and 0 <= yp <= 100):
        return None
    moved[(zone, real)] += 1
    return real, xp, yp

def fix(line):
    if not QUEST.match(line):
        return line
    for z, x, y, inside in (("pz", "px", "py", ",gw="), ("tz", "tx", "ty", ",tgw=")):
        found = re.search(r'%s="([^"]*)",%s=([\d.]+),%s=([\d.]+)' % (z, x, y), line)
        new = found and inside not in line and better(found[1], float(found[2]), float(found[3]))     # inside: the pin is the door of a dungeon
        if new:
            line = line[:found.start()] + '%s="%s",%s=%.1f,%s=%.1f' % (z, new[0], x, new[1], y, new[2]) + line[found.end():]
            if z == "pz":                                   # the same place in words (Chains.lua)
                line = line.replace('z="%s (%.0f, %.0f)"' % (found[1], float(found[2]), float(found[3])), 'z="%s (%.0f, %.0f)"' % new)
    return line

for name in ("Zones.lua", "Data.lua", "Chains.lua"):
    path = os.path.join(ADDON, name)
    old = open(path, encoding="utf8", newline="").read()
    new = "".join(fix(l) for l in old.splitlines(True))
    if new != old:
        open(path, "w", encoding="utf8", newline="").write(new)
print("%d pins moved" % sum(moved.values()))
for (a, b), n in moved.most_common():
    print("  %3d  %s -> %s" % (n, a, b))
