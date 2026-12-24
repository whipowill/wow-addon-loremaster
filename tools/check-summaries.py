#!/usr/bin/env python3
"""Check WillScarlet_LoreMaster/Summaries.lua against Data.lua: every instance has a summary with its three parts, and none is left over."""
import os, re, sys
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "WillScarlet_LoreMaster")
data = open(os.path.join(D, "Data.lua"), encoding="utf-8").read()
summ = open(os.path.join(D, "Summaries.lua"), encoding="utf-8").read()
inst = re.findall(r'^\{map=(\d+),name="([^"]*)".*?,exp=(\d+)', data, re.M)
parts, bad, used = {}, 0, set()
for key, body in re.findall(r'^\["?([\d-]+)"?\] = \{\n(.*?)"\},$', summ, re.S | re.M):
    if key in parts: print("twice:", key); bad += 1
    parts[key] = body
for mp, name, exp in inst:
    key = mp if mp in parts else mp + "-" + exp
    if key not in parts: print("no summary:", mp, name); bad += 1; continue
    used.add(key)
    for f in "hnc":
        if not re.search(r"^%s = \"" % f, parts[key], re.M): print("part missing:", name, f); bad += 1
for k in sorted(set(parts) - used): print("belongs to no instance:", k); bad += 1
zdata = open(os.path.join(D, "Zones.lua"), encoding="utf-8").read()
ztext = open(os.path.join(D, "ZoneSummaries.lua"), encoding="utf-8").read()
heads = [dict(re.findall(r'(\w+)=("[^"]*"|-?[\d.]+)', h)) for h in re.findall(r'^\{(?=[^{]*\bmap=)([^{]*)', zdata, re.M)]
zones = {int(h["id"]): h["name"].strip('"') for h in heads if int(h.get("id", -1)) > 0 and '"' in h.get("name", "")}
zones.pop(2159, None)   # Onyxia's Lair: listed under Dungeons
zparts = {int(k): b for k, b in re.findall(r'^\[(\d+)\] = \{\n(.*?)"\},$', ztext, re.S | re.M)}
for z, name in zones.items():
    if z not in zparts: print("no summary: zone", z, name); bad += 1
    else: bad += sum(not re.search(r"^%s = \"" % p, zparts[z], re.M) for p in "hnc")
for z in set(zparts) - set(zones): print("belongs to no zone:", z); bad += 1
print(len(zones), "zones,", len(zparts), "zone summaries")
print(len(inst), "instances,", len(parts), "summaries,", bad, "errors")
sys.exit(bool(bad))
