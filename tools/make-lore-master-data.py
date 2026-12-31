#!/usr/bin/env python3
"""Generates the data files of the Lore Master addon (Data.lua, Zones.lua, Chains.lua and the map images in WillScarlet_LoreMaster/): every dungeon and raid with its
bosses, their loot (normal / heroic / 25 player) and quests, the quests of every zone, and the quest chains.

    python3 tools/make-lore-master-data.py

Everything comes from an AzerothCore server's own data, so the journal shows what that server really does: its quest_template / quest_template_addon, loot and spawn tables
(a local MySQL database, read only) and the client DBC files. Settings are environment variables:

    LM_MYSQL_USER, LM_MYSQL_PASSWORD, LM_MYSQL_HOST, LM_MYSQL_DB   the world database (default acore / acore / 127.0.0.1 / acore_world)
    LM_DBC_DIR       the folder with the server's extracted DBC files (Map.dbc, AreaTable.dbc, ...)        default: ./dbc next to this folder
    LM_EQ_DIR        a folder holding the EveryQuest addon (the stock quest list)                          default: ./sources next to this folder
    LM_ATLAS_DIR     a folder holding the Atlas, AtlasQuest and AtlasLoot addons                           default: ./sources next to this folder
    LM_CLIENT_DBC_DIR  the game CLIENT's extracted DBC files (DungeonMap.dbc: the maps inside instances)      default: ./client-dbc next to this folder
    LM_ADDON_DIR     where the data is written                                                             default: ../WillScarlet_LoreMaster

Loot is what the SERVER's creature_loot_template says (references expanded, group chances worked out).
"""
import glob, os, re, shutil, struct, subprocess, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lm_names import short_name, short_zone
import lm_instance_map

HERE = os.path.dirname(os.path.abspath(__file__))
DBC = os.environ.get("LM_DBC_DIR", os.path.join(HERE, "..", "dbc"))
ADDON_DIR = os.environ.get("LM_ADDON_DIR", os.path.join(HERE, "..", "WillScarlet_LoreMaster"))
OUT = os.path.join(ADDON_DIR, "Data.lua")
OUT_ZONES = os.path.join(ADDON_DIR, "Zones.lua")

TBC_MAPS = {269, 585, 532, 534, 540, 542, 543, 544, 545, 546, 547, 548, 550, 552, 553, 554, 555, 556, 557, 558, 560, 564, 565, 568, 580}
WOTLK_MIN = 574


# encounters that are several creatures under one name
ALIASES = {
    "The Four Horsemen": ["Thane Korth'azz", "Lady Blaumeux", "Sir Zeliek", "Highlord Mograine"],
    "Twin Emperors": ["Emperor Vek'lor", "Emperor Vek'nilash"],
    "Eredar Twins": ["Lady Sacrolash", "Grand Warlock Alythess"],
    "Silithid Royalty": ["Lord Kri", "Vem", "Princess Yauj"],
    "Val'kyr Twins": ["Fjola Lightbane", "Eydis Darkbane"],
    "Northrend Beasts": ["Gormok the Impaler", "Acidmaw", "Dreadscale", "Icehowl"],
}


# typical character level of each instance (what the journal lists and sorts by); edit here if one is off
LEVELS = {
    # classic dungeons
    389: 15, 36: 19, 43: 18, 33: 22, 48: 24, 34: 24, 90: 28, 47: 30, 189: 36, 129: 40, 70: 40, 209: 46, 349: 48, 109: 52, 230: 55, 229: 60, 289: 60, 329: 60, 429: 58,
    # classic raids (Onyxia and Naxxramas were rescaled to 80 in 3.x)
    309: 60, 409: 60, 469: 60, 509: 60, 531: 60, 249: 80, 533: 80,
    # burning crusade dungeons
    543: 60, 542: 61, 547: 62, 546: 63, 557: 64, 558: 65, 560: 66, 556: 67, 555: 70, 540: 70, 545: 70, 553: 70, 554: 69, 552: 70, 269: 70, 585: 70,
    # burning crusade raids
    532: 70, 565: 70, 544: 70, 548: 70, 550: 70, 534: 70, 564: 70, 568: 70, 580: 70,
    # wrath dungeons
    574: 70, 576: 71, 601: 72, 619: 73, 600: 74, 608: 75, 604: 76, 599: 77, 602: 79, 575: 79, 578: 79, 595: 79, 650: 80, 632: 80, 658: 80, 668: 80,
    # wrath raids
    615: 80, 616: 80, 624: 80, 603: 80, 649: 80, 631: 80, 724: 80,
}
# progression order inside one level (dungeons first, then raids, each from easiest to the final one); anything not listed sorts last by name
ORDER = [
    389, 36, 43, 33, 48, 34, 90, 47, 189, 129, 70, 209, 349, 109, 230, 229, 289, 329, 429,
    309, 509, 409, 469, 531,
    543, 542, 547, 546, 557, 558, 560, 556, 554, 555, 540, 545, 553, 552, 269, 585,
    532, 565, 544, 548, 550, 534, 564, 568, 580,
    574, 576, 601, 619, 600, 608, 604, 599, 602, 575, 578, 595, 650, 632, 658, 668,
    533, 615, 616, 624, 603, 649, 249, 631, 724,
]
WRATH_RAIDS_OF_OLD = {533, 249}   # Naxxramas and Onyxia: the level 80 versions are listed with the Wrath content


def expansion(map_id):
    if map_id in WRATH_RAIDS_OF_OLD:
        return 3
    if map_id in TBC_MAPS:
        return 2
    return 3 if map_id >= WOTLK_MIN else 1


def sql(query):
    r = subprocess.run(["mysql", "-u" + os.environ.get("LM_MYSQL_USER", "acore"), "-p" + os.environ.get("LM_MYSQL_PASSWORD", "acore"), "-h" + os.environ.get("LM_MYSQL_HOST", "127.0.0.1"), os.environ.get("LM_MYSQL_DB", "acore_world"), "-N", "-B", "-e", query], capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr)
    return [line.split("\t") for line in r.stdout.splitlines()]


_EQ = None


def everyquest():
    """-> {quest id: zone id} of the stock 3.3.5 quests, read from the EveryQuest addon (LM_EQ_DIR). {} when it is not there.
    EveryQuest is the authority for WHICH quests the Zones tab lists and which zone they are in; AtlasQuest is the authority for the dungeon quests."""
    global _EQ
    if _EQ is not None:
        return _EQ
    _EQ = {}
    for fn in glob.glob(os.path.join(EQ, "EveryQuest_*", "*.lua")):
        zone = None
        for line in open(fn, encoding="utf-8-sig", errors="replace"):
            mz = re.match(r"\s*\[(-?\d+)\]\s*=\s*\{\s*$", line)
            if mz:
                zone = int(mz.group(1))
                continue
            mi = re.search(r'\["id"\]\s*=\s*(\d+)', line)
            if mi and zone is not None:
                _EQ.setdefault(int(mi.group(1)), zone)
    if not _EQ:
        print("WARNING: no EveryQuest data under %s: the zone lists fall back to the server database alone" % EQ)
    return _EQ


_DEAD = None


def dead_quests():
    """quest ids nothing can start AND nothing can take in: no creature / object / item starts them, no script offers them (smart_scripts OFFER_QUEST, a QUEST_START
    spell), no earlier quest leads to them (PrevQuestID / NextQuestID / RewardNextQuest, followed along the chain), and no NPC or object takes them in. They cannot be
    done on this server (the leftover "Revered Among the Cenarion Expedition" quests, "Warrior Training", ...), so the journal leaves them out.
    A quest that has a turn-in but no giver stays: the game may start it some other way (area trigger, script) and the turn-in is worth showing."""
    global _DEAD
    if _DEAD is not None:
        return _DEAD
    ints = lambda q: {int(r[0]) for r in sql(q) if r and r[0].isdigit()}
    roots = ints("SELECT quest FROM creature_queststarter") | ints("SELECT quest FROM gameobject_queststarter") | ints("SELECT startquest FROM item_template WHERE startquest > 0") \
        | ints("SELECT action_param1 FROM smart_scripts WHERE action_type = 7 AND action_param1 > 0")
    for k in (1, 2, 3):
        roots |= ints("SELECT EffectMiscValue_%d FROM spell_dbc WHERE Effect_%d = 150 AND EffectMiscValue_%d > 0" % (k, k, k))
    parents = defaultdict(set)
    for q_, p_ in prev_pairs():
        parents[int(q_)].add(int(p_))
    for q_, n_ in sql("SELECT ID, NextQuestID FROM quest_template_addon WHERE NextQuestID > 0"):
        parents[int(n_)].add(int(q_))
    for q_, n_ in sql("SELECT ID, RewardNextQuest FROM quest_template WHERE RewardNextQuest > 0"):
        parents[int(n_)].add(int(q_))
    ok, changed = set(roots), True
    while changed:
        changed = False
        for q_, ps in parents.items():
            if q_ not in ok and any(p_ in ok for p_ in ps):
                ok.add(q_)
                changed = True
    ends = ints("SELECT quest FROM creature_questender") | ints("SELECT quest FROM gameobject_questender")
    _DEAD = {int(r[0]) for r in sql("SELECT ID FROM quest_template")} - ok - ends
    # ...unless the STOCK 3.3.5 quest list says the quest exists: EveryQuest (LM_EQ_DIR) lists the quests of the real game. AzerothCore may
    # simply lack the giver (a script, a flight, an event starts it), so such a quest stays in the journal. Only quests that neither the data nor the stock list know are hidden.
    stock = set()
    for fn in glob.glob(os.path.join(EQ, "EveryQuest_*", "*.lua")):
        stock |= {int(x) for x in re.findall(r'\["id"\]\s*=\s*(\d+)', open(fn, encoding="utf-8-sig", errors="replace").read())}
    if not stock:
        print("WARNING: no EveryQuest data under %s: quests with no giver are hidden WITHOUT checking the stock list" % EQ)
    _DEAD -= stock
    print("quests no giver / turn-in anywhere and not in the stock EveryQuest list (hidden): %d" % len(_DEAD))
    return _DEAD


NEVER_NOTE = "Nobody on this server gives this quest or takes it in."
_NEVER = None
def never_offered():
    """quest ids nobody gives AND nobody takes in on this server (no NPC, object, item, event, spell or smart script), whatever the stock list or its giver list says.
    The Zones tab marks them Unobtainable: no pin on the world map, not counted (Fiora Longears 1132: the stock list says Wiley the Black, who has nothing for you).
    Quests that complete by themselves (QuestType 0) need no turn-in and are left alone. A C++ script that gives a quest is not seen here: check a new one by hand."""
    global _NEVER
    if _NEVER is None:
        ints = lambda q: {int(r[0]) for r in sql(q) if r and r[0].isdigit()}
        used = ints("SELECT startquest FROM item_template WHERE startquest > 0") | ints("SELECT action_param1 FROM smart_scripts WHERE action_type IN (6, 7, 15, 26)")
        for tab in ("creature_queststarter", "gameobject_queststarter", "creature_questender", "gameobject_questender", "game_event_creature_quest", "game_event_gameobject_quest"):
            used |= ints("SELECT quest FROM %s" % tab)
        for k in (1, 2, 3):
            used |= ints("SELECT EffectMiscValue_%d FROM spell_dbc WHERE Effect_%d = 150 AND EffectMiscValue_%d > 0" % (k, k, k))
        _NEVER = ints("SELECT ID FROM quest_template WHERE QuestType <> 0") - used
    return _NEVER


def dbc(name):
    d = open(os.path.join(DBC, name), "rb").read()
    magic, n, f, rs, ss = struct.unpack("<4sIIII", d[:20])
    assert magic == b"WDBC"
    rows, strs = d[20:20 + n * rs], d[20 + n * rs:]

    def s(off):
        return strs[off:strs.index(b"\0", off)].decode("utf8", "replace")
    return [struct.unpack_from("<%dI" % f, rows, i * rs) for i in range(n)], s


# "Learn to Ride in ...": no giver, started by an item (Riding Training Pamphlet) that comes in the mail. Not listed
# quest sorts (QuestSort.dbc, negative in quest_template) of the professions: those quests are listed under the skill's name, for characters that have it
TRADE_SORTS = {-24: "Herbalism", -101: "Fishing", -121: "Blacksmithing", -181: "Alchemy", -182: "Leatherworking", -201: "Engineering",
               -264: "Tailoring", -304: "Cooking", -324: "First Aid", -371: "Inscription", -373: "Jewelcrafting"}
# quest sorts of the classes: those quests are listed under "Class Quests", only for characters of that class (the class mask is the game's class bit)
CLASS_SORTS = {-61: ("Warlock", 256), -81: ("Warrior", 1), -82: ("Shaman", 64), -141: ("Paladin", 2), -161: ("Mage", 128), -162: ("Rogue", 8),
               -261: ("Hunter", 4), -262: ("Priest", 16), -263: ("Druid", 1024), -372: ("Death Knight", 32)}
# seasonal / event quests: listed under "Seasons", one entry per event, for every character. Quest sorts that hold holiday quests (QuestSort.dbc), and the
# event a quest belongs to comes from game_event_seasonal_questrelation / game_event_creature_quest / game_event_gameobject_quest
# battleground quests (QuestSortID is the battleground's own zone id): listed under "Battlegrounds", one entry per battleground, for every character; the number
# is the order they are listed in (the order the battlegrounds opened)
BG_SORTS = {2597: ("Alterac Valley", 1), 3277: ("Warsong Gulch", 2), 3358: ("Arathi Basin", 3), 3820: ("Eye of the Storm", 4), 4384: ("Strand of the Ancients", 5),
            4710: ("Isle of Conquest", 6), 4197: ("Wintergrasp", 7)}
SEASON_SORTS = {-22: "", -41: "Day of the Dead", -284: "Children's Week", -364: "Darkmoon Faire", -366: "Lunar Festival", -369: "Midsummer Fire Festival",
                -370: "Brewfest", -374: "Noblegarden", -375: "Pilgrim's Bounty", -376: "Love is in the Air"}
# when each holiday runs (Holidays.dbc: start + duration in hours; the moving ones follow the real calendar) and the order they are listed in: the calendar year, Darkmoon Faire first
SEASON_DATES = {
    "Darkmoon Faire": (1, "First week of every month"),
    "Lunar Festival": (2, "Late Jan - mid Feb (Lunar New Year, 3 weeks)"),
    "Love is in the Air": (3, "Feb 6 - Feb 20"),
    "Noblegarden": (4, "A week after Easter (Mar / Apr)"),
    "Children's Week": (5, "May 1 - May 8 (about)"),
    "Midsummer Fire": (6, "Jun 21 - Jul 5"),
    "Brewfest": (7, "Sep 20 - Oct 6"),
    "Harvest Festival": (8, "A week in late September"),
    "Hallow's End": (9, "Oct 18 - Nov 1"),
    "Day of the Dead": (10, "Nov 1 - Nov 2"),
    "Pilgrim's Bounty": (11, "The week of US Thanksgiving (about Nov 22 - 28)"),
    "Winter Veil": (12, "Dec 15 - Jan 2"),
}
SKIP_QUESTS = {550, 7863, 7864, 7865, 7866, 7867, 7868, 8260, 8261, 8262, 8263, 8264, 8265}   # quests Lore Master does not list at all: the Sun's Reach progression event (added below) and 550 "Battle of Hillsbrad" (deprecated in `disables`, replaced by 14351)
# dead copies: nothing on the server starts them, no other quest needs them, and a quest of the same name with a known giver is listed next to them
SKIP_QUESTS |= {781, 3638, 11790, 12479, 12586, 12881, 13052, 13173, 13417, 13429, 13524, 13825, 13826, 14436, 14437, 14438, 14439, 14440}
# flagged repeatable in the database (their item drops again), so the repeatable filter would hide them, but they are a step of a normal chain:
# Morrowgrain Research -> The Mystery of Morrowgrain, Recover the Key! -> Return to Primal Torntusk, The Monogrammed Sash -> The Captain's Cutlass
REPEATABLE_STEPS = {3785, 7846, 8552}
def prev_pairs(where="PrevQuestID > 0"):
    """(quest, PrevQuestID as stored) of quest_template_addon"""
    return [(int(q_), int(p_)) for q_, p_ in sql("SELECT ID, PrevQuestID FROM quest_template_addon WHERE " + where)]
# the nine "Welcome!" quests started by a Gift Voucher item: the core (Player.cpp, "Collector's Edition starter gift voucher") hands the voucher out only at character creation to accounts with the Collector's Edition flag, nothing else gives it: not obtainable in normal play, so not listed
COLLECTORS_VOUCHER_QUESTS = {5805, 5841, 5842, 5843, 5844, 5847, 8547, 9278, 12781}
SEASON_ZONES = {}   # filled by season_quests(): synthetic zone id (-1000 and below) -> event name


def season_name(desc):
    d = re.sub(r"^(Sun's Reach Reclamation).*", r"\1", desc)
    d = re.sub(r"^(Scourge Invasion).*", r"\1", d)
    d = re.sub(r"^(Ahn'Qiraj War Effort).*", r"\1", d)
    d = re.sub(r":.*$", "", d)
    return {"New Year's Eve": "Winter Veil"}.get(d, d)


def season_quests():
    """-> {quest id: synthetic zone id}; also fills SEASON_ZONES"""
    desc = {int(r[0]): r[1] for r in sql("SELECT eventEntry, description FROM game_event")}
    byq = {}
    for r in sql("SELECT ID, QuestSortID FROM quest_template WHERE QuestSortID IN (%s)" % ",".join(str(k) for k in SEASON_SORTS)):
        byq[int(r[0])] = SEASON_SORTS[int(r[1])] or "Other seasonal"
    for tbl, col in (("game_event_seasonal_questrelation", "questId"), ("game_event_creature_quest", "quest"), ("game_event_gameobject_quest", "quest")):
        for e_, q_ in sql("SELECT eventEntry, %s FROM %s" % (col, tbl)):
            if int(e_) in desc:
                if desc[int(e_)].startswith("Sun's Reach"):
                    SKIP_QUESTS.add(int(q_))
                    byq.pop(int(q_), None)
                    continue
                byq[int(q_)] = season_name(desc[int(e_)])
    rename = {"Sun's Reach Reclamation": "Sun's Reach", "Midsummer Fire Festival": "Midsummer Fire"}   # shorter names for the list
    byq = {q: rename.get(n, n) for q, n in byq.items()}
    names = sorted(set(byq.values()))
    SEASON_ZONES.clear()
    SEASON_ZONES.update({-1000 - i: n for i, n in enumerate(names)})
    ids = {n: z for z, n in SEASON_ZONES.items()}
    return {q: ids[n] for q, n in byq.items()}


# the level 60 versions of Naxxramas (40 players, mod-vanilla-naxxramas: creature entries 3510xx) and Onyxia's Lair (the 60 loot table 54003) get their own
# entries next to the 80 ones. Loot comes straight from the server's loot tables (AtlasLoot has no list for the 60 versions). (boss name, [creature entries], gameobject loot entry or 0)
CLASSIC_RAIDS = {
    533: ("Naxxramas", 2, [("Anub'Rekhan", [351009], 0), ("Grand Widow Faerlina", [351007], 0), ("Maexxna", [351006], 0), ("Noth the Plaguebringer", [351008], 0),
        ("Heigan the Unclean", [351005], 0), ("Loatheb", [351020], 0), ("Instructor Razuvious", [351036], 0), ("Gothik the Harvester", [351035], 0),
        ("The Four Horsemen", [351037, 351038, 351039, 351040], 361000), ("Patchwerk", [351028], 0), ("Grobbulus", [351003], 0), ("Gluth", [351004], 0),
        ("Thaddius", [351000, 351001, 351002], 0), ("Sapphiron", [351018], 0), ("Kel'Thuzad", [351019], 0)]),
    249: ("Onyxia's Lair", -1, [("Onyxia", [10184], 0)]),
}
# bosses with their own loot that DungeonEncounter.dbc leaves out, because it counts two bosses fought together as one: map -> [(boss name, listed before this one)]
EXTRA_BOSSES = {
    189: [("Scarlet Commander Mograine", "High Inquisitor Whitemane")],
}
# quests the server data can not describe on its own (no giver, a reward of a removed event): giver text, objective and a note, by hand; "un": True marks the quest "Unobtainable" in the addon
# (kind, entry) -> (filed zone name it must NOT be pinned on,): Fallen Hero of the Horde (7572) stands in Swamp of Sorrows, his quests are filed under Blasted Lands
GIVER_NOT_IN_FILED_ZONE = {("c", 7572): ("Blasted Lands",)}
QUEST_BY_HAND = {
    8742: {"note": "Anachronos only offers this once you have handed in all three: The Wrath of Neptulon, Nefarius's Corruption and The Champion Returns. You also need at least Neutral with the Brood of Nozdormu."},
    8733: {"zone": "Swamp of Sorrows", "inst": (109, -662.11, 3.83), "g": "Malfurion Stormrage",
           "obj": "Go down to the Shade of Eranikus in the Sunken Temple; Malfurion Stormrage appears and gives you the quest",
           "note": "Must have finished The Charge of the Dragonflights. Malfurion is summoned in the southern hallway off the main circle in the Sunken Temple."},
    6821: {"un": True, "note": "After patch 3.0.8 you can no longer start this questline. Duke Hydraxis only offers it once both Poisoned Water and Stormers and Rumblers are done, and nothing on this server gives Poisoned Water. If you already have the quest, you can still complete it. Pyroguard Emberseer is in Blackrock Spire."},   # marked Unobtainable by the owner
    # marked Unobtainable by the owner (their notes in the instance lists say the quest can no longer be started)
    6804: {"un": True, "note": "Nothing on this server gives this quest: Duke Hydraxis only turns it in. Eye of the Emberseer needs it."},
    6822: {"un": True}, 6824: {"un": True}, 9257: {"un": True}, 7507: {"un": True}, 7509: {"un": True},
    12480: {"un": True, "note": "Nobody on this server gives this quest or takes it in. You can go to Northrend without it."},
    12616: {"un": True}, 7490: {"un": True}, 7495: {"un": True},
    3512: {"note": "This quest ends abruptly. Its text suggests the story goes on, but it does not."},
    3374: {"pos": (0, -10717.5, -2536.47, "Swamp of Sorrows"), "g": "Itharius (14, 72)", "note": "Must have Chained Essence of Eranikus in inventory."},
    8575: {"pos": (1, 2622.22, -5977.93), "g": "Azuregos"},   # starts from an item: pin the world boss that drops it
    8743: {"un": True, "pos": (1, -8069.05, 1641.72), "g": "The Scarab Gong",
           "obj": "Ring the Scarab Gong in Silithus with The Scepter of the Shifting Sands",
           "note": "In the original game this was only obtainable during the opening of the Gates of Ahn'Qiraj (the war effort and the Anachronos battle at the gates), a one time event that ended in patch 3.2.0. It is not obtainable in the normal game."},
}
RIDING_PAMPHLET_RACES = {14079: 1, 14083: 4, 14084: 64, 14085: 8, 14082: 1024, 14086: 2, 14087: 32, 14088: 128, 14089: 16, 14081: 512}   # human, dwarf, gnome, night elf, draenei, orc, tauren, troll, undead, blood elf


def lua(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "").replace("\n", "\\n") + '"'


_OBJ = {}
def objectives(qid, fallback=""):
    """The quest's real objectives, as the game's quest window shows them: one line per requirement (Kill N <creature>, Use <object>,
    Collect N <item>); for a quest without any (go and talk to X ...) the objective text, whole and not cut. Empty string when the database has nothing; then `fallback` is returned."""
    if not _OBJ:
        names_c = {int(r[0]): r[1] for r in sql("SELECT entry, name FROM creature_template")}
        names_g = {int(r[0]): r[1] for r in sql("SELECT entry, name FROM gameobject_template")}
        names_i = {int(r[0]): r[1] for r in sql("SELECT entry, name FROM item_template")}
        cols = ("ID, REPLACE(REPLACE(LogDescription, CHAR(10), ' '), CHAR(13), ' '), "
                + ", ".join("RequiredNpcOrGo%d, RequiredNpcOrGoCount%d, ObjectiveText%d" % (i, i, i) for i in range(1, 5)) + ", "
                + ", ".join("RequiredItemId%d, RequiredItemCount%d" % (i, i) for i in range(1, 7)))
        for r in sql("SELECT " + cols + " FROM quest_template"):
            lines = []
            for i in range(4):
                e, n, txt = int(r[2 + i * 3]), int(r[3 + i * 3]), r[4 + i * 3]
                if not e:
                    continue
                name = names_c.get(e, "creature %d" % e) if e > 0 else names_g.get(-e, "object %d" % -e)
                what = txt or name
                if e > 0:
                    lines.append("Kill %s%s" % ("%d " % n if n > 1 else "", what) if not txt else "%s%s" % (what, " (%d)" % n if n > 1 else ""))
                else:
                    lines.append("Use %s%s" % (what, " (%d)" % n if n > 1 else ""))
            for i in range(6):
                it, n = int(r[14 + i * 2]), int(r[15 + i * 2])
                if it:
                    lines.append("Collect %s%s" % ("%d " % n if n > 1 else "", names_i.get(it, "item %d" % it)))
            _OBJ[int(r[0])] = "\n".join(lines or ([r[1].strip()] if r[1].strip() else []))   # the requirements when there are any, else the objective text
    return _OBJ.get(int(qid), "") or fallback


EQ = os.environ.get("LM_EQ_DIR", os.path.join(HERE, "..", "sources"))   # a copy of EveryQuest (a list of the stock quests; read only)
ATLAS = os.environ.get("LM_ATLAS_DIR", os.path.join(HERE, "..", "sources"))   # a copy of the Atlas addons (read only)
COLORS = {"YELLOW", "WHITE", "RED", "BLUE", "GREEN", "ORANGE", "GREY", "LBLUE", "ORNG", "PURP", "GOLD", "BLUE2", "LIGHTBLUE", "ORANGE2"}

# AtlasQuest instance caption -> map id (several wings share one map)
AQ_MAPS = {
    "Deadmines": 36, "Wailing Caverns": 43, "Ragefire Chasm": 389, "Uldaman": 70, "Blackrock Depths": 230, "Blackwing Lair": 469,
    "Blackfathom Deeps": 48, "Blackrock Spire (Lower)": 229, "Blackrock Spire (Upper)": 229, "Dire Maul (East)": 429, "Dire Maul (North)": 429,
    "Dire Maul (West)": 429, "Maraudon": 349, "Molten Core": 409, "Onyxias Lair": 249, "Razorfen Downs": 129, "Razorfen Kraul": 47,
    "SM: Library": 189, "SM: Armory": 189, "SM: Cathedral": 189, "SM: Graveyard": 189, "Scholomance": 289, "Shadowfang Keep": 33, "Stratholme": 329,
    "Ruins of Ahn'Qiraj": 509, "The Stockade": 34, "The Sunken Temple": 109, "Temple of Ahn'Qiraj": 531, "Zul'Farrak": 209, "Zul'Gurub": 309,
    "Gnomeregan": 90, "HFC: Ramparts": 543, "HFC: The Blood Furnace": 542, "HFC: Shattered Halls": 540, "HFC: Magtheridon's Lair": 544,
    "CR: The Slave Pens": 547, "CR: The Steamvault": 545, "CR: The Underbog": 546, "Auch: Auchenai Crypts": 558, "Auch: Mana Tombs": 557,
    "Auch: Sethekk Halls": 556, "Auch: Shadow Labyrinth": 555, "CR: Serpentshrine Cavern": 548, "CoT: Black Morass": 269, "CoT: Mount Hyjal": 534,
    "CoT: Old Hillsbrad": 560, "Gruul's Lair": 565, "Karazhan": 532, "TK: The Arcatraz": 552, "TK: The Botanica": 553, "TK: The Mechanar": 554,
    "TK: The Eye": 550, "Black Temple": 564, "Zul'Aman": 568, "Magisters' Terrace": 585, "Sunwell Plateau": 580, "CoT: Stratholme Past": 595,
    "Utgarde Keep": 574, "Utgarde Pinnacle": 575, "The Nexus: The Nexus": 576, "The Nexus: The Oculus": 578, "The Nexus: The Eye of Eternity": 616,
    "Azjol-Nerub": 601, "Ahn'kahet: The Old Kingdom": 619, "Ulduar: Halls of Stone": 599, "Ulduar: Halls of Lightning": 602,
    "The Obsidian Sanctum": 615, "Drak'Tharon Keep": 600, "Gundrak": 604, "The Violet Hold": 608, "Naxxramas": 533, "Vault of Archavon": 624,
    "Ulduar": 603, "Trial of the Champion": 650, "Trial of the Crusader": 649, "Forge of Souls": 632, "Pit of Saron": 658,
}


def lua_str(rhs):
    """the text of a Lua string expression like  \"a\"..YELLOW.."b"  (color constants dropped); returns (text, identifier) - identifier when the value is a bare name"""
    out, i, ident = [], 0, None
    rhs = rhs.strip()
    if rhs and (rhs[0].isalpha() or rhs[0] == "_") and '"' not in rhs and ".." not in rhs:
        return None, rhs.rstrip(";").strip()
    while i < len(rhs):
        c = rhs[i]
        if c == '"':
            j = i + 1
            buf = []
            while j < len(rhs) and rhs[j] != '"':
                if rhs[j] == "\\" and j + 1 < len(rhs):
                    nxt = rhs[j + 1]
                    buf.append({"n": "\n", '"': '"', "\\": "\\"}.get(nxt, nxt))
                    j += 2
                else:
                    buf.append(rhs[j]); j += 1
            out.append("".join(buf)); i = j + 1
        elif rhs.startswith("--", i):
            break
        elif c.isalpha() or c == "_":
            j = i
            while j < len(rhs) and (rhs[j].isalnum() or rhs[j] == "_"):
                j += 1
            i = j
        else:
            i += 1
    return "".join(out), None


def parse_lua_vars(path):
    env = {}
    for line in open(path, encoding="utf8", errors="replace"):
        if "=" not in line or line.startswith("--") or line.startswith("\t"):
            continue
        key, _, rhs = line.partition("=")
        key = key.strip()
        if not key.replace("_", "").isalnum():
            continue
        env[key] = rhs.strip()
    return env


def atlas_quests():
    """-> {map id: [quest dict]} from AtlasQuest (localization.en, QuestIDs, Items); Alliance (faction 1) and Horde (faction 2); the same quest for both = faction 0"""
    base = os.path.join(ATLAS, "AtlasQuest")
    loc = parse_lua_vars(os.path.join(base, "localization.en.lua"))
    ids = parse_lua_vars(os.path.join(base, "AtlasQuest_QuestIDs.lua"))
    items = parse_lua_vars(os.path.join(base, "AtlasQuest_Items.lua"))
    cache = {}

    def val(env, key, depth=0):
        if key in cache and env is loc:
            return cache[key]
        raw = env.get(key)
        if raw is None:
            return None
        text, ident = lua_str(raw)
        if ident is not None and depth < 6:
            return val(env, ident, depth + 1)
        text = (text or "").strip()
        return text
    out = defaultdict(list)
    insts = sorted({int(m.group(1)) for k in loc for m in [re_match(r"^Inst(\d+)Caption$", k)] if m})
    for n in insts:
        cap = val(loc, "Inst%dCaption" % n)
        mid = AQ_MAPS.get(cap)
        if not mid:
            continue
        q = 1
        while True:
            a_title = val(loc, "Inst%dQuest%d" % (n, q))
            h_title = val(loc, "Inst%dQuest%d_HORDE" % (n, q))
            if not a_title and not h_title:
                if q > 40:
                    break
                q += 1
                if q > 80:
                    break
                continue
            built = {}
            for fac, suffix in ((1, ""), (2, "_HORDE")):
                title = val(loc, "Inst%dQuest%d%s" % (n, q, suffix))
                if not title:
                    continue
                if title.lower().startswith("no quest") or title == "None":
                    continue
                title = re_sub(r"^\d+\.\s*", "", title)
                qid = val(ids, "Inst%dQuest%d%s_QuestID" % (n, q, suffix))
                if not qid and suffix:
                    qid = val(ids, "Inst%dQuest%d_QuestID" % (n, q))
                rewards = []
                for k in range(1, 9):
                    r = val(items, "Inst%dQuest%dID%d%s" % (n, q, k, suffix))
                    if r and r.isdigit():
                        rewards.append(int(r))
                level = val(loc, "Inst%dQuest%d%s_Level" % (n, q, suffix)) or ""
                attain = val(loc, "Inst%dQuest%d%s_Attain" % (n, q, suffix)) or ""
                built[fac] = {"id": int(qid) if qid and qid.isdigit() else 0, "title": title,
                              "level": int(level) if level.isdigit() else 0, "attain": int(attain) if attain.isdigit() else 0,
                              "loc": val(loc, "Inst%dQuest%d%s_Location" % (n, q, suffix)) or "",
                              "aim": val(loc, "Inst%dQuest%d%s_Aim" % (n, q, suffix)) or "",
                              "note": val(loc, "Inst%dQuest%d%s_Note" % (n, q, suffix)) or "",
                              "pre": val(loc, "Inst%dQuest%d%s_Prequest" % (n, q, suffix)) or "",
                              "fol": val(loc, "Inst%dQuest%d%s_Folgequest" % (n, q, suffix)) or "",
                              "rewards": rewards, "cap": cap}
            if 1 in built and 2 in built and built[1]["id"] and built[1]["id"] == built[2]["id"]:
                built[1]["faction"] = 0
                out[mid].append(built[1])
            else:
                for fac, d in built.items():
                    d["faction"] = fac
                    out[mid].append(d)
            q += 1
            if q > 80:
                break
    return out


def re_match(p, s):
    import re
    return re.match(p, s)


def re_sub(p, r, s):
    import re
    return re.sub(p, r, s)


def atlasloot_tables():
    """-> ({table name: {item id: chance string}}, {instance key: [boss table names]}) from the AtlasLoot addons"""
    import re
    tables, sections = {}, {}
    for rel in ("AtlasLoot_WrathoftheLichKing/wrathofthelichking.lua", "AtlasLoot_BurningCrusade/burningcrusade.lua", "AtlasLoot_OriginalWoW/originalwow.lua"):
        text = open(os.path.join(ATLAS, rel), encoding="utf8", errors="replace").read()
        for m in re.finditer(r'AtlasLoot_Data\["(\w+)"\]\s*=\s*\{(.*?)\n\s*\};', text, re.S):
            items = {}
            for im in re.finditer(r'\{\s*\d+\s*,\s*(\d+)\s*,\s*"[^"]*"\s*,\s*"[^"]*"\s*,\s*"[^"]*"(?:\s*,\s*"[^"]*"\s*,\s*"([^"]*)")?', m.group(2)):
                if int(im.group(1)) > 0:
                    items[int(im.group(1))] = im.group(2) or ""
            tables[m.group(1)] = items
            # classic style: one table holds several bosses, each started by a header row naming the boss
            cur = None
            for line in m.group(2).splitlines():
                hm = re.search(r'\{\s*\d+\s*,\s*0\s*,\s*"[^"]*"\s*,\s*"=q6="\s*\.\.\s*BabbleBoss\["([^"]+)"\]', line)
                if hm:
                    cur = hm.group(1)
                    sections.setdefault(m.group(1), {}).setdefault(cur, {})
                    continue
                if re.search(r'\{\s*\d+\s*,\s*0\s*,', line):
                    cur = None
                    continue
                im = re.search(r'\{\s*\d+\s*,\s*(\d+)\s*,\s*"[^"]*"\s*,\s*"[^"]*"\s*,\s*"[^"]*"(?:\s*,\s*"[^"]*"\s*,\s*"([^"]*)")?', line)
                if cur and im and int(im.group(1)) > 0:
                    sections[m.group(1)][cur][int(im.group(1))] = im.group(2) or ""
    layout = open(os.path.join(ATLAS, "AtlasLoot/AtlasLayout/instances.en.lua"), encoding="utf8", errors="replace").read()
    layout = layout[layout.index("AtlasLootBossButtons = {"):]
    bosses = {}
    for m in re.finditer(r'^    (\w+) = \{(.*?)\n\s*\};', layout, re.M | re.S):
        names = []
        for n in re.findall(r'"(\w+)"', m.group(2)):
            if n and n not in names and "Trash" not in n and n in tables:
                names.append(n)
        bosses[m.group(1)] = names
    return tables, bosses, sections


LOOT_KEYS = {
    574: "UtgardeKeep", 575: "UtgardePinnacle", 576: "TheNexus", 578: "TheOculus", 616: "TheEyeOfEternity", 601: "AzjolNerub", 619: "AhnKahet",
    599: "UlduarHallsofStone", 602: "UlduarHallsofLightning", 615: "ObsidianSanctum", 600: "DrakTharonKeep", 604: "Gundrak", 608: "VioletHold",
    533: "Naxxramas", 624: "VaultOfArchavon", 603: "UlduarA UlduarB UlduarC UlduarD UlduarE", 650: "TrialOfTheChampion", 649: "TrialOfTheCrusader",
    632: "FHTheForgeOfSouls", 658: "FHPitOfSaron", 668: "FHHallsOfReflection", 631: "IcecrownCitadelA IcecrownCitadelB IcecrownCitadelC",
    724: "RubySanctum", 595: "CoTOldStratholme", 585: "MagistersTerrace", 580: "SunwellPlateau", 568: "ZulAman",
    564: "BlackTempleStart BlackTempleBasement BlackTempleTop", 565: "GruulsLair", 532: "KarazhanEnt KarazhanStart KarazhanEnd", 534: "CoTHyjal",
    560: "CoTOldHillsbrad", 269: "CoTBlackMorass", 558: "AuchAuchenaiCrypts", 557: "AuchManaTombs", 556: "AuchSethekkHalls", 555: "AuchShadowLabyrinth",
    547: "CFRTheSlavePens", 545: "CFRTheSteamvault", 546: "CFRTheUnderbog", 548: "CFRSerpentshrineCavern", 543: "HCHellfireRamparts",
    542: "HCBloodFurnace", 540: "HCTheShatteredHalls", 544: "HCMagtheridonsLair", 552: "TempestKeepArcatraz", 553: "TempestKeepBotanica",
    554: "TempestKeepMechanar", 550: "TempestKeepTheEye", 36: "TheDeadmines", 43: "WailingCaverns", 389: "RagefireChasm", 70: "Uldaman",
    230: "BlackrockDepths", 469: "BlackwingLair", 48: "BlackfathomDeeps", 229: "BlackrockSpireLower BlackrockSpireUpper",
    429: "DireMaulEast DireMaulNorth DireMaulWest", 349: "Maraudon", 409: "MoltenCore", 249: "OnyxiasLair", 129: "RazorfenDowns", 47: "RazorfenKraul",
    189: "SMArmory SMCathedral SMGraveyard SMLibrary", 289: "Scholomance", 33: "ShadowfangKeep", 329: "Stratholme", 509: "TheRuinsofAhnQiraj",
    34: "TheStockade", 109: "TheSunkenTemple", 531: "TheTempleofAhnQiraj", 209: "ZulFarrak", 309: "ZulGurub", 90: "Gnomeregan",
}


def best_table(boss_parts, key_names, bosses_by_key, tables, sections, inst_name):
    """the AtlasLoot boss table (or classic boss section) of this instance that fits the boss best -> (kind, name, section, score)"""
    from difflib import SequenceMatcher
    inst_words = {norm(w) for w in inst_name.replace(":", " ").split()}
    stop = {"the", "lord", "king", "prince", "captain", "general", "grand", "high", "elder", "baron", "master", "warlord", "emperor", "dread", "blackheart"}

    def token_score(token, name):
        if token in name:
            return 1.0
        n = len(token)
        return max((SequenceMatcher(None, token, name[i:i + n + 1]).ratio() for i in range(0, max(1, len(name) - n + 1))), default=0.0)
    best = (None, None, None, 0.0)
    cand_tables = []
    for key in key_names:
        cand_tables += bosses_by_key.get(key, [])
    # 1. classic sections named after the boss
    for tname in cand_tables:
        for sec in sections.get(tname, {}):
            sn = norm(sec)
            for part in boss_parts:
                pn = norm(part)
                sc = 1.0 if (pn == sn) else (0.95 if (pn in sn or sn in pn) and min(len(pn), len(sn)) >= 5 else SequenceMatcher(None, pn, sn).ratio())
                if sc > best[3]:
                    best = ("section", tname, sec, sc)
    if best[3] >= 0.85:
        return best
    # 2. a table whose name carries a word of the boss name
    for tname in cand_tables:
        tn = norm(tname)
        for part in boss_parts:
            for w in part.replace("'", "").replace("-", " ").split():
                nw = norm(w)
                if len(nw) < 4 or nw in stop or nw in inst_words:
                    continue
                sc = token_score(nw, tn)
                if sc > best[3] and sc >= 0.8 and sc >= best[3]:
                    best = ("table", tname, None, sc)
    return best


def norm(x):
    return "".join(c for c in x.lower() if c.isalnum())


def people_in_cities():
    """{(map, x, y): city} of everybody inside Ironforge, the Undercity and the Exodar. Those cities lie under the ground of another zone, whose map also covers them:
    who stands this far below that ground, within the map of the city, is in the city (at the gates of Ironforge one stands ON the ground). The heights are in the
    server's maps/ folder, beside dbc/ (LM_MAPS_DIR); without it nothing is found and such givers are pinned by the map rectangles alone, as before."""
    folder = os.environ.get("LM_MAPS_DIR", os.path.join(DBC, "..", "maps"))
    if not os.path.isdir(folder):
        print("no maps folder (%s): givers inside Ironforge, the Undercity and the Exodar may be pinned on the zone around the city" % folder)
        return {}
    grounds = {}
    def ground_at(m, x, y):
        gx, gy = 32 - x / 533.3333, 32 - y / 533.3333
        key = (m, int(gx), int(gy))
        if key not in grounds:
            grounds[key] = None
            fn = os.path.join(folder, "%03d%02d%02d.map" % key)
            if os.path.exists(fn):
                d = open(fn, "rb").read()
                off = struct.unpack_from("<I", d, 20)[0]
                flags, low, high = struct.unpack_from("<Iff", d, off + 4)
                n = 129 * 129           # no heights: flat; else as 16 bit, 8 bit or plain numbers
                grounds[key] = ([low] * n if flags & 1 else [low + v * (high - low) / 65535 for v in struct.unpack_from("<%dH" % n, d, off + 16)] if flags & 2 else
                                [low + v * (high - low) / 255 for v in struct.unpack_from("<%dB" % n, d, off + 16)] if flags & 4 else struct.unpack_from("<%df" % n, d, off + 16))
        g = grounds[key]
        return g[round(gx % 1 * 128) * 129 + round(gy % 1 * 128)] if g else None
    found = {}
    rects = {r[2]: struct.unpack("<4f", struct.pack("<4I", *r[4:8])) for r in dbc("WorldMapArea.dbc")[0]}       # left, right (world y), top, bottom (world x)
    for city, m, deep in ((1537, 0, 90), (1497, 0, 51), (3557, 530, 90)):
        left, right, top, bottom = rects[city]
        for table in ("creature", "gameobject"):
            for x, y, z in sql("SELECT position_x, position_y, position_z FROM %s WHERE map=%d AND position_x BETWEEN %f AND %f AND position_y BETWEEN %f AND %f" % (table, m, bottom, top, right, left)):
                g = ground_at(m, float(x), float(y))
                if g is not None and g - float(z) > deep:
                    found[(m, float(x), float(y))] = city
    return found


def zone_locator():
    """-> locate(map, x, y) = name of the overworld zone (or "") a world position is in"""
    area_rows, area_s = dbc("AreaTable.dbc")
    zones = {r[0]: (area_s(r[11]), r[1]) for r in area_rows if r[2] == 0 and r[1] in (0, 1, 530, 571)}
    capitals = {r[0] for r in area_rows if r[3] & 0x200000}   # AREA_FLAG_CAPITAL
    wma_rows, _ = dbc("WorldMapArea.dbc")
    boxes = []
    for r in wma_rows:
        L, R, T, B = struct.unpack("<4f", struct.pack("<4I", r[4], r[5], r[6], r[7]))
        if r[2] in zones and r[1] == zones[r[2]][1] and L != R and T != B:
            boxes.append((abs((L - R) * (T - B)), zones[r[2]][0], r[1], L, R, T, B, r[2]))
    boxes.sort()
    zone_pts = defaultdict(list)
    for m_, z_, x_, y_ in sql("SELECT map, zoneId, position_x, position_y FROM creature WHERE zoneId > 0"):
        zone_pts[(int(m_), int(z_))].append((float(x_), float(y_)))

    conts = {}   # map id -> continent rectangle (the WorldMapArea row without an area)
    for r in wma_rows:
        L, R, T, B = struct.unpack("<4f", struct.pack("<4I", r[4], r[5], r[6], r[7]))
        if r[2] == 0 and r[1] in (0, 1, 530, 571) and L != R and T != B and r[1] not in conts:
            conts[r[1]] = (L, R, T, B)
    # a few zones live on the Outland map but are drawn on Kalimdor / the Eastern Kingdoms (Eversong, Ghostlands, Azuremyst, ...): WorldMapTransforms moves them
    flt = lambda v: struct.unpack("<f", struct.pack("<I", v))[0]
    transforms = []
    for r in dbc("WorldMapTransforms.dbc")[0]:
        if r[1] == 530 and r[6] in (0, 1):
            x1, y1, x2, y2 = flt(r[2]), flt(r[3]), flt(r[4]), flt(r[5])
            transforms.append((min(x1, x2), max(x1, x2), min(y1, y2), max(y1, y2), r[6], flt(r[7]), flt(r[8])))
    shown = {}   # (map, zone name) -> (the map it is drawn on, L, R, T, B in that map's coordinates)
    for _, name, bm, L, R, T, B, area in boxes:
        dm, dL, dR, dT, dB = bm, L, R, T, B
        if bm == 530:
            cx_, cy_ = (T + B) / 2, (L + R) / 2
            for x0, x1, y0, y1, newmap, ox, oy in transforms:
                if x0 <= cx_ <= x1 and y0 <= cy_ <= y1:
                    dm, dL, dR, dT, dB = newmap, L + oy, R + oy, T + ox, B + ox
                    break
        shown[(bm, name)] = (dm, dL, dR, dT, dB)
    zone_box = shown
    land = {}   # map id -> bounding box of all the zone rectangles drawn on it = the extent of the land (what the world map's hover outline of a continent covers)
    for dm, dL, dR, dT, dB in shown.values():
        l0 = land.get(dm, (dL, dR, dT, dB))
        land[dm] = (max(l0[0], dL), min(l0[1], dR), max(l0[2], dT), min(l0[3], dB))

    def to_continent(m, name, xp, yp):
        """a position given in % of a zone's map -> in % of its continent's map (None when unknown)"""
        if (m, name) not in shown or shown[(m, name)][0] not in conts:
            return None
        dm, L, R, T, B = shown[(m, name)]
        wy, wx = L - xp / 100 * (L - R), T - yp / 100 * (T - B)
        CL, CR, CT, CB = conts[dm]
        cx, cy = (CL - wy) / (CL - CR) * 100, (CT - wx) / (CT - CB) * 100
        return (cx, cy) if 0 <= cx <= 100 and 0 <= cy <= 100 else None

    def to_land(m, name, xp, yp):
        if (m, name) not in shown or shown[(m, name)][0] not in land:
            return None
        dm, L, R, T, B = shown[(m, name)]
        wy, wx = L - xp / 100 * (L - R), T - yp / 100 * (T - B)
        LL, LR, LT, LB = land[dm]
        lx, ly = (LL - wy) / (LL - LR) * 100, (LT - wx) / (LT - LB) * 100
        return (lx, ly) if -1 <= lx <= 101 and -1 <= ly <= 101 else None

    def locate_xy(m, x, y):
        """-> (zone name, x %, y %) on that zone's map, or ("", 0, 0)"""
        cands = [(area, name, L, R, T, B) for _, name, bm, L, R, T, B, area in boxes if bm == m and 0 <= (L - y) / (L - R) <= 1 and 0 <= (T - x) / (T - B) <= 1]
        if not cands:
            return "", 0.0, 0.0
        city = [c for c in cands if c[0] in capitals]
        if city:
            c = city[0]   # a capital city lies inside a larger zone's rectangle
        else:
            def dist(c):
                pts = zone_pts.get((m, c[0]), [])
                return min(((px - x) ** 2 + (py - y) ** 2 for px, py in pts), default=1e18)
            c = min(cands, key=dist)
        return c[1], (c[2] - y) / (c[2] - c[3]) * 100, (c[4] - x) / (c[4] - c[5]) * 100

    def locate(m, x, y):
        return locate_xy(m, x, y)[0]
    locate.xy = locate_xy
    def locate_in(m, name, x, y, tol=1):
        """-> (x %, y %) of a world position on the map of the zone called `name` (used where the zone was fixed by hand), or None"""
        for _, nm_, bm, L, R, T, B, area in boxes:
            if nm_ == name and bm == m:
                xp, yp = (L - y) / (L - R) * 100, (T - x) / (T - B) * 100
                if -tol <= xp <= 100 + tol and -tol <= yp <= 100 + tol:
                    return min(max(xp, 1.0), 99.0), min(max(yp, 1.0), 99.0)
        return None
    locate.xy_in = locate_in
    locate.cont = to_continent
    locate.land = to_land
    locate.names = {}
    for _, name, bm, *_rest in boxes:
        locate.names.setdefault(name, bm)
    return locate


PREFERRED_DOOR = {329: 2216}   # an instance with two doors: the areatrigger of the main one (Stratholme: main gate, not the service gate)
DOOR_BY_HAND = {608: ("Dalaran", 66.7, 68.4)}   # Violet Hold: Dalaran has no map rectangle in the client data, so the door is placed by hand (x %, y %)
CHAIN_PINS = {}   # quest id -> ',pz=..,px=..' text: where to send you for any chain step, filled by write_zones()
# quest givers / turn-ins that have NO spawn row in the database: they are summoned by scripts or events. The place is read from the server's own scripts
# (smart_scripts rows, the C++ scripts, the instance scripts); (kind, entry) -> (map, x, y)
ENTITY_POS = {
    ("c", 3694): (1, 6339.14, 341.76),   # Sentinel Selarin
    ("c", 5895): (0, 417.05, 1822.39),   # Minor Manifestation of Water
    ("c", 7729): (0, -11254.40, -3562.16),   # Spirit of Kirith
    ("c", 9136): (1, -7917.38, -2610.53),   # Sha'ni Proudtusk
    ("c", 11626): (1, -1290.56, 1230.96),   # Rigger Gizelton
    ("c", 12238): (349, 28.07, 61.88),   # Zaetar's Spirit
    ("c", 13716): (349, 726.10, 77.98),   # Celebras the Redeemed
    ("c", 15069): (0, -11818.90, 1343.20),   # Heart of Hakkar
    ("c", 17085): (530, -1321.79, 4043.80),   # Aeranas
    ("c", 17296): (540, 141.56, -82.70),   # Captain Boneshatter
    ("c", 19412): (558, 68.13, -387.82),   # D'ore
    ("c", 19671): (557, -351.35, -69.71),   # Cryo-Engineer Sha'heen
    ("c", 20482): (530, 4017.97, 2315.80),   # Image of Commander Ameer
    ("c", 20518): (530, 4006.99, 1516.94),   # Image of Wind Trader Marid
    ("c", 27915): (595, 1813.30, 1283.58),   # Chromie
    ("c", 28012): (578, 1285.60, 1070.36),   # Image of Belgaristrasz
    ("c", 28667): (571, 5616.92, 3772.68),   # Jaloot
    ("c", 28668): (571, 5631.63, 3794.36),   # Zepik the Gorloc Hunter
    ("c", 29560): (571, 7450.03, 4846.02),   # Lord-Commander Arete
    ("c", 36993): (658, 440.79, 213.76),   # Lady Jaina Proudmoore
    ("c", 37591): (658, 695.68, -118.83),   # Martin Victus
    ("c", 37592): (658, 695.68, -118.83),   # Gorkun Ironskull
    ("c", 37597): (632, 4899.98, 2208.16),   # Lady Jaina Proudmoore
    ("c", 38160): (632, 5618.14, 2451.87),   # Lady Jaina Proudmoore
    ("c", 38161): (632, 5618.14, 2451.87),   # Lady Sylvanas Windrunner
    ("c", 38188): (658, 1064.38, 99.10),   # Lady Jaina Proudmoore
    ("c", 38189): (658, 1064.38, 99.10),   # Lady Sylvanas Windrunner
    ("g", 148838): (109, -476.27, 94.41),   # Idol of Hakkar
    ("g", 149047): (0, -6683.73, -1194.19),   # Torch of Retribution
    ("g", 152097): (129, 2577.20, 947.08),   # Belnistrasz's Brazier
    ("g", 175704): (0, -6386.89, -1984.05),   # Singed Letter
    ("g", 177491): (0, 2449.61, -1662.36),   # Termite Barrel
}
ENTRANCE_POS = {}   # instance map id -> (map, x, y) of the door, filled by instance_zones()


def instance_zones():
    """map id of an instance -> name of the overworld zone its entrance is in (areatrigger_teleport + AreaTrigger.dbc, located on the zone maps)"""
    locate = zone_locator()
    trig_rows, _ = dbc("AreaTrigger.dbc")
    trig = {r[0]: (r[1], struct.unpack("<f", struct.pack("<I", r[2]))[0], struct.unpack("<f", struct.pack("<I", r[3]))[0]) for r in trig_rows}
    out = {}
    for tid, target in sql("SELECT ID, target_map FROM areatrigger_teleport"):
        tid, target = int(tid), int(target)
        if tid not in trig or target in out:
            continue
        if target in PREFERRED_DOOR and tid != PREFERRED_DOOR[target]:
            continue
        m, x, y = trig[tid]
        if m == target:
            continue
        zone = locate(m, x, y)
        if zone:
            out[target] = zone
            ENTRANCE_POS[target] = (m, x, y)
        elif target in ENTRANCE_OVERRIDES:
            ENTRANCE_POS.setdefault(target, (m, x, y))   # a door just outside every zone map: the zone is set by hand, the position is still the real one
    out.update(ENTRANCE_OVERRIDES)
    return out


# the zone rectangles overlap, so a few entrances land in a neighbouring zone: fixed by hand (map id -> zone name)
ENTRANCE_OVERRIDES = {43: "The Barrens", 47: "The Barrens", 129: "The Barrens", 249: "Dustwallow Marsh", 533: "Dragonblight", 469: "Burning Steppes", 509: "Silithus",
                      230: "Burning Steppes", 229: "Burning Steppes", 409: "Burning Steppes",
                      289: "Western Plaguelands", 608: "Dalaran", 604: "Zul'Drak", 565: "Blade's Edge Mountains"}


_ALL_OF = None
def all_of_note(qid, existing=""):
    """A quest that is offered only after SEVERAL other quests are all handed in (not just the one before it in a chain). The server's rule: the quest
    follows a quest (its PrevQuestID, or a quest whose NextQuestID points at it) that has a NEGATIVE ExclusiveGroup, and then every quest of that group
    must be done. Returns a sentence naming them for the notes ("" when the quest has no such rule, or the note already names them)."""
    global _ALL_OF
    if _ALL_OF is None:
        info = {}
        grp = {}
        for r in sql("SELECT ID, PrevQuestID, NextQuestID, ExclusiveGroup FROM quest_template_addon"):
            q_, prev, nxt, g = int(r[0]), int(r[1]), int(r[2]), int(r[3])
            info[q_] = (prev, nxt, g)
            if g < 0:
                grp.setdefault(g, []).append(q_)
        parents = {}
        for q_, (prev, nxt, g) in info.items():
            if prev > 0:
                parents.setdefault(q_, set()).add(prev)
            if nxt > 0:
                parents.setdefault(nxt, set()).add(q_)
        titles = {int(r[0]): r[1] for r in sql("SELECT ID, LogTitle FROM quest_template")}
        _ALL_OF = {}
        for t, ps in parents.items():
            need = set()
            for p_ in ps:
                g = info.get(p_, (0, 0, 0))[2]
                if g < 0 and len(grp[g]) > 1:
                    need |= set(grp[g])
            need.discard(t)
            names = sorted(titles[n] for n in need if n in titles)
            if len(names) >= 2:
                _ALL_OF[t] = names
    names = _ALL_OF.get(qid)
    if not names or all(n in existing for n in names):
        return ""
    return "You must hand in all of these before this quest is offered: %s." % ", ".join(names)


def start_item_chances():
    """-> {(quest id, "c" / "g", entry): chance in percent} that a kill / an opened chest gives the item that starts the quest, worked out the way the core rolls loot:
    a plain row has its own chance; in a group ONE item is picked (rows with chance 0 share what the others leave); a reference multiplies with the chance inside it.
    Conditions on these rows only ask whether YOU can get the item (faction, an earlier quest), so the chance is the one for a character who can; two rows with
    conditions are alternatives (on the quest / quest done), not two tries. None = not known (a condition inside a group): no chance is shown."""
    items = defaultdict(set)   # item -> quests it starts
    for q_, i_ in sql("SELECT startquest, entry FROM item_template WHERE startquest > 0"):
        items[int(i_)].add(int(q_))
    conditioned = {(int(t_), int(g_), int(e_)) for t_, g_, e_ in sql("SELECT SourceTypeOrReferenceId, SourceGroup, SourceEntry FROM conditions WHERE SourceTypeOrReferenceId IN (1, 4, 10)")}
    tables = {}
    for name, ctype in (("creature", 1), ("gameobject", 4), ("reference", 10)):
        t = defaultdict(list)
        for e_, i_, r_, c_, g_, m_ in sql("SELECT Entry, Item, Reference, ABS(Chance), GroupId, MaxCount FROM %s_loot_template WHERE LootMode & 1" % name):
            t[int(e_)].append((int(i_), int(r_), float(c_), int(g_), int(m_), (ctype, int(e_), int(i_)) in conditioned))
        tables[name] = t

    def chance(name, entry, item, depth=0):
        """0..1, or None when it is not known"""
        rows, miss, alt = tables[name].get(entry, []), 1.0, 0.0
        for i_, r_, c_, g_, m_, cond in rows:
            if r_:
                inner = chance("reference", abs(r_), item, depth + 1) if depth < 5 else 0
                if inner == 0:
                    continue
                if inner is None:
                    return None
            elif i_ == item:
                inner = 1.0
            else:
                continue
            if g_:
                group = [x for x in rows if x[3] == g_]
                if any(x[5] for x in group):
                    return None
                told = sum(x[2] for x in group)
                if told > 100.01:
                    return None   # more than 100 % in one group: the order decides
                c_ = c_ or max(0.0, 100 - told) / sum(1 for x in group if not x[2])
            p = min(c_, 100.0) / 100
            p = p * inner if not r_ else p * (1 - (1 - inner) ** max(1, m_))
            if cond or (r_ and any(x[5] for x in tables["reference"].get(abs(r_), []) if x[0] == item)):
                alt = max(alt, p)
            else:
                miss *= 1 - p
        return 1 - miss * (1 - alt)

    out = {}
    for kind, name, q in (("c", "creature", "SELECT entry, lootid FROM creature_template WHERE lootid > 0"), ("g", "gameobject", "SELECT entry, Data1 FROM gameobject_template WHERE type = 3 AND Data1 > 0")):
        refs = set()   # reference tables that hold one of the items, however deep
        for _ in range(6):
            refs |= {e_ for e_, rows in tables["reference"].items() if any((not r[1] and r[0] in items) or abs(r[1]) in refs for r in rows if r[1] or r[0] in items)}
        for entry, loot in sql(q):
            rows = tables[name].get(int(loot), [])
            wanted = set(items) if any(abs(r[1]) in refs for r in rows if r[1]) else {r[0] for r in rows if not r[1] and r[0] in items}
            for item in wanted:
                p = chance(name, int(loot), item)
                if p != 0:
                    for q_ in items[item]:
                        out[(q_, kind, int(entry))] = None if p is None else p * 100
    return out


def chance_text(values):
    """" The chance is 25%." for sources that do not always give the item; "" when they do or it is not known"""
    if not values or any(v is None for v in values) or min(values) >= 99.5:
        return ""
    num = lambda v: "%d" % round(v) if v >= 9.95 else ("%.1f" % v if v >= 0.95 else "%.2g" % v).rstrip("0").rstrip(".") if "." in ("%.1f" % v) else "%d" % v
    lo, hi = num(min(values)), num(max(values))
    if max(values) < min(values) * 1.1:   # 3.2% and 3.3%: one number is enough
        lo = hi
    return " The chance is about %s%% each time." % lo if lo == hi else " The chance is about %s%% to %s%% each time, depending on the source." % (lo, hi)


def write_zones():
    """Zones.lua: every overworld zone with its quests (not daily / repeatable), who starts them and where, prerequisite and follow-up titles"""
    area_rows, area_s = dbc("AreaTable.dbc")
    zones = {r[0]: (area_s(r[11]), r[1]) for r in area_rows if r[2] == 0 and r[1] in (0, 1, 530, 571)}
    wma_rows, _ = dbc("WorldMapArea.dbc")
    bounds = {}
    for r in wma_rows:
        fl = struct.unpack("<4f", struct.pack("<4I", r[4], r[5], r[6], r[7]))
        if r[2] in zones and r[1] == zones[r[2]][1] and fl[0] != fl[1] and fl[2] != fl[3]:
            bounds[r[2]] = fl   # left, right, top, bottom
    season_of = season_quests()
    q_rows = sql("SELECT q.ID, q.LogTitle, q.QuestSortID, q.MinLevel, q.QuestLevel, q.AllowableRaces, q.Flags, IFNULL(a.AllowableClasses,0), IFNULL(a.PrevQuestID,0), IFNULL(a.NextQuestID,0), IFNULL(a.SpecialFlags,0), "
                 "q.RewardItem1, q.RewardItem2, q.RewardItem3, q.RewardItem4, q.RewardChoiceItemID1, q.RewardChoiceItemID2, q.RewardChoiceItemID3, q.RewardChoiceItemID4, q.RewardChoiceItemID5, q.RewardChoiceItemID6, "
                 "REPLACE(REPLACE(LEFT(q.LogDescription, 220), CHAR(10), ' '), CHAR(13), ' ') FROM quest_template q LEFT JOIN quest_template_addon a ON a.ID = q.ID WHERE q.QuestSortID > 0 OR q.QuestSortID IN (%s)" % ",".join(str(k) for k in list(TRADE_SORTS) + list(SEASON_SORTS) + list(CLASS_SORTS))
                 + (" OR q.ID IN (%s)" % ",".join(str(i) for i in sorted(season_of)) if season_of else "")
                 + (" OR q.ID IN (%s)" % ",".join(str(i) for i in sorted(everyquest())) if everyquest() else ""))
    q_rows = [r for r in q_rows if int(r[0]) not in SKIP_QUESTS]   # quests Lore Master does not list (and no alt / chain / parent may mention them either)
    # a quest filed under a sub-area (Shadowglen, Northshire Valley, Sunstrider Isle, Coldarra, ...) belongs to the zone that holds it. Sub-areas named
    # after an instance are left alone: those quests live under Dungeons
    map_rows, map_s = dbc("Map.dbc")
    inst_names = {map_s(r[5]) for r in map_rows if r[2] in (1, 2)}
    area_parent = {r[0]: (r[2], area_s(r[11])) for r in area_rows}
    def zone_of(a):
        seen = 0
        while a not in zones and a in area_parent and area_parent[a][0] and seen < 6:
            if area_parent[a][1] in inst_names:
                return a
            a = area_parent[a][0]
            seen += 1
        return a
    eq_zone = everyquest()
    for r in q_rows:
        r[2] = str(zone_of(int(r[2])))
        if int(r[2]) not in zones and int(r[2]) not in TRADE_SORTS and int(r[2]) not in CLASS_SORTS and int(r[2]) not in BG_SORTS and eq_zone.get(int(r[0])) in zones and zones[eq_zone[int(r[0])]][0] not in inst_names:
            r[2] = str(eq_zone[int(r[0])])   # filed under a class / profession / odd sort in the database, but EveryQuest knows its zone
        if int(r[0]) in season_of:
            r[2] = str(season_of[int(r[0])])   # a holiday / event quest: listed under Seasons
    title = {}
    for r in sql("SELECT ID, LogTitle FROM quest_template"):
        title[int(r[0])] = r[1]
    # starters with a spawn position inside the zone
    cr_name = {int(r[0]): r[1] for r in sql("SELECT entry, name FROM creature_template")}
    go_name = {int(r[0]): r[1] for r in sql("SELECT entry, name FROM gameobject_template")}
    starters = defaultdict(list)   # quest -> [("c"/"g", entry)]
    for e, q in sql("SELECT id, quest FROM creature_queststarter"):
        starters[int(q)].append(("c", int(e)))
    for e, q in sql("SELECT id, quest FROM gameobject_queststarter"):
        starters[int(q)].append(("g", int(e)))
    # which faction a quest belongs to: the faction of the creature that gives (or takes) it, passed on along the quest chain. Most of these quests have no race mask.
    ft_rows, _ = dbc("FactionTemplate.dbc")
    ft_enemy = {r[0]: r[5] for r in ft_rows}   # enemyGroup: 2 = Alliance, 4 = Horde
    cr_faction = {int(r[0]): int(r[1]) for r in sql("SELECT entry, faction FROM creature_template")}

    def creature_side(entry):
        en = ft_enemy.get(cr_faction.get(entry, 0), 0)
        if en & 4 and not en & 2:
            return 1   # hostile to the Horde: an Alliance creature
        if en & 2 and not en & 4:
            return 2
        return 0
    qside = {}
    ends = defaultdict(list)
    for e, q in sql("SELECT id, quest FROM creature_questender"):
        ends[int(q)].append(int(e))
    for q in set(starters) | set(ends):
        sides = {creature_side(e) for kind, e in starters.get(q, []) if kind == "c"} or {creature_side(e) for e in ends.get(q, [])}
        sides.discard(0)
        if len(sides) == 1:
            qside[q] = sides.pop()
    prevq = dict(prev_pairs())
    for _ in range(12):
        for q, pq in prevq.items():
            if q not in qside and pq in qside:
                qside[q] = qside[pq]
    in_city = people_in_cities()
    def fits(m, x, y, zone_):       # may this spot be pinned on the map of that zone?
        return in_city.get((m, x, y), zone_) == zone_
    spawns = defaultdict(list)     # (kind, entry) -> [(map, x, y)]
    for e, m, x, y in sql("SELECT id, map, position_x, position_y FROM creature WHERE map IN (0,1,530,571)"):
        spawns[("c", int(e))].append((int(m), float(x), float(y)))
    for e, m, x, y in sql("SELECT id, map, position_x, position_y FROM gameobject WHERE map IN (0,1,530,571)"):
        spawns[("g", int(e))].append((int(m), float(x), float(y)))

    inst_spawns = defaultdict(list)   # the same for quest givers that stand inside an instance (the Lunar Festival elders)
    for e, m, x, y in sql("SELECT id, map, position_x, position_y FROM creature WHERE map NOT IN (0,1,530,571) AND id IN (SELECT id FROM creature_queststarter)"):
        inst_spawns[("c", int(e))].append((int(m), float(x), float(y)))
    for e, m, x, y in sql("SELECT id, map, position_x, position_y FROM gameobject WHERE map NOT IN (0,1,530,571) AND id IN (SELECT id FROM gameobject_queststarter)"):
        inst_spawns[("g", int(e))].append((int(m), float(x), float(y)))

    for key_, (m_, x_, y_) in ENTITY_POS.items():   # script-spawned givers / turn-ins: the place read from the server's scripts
        if m_ in (0, 1, 530, 571):
            spawns[key_].append((m_, x_, y_))
        else:
            inst_spawns[key_].append((m_, x_, y_))
    item_start = {int(r[0]): r[1] for r in sql("SELECT startquest, name FROM item_template WHERE startquest > 0")}   # quests an item starts (the "Welcome!" gift vouchers, ...)

    # where the item that starts a quest comes from (a creature's or a chest's own loot): the pin for a quest nobody gives goes there, not to wherever it is handed in
    item_src = defaultdict(list)    # quest id -> [(kind, entry)], best drop chance first; only the sources that drop it about as often as the best one (a 0.01 % rare drop is not "where it drops")
    _raw = defaultdict(list)
    for qq_, e_, ch_ in sql("SELECT i.startquest, ct.entry, MAX(l.Chance) FROM item_template i JOIN creature_loot_template l ON l.Item = i.entry JOIN creature_template ct ON ct.lootid = l.Entry WHERE i.startquest > 0 AND l.Reference = 0 AND ct.lootid > 0 GROUP BY i.startquest, ct.entry"):
        _raw[int(qq_)].append((float(ch_), "c", int(e_)))
    for qq_, e_, ch_ in sql("SELECT i.startquest, g.entry, MAX(l.Chance) FROM item_template i JOIN gameobject_loot_template l ON l.Item = i.entry JOIN gameobject_template g ON g.Data1 = l.Entry AND g.type = 3 WHERE i.startquest > 0 AND l.Reference = 0 GROUP BY i.startquest, g.entry"):
        _raw[int(qq_)].append((float(ch_), "g", int(e_)))
    # the same item inside a shared (reference) loot table, and sold by a vendor (a sure source: counts as 100 %)
    for qq_, e_, ch_ in sql("SELECT i.startquest, ct.entry, MAX(l.Chance) FROM item_template i JOIN reference_loot_template r ON r.Item = i.entry JOIN creature_loot_template l ON l.Reference = r.Entry JOIN creature_template ct ON ct.lootid = l.Entry WHERE i.startquest > 0 AND ct.lootid > 0 GROUP BY i.startquest, ct.entry"):
        if not any(k_ == "c" and x_ == int(e_) for _c, k_, x_ in _raw.get(int(qq_), [])):
            _raw[int(qq_)].append((float(ch_) or 1.0, "c", int(e_)))
    for qq_, e_ in sql("SELECT DISTINCT i.startquest, v.entry FROM item_template i JOIN npc_vendor v ON v.item = i.entry WHERE i.startquest > 0"):
        _raw[int(qq_)].append((100.0, "c", int(e_)))
    drop_chance = start_item_chances()
    item_reward_of = {}   # quest id -> title of a quest whose reward is the item that starts it (or the container item it comes out of)
    item_reward_quests = defaultdict(list)   # quest id -> ids of those reward quests: the item is handed to you where they are handed in
    for qq_, ttl_, rid_ in sql("SELECT i.startquest, q.LogTitle, q.ID FROM item_template i JOIN quest_template q ON i.entry IN (q.RewardItem1, q.RewardItem2, q.RewardItem3, q.RewardItem4, q.RewardChoiceItemID1, q.RewardChoiceItemID2, q.RewardChoiceItemID3, q.RewardChoiceItemID4, q.RewardChoiceItemID5, q.RewardChoiceItemID6) WHERE i.startquest > 0 AND q.ID <> i.startquest"):
        item_reward_of.setdefault(int(qq_), ttl_)
        item_reward_quests[int(qq_)].append(int(rid_))
    # the item is inside another item (Logistics Task Briefing XI comes out of a Followup Logistics Assignment): that container is the quest's reward
    for qq_, ttl_, rid_ in sql("SELECT i.startquest, q.LogTitle, q.ID FROM item_template i JOIN item_loot_template l ON l.Item = i.entry JOIN quest_template q ON l.Entry IN (q.RewardItem1, q.RewardItem2, q.RewardItem3, q.RewardItem4, q.RewardChoiceItemID1, q.RewardChoiceItemID2, q.RewardChoiceItemID3, q.RewardChoiceItemID4, q.RewardChoiceItemID5, q.RewardChoiceItemID6) WHERE i.startquest > 0 AND q.ID <> i.startquest"):
        item_reward_of.setdefault(int(qq_), ttl_)
        item_reward_quests[int(qq_)].append(int(rid_))
    for qq_, lst_ in _raw.items():
        lst_.sort(key=lambda t_: -t_[0])
        top_ = lst_[0][0]
        item_src[qq_] = [(k_, e_) for ch_, k_, e_ in lst_ if ch_ >= top_ / 2]
    for kind_, tbl_ in (("c", "creature"), ("g", "gameobject")):
        ids_ = sorted({e_ for src_ in item_src.values() for k_, e_ in src_ if k_ == kind_})
        for i0 in range(0, len(ids_), 500):
            for e, m, x, y in sql("SELECT id, map, position_x, position_y FROM %s WHERE map NOT IN (0,1,530,571) AND id IN (%s)" % (tbl_, ",".join(map(str, ids_[i0:i0 + 500])))):
                inst_spawns[(kind_, int(e))].append((int(m), float(x), float(y)))

    def ender_spot(qid, zone):
        """the NPC that takes the quest in, inside this zone: (entry, x, y in zone percent) - the best place to show for a quest NO NPC gives"""
        if zone not in bounds:
            return None
        L, R, T, B = bounds[zone]
        for e in ends.get(qid, []):
            for m, x, y in spawns.get(("c", e), []):
                if m != zones[zone][1]:
                    continue
                xp, yp = (L - y) / (L - R) * 100, (T - x) / (T - B) * 100
                if 0 <= xp <= 100 and 0 <= yp <= 100:
                    return e, xp, yp
        return None

    go_ends = defaultdict(list)   # quest id -> objects that take it in
    for q_, e_ in sql("SELECT quest, id FROM gameobject_questender"):
        go_ends[int(q_)].append(int(e_))
    end_inst_spawns = defaultdict(list)   # (kind, entry) -> [(map, x, y)] of a turn-in NPC / object that stands inside an instance
    for e_, m_, x_, y_ in sql("SELECT id, map, position_x, position_y FROM creature WHERE map NOT IN (0,1,530,571) AND id IN (SELECT id FROM creature_questender)"):
        end_inst_spawns[("c", int(e_))].append((int(m_), float(x_), float(y_)))
    for e_, m_, x_, y_ in sql("SELECT id, map, position_x, position_y FROM gameobject WHERE map NOT IN (0,1,530,571) AND id IN (SELECT id FROM gameobject_questender)"):
        end_inst_spawns[("g", int(e_))].append((int(m_), float(x_), float(y_)))

    for key_, (m_, x_, y_) in ENTITY_POS.items():
        if m_ not in (0, 1, 530, 571):
            end_inst_spawns[key_].append((m_, x_, y_))

    def all_enders(qid):
        return [("c", e) for e in ends.get(qid, [])] + [("g", e) for e in go_ends.get(qid, [])]

    def ender_tg(qid):
        """,tg="Name": who takes the quest in (every quest shows a Turn In line under its giver)"""
        for kind, e in all_enders(qid):
            n_ = (cr_name if kind == "c" else go_name).get(e)
            if n_:
                return ",tg=" + lua(n_)
        return ""

    def ender_pin(qid, zone, start_pin):
        """where the quest is HANDED IN (tz, tx, ty, tcx, tcy, tlx, tly), only when that is another place than where it starts: "show on map" marks it
        (with a question mark) once the quest is complete in your log. An NPC OR an object takes it in; one who stands inside a dungeon is shown as the
        dungeon's door (tgw = the dungeon's name). Returns None when the turn-in is where the quest starts, "" when no place is known."""
        best = None
        gw_name = ""
        for kind, e in all_enders(qid):
            for m, x, y in spawns.get((kind, e), []):
                for z2, (L2, R2, T2, B2) in bounds.items():
                    if zones[z2][1] != m:
                        continue
                    xp, yp = (L2 - y) / (L2 - R2) * 100, (T2 - x) / (T2 - B2) * 100
                    if 0 <= xp <= 100 and 0 <= yp <= 100 and fits(m, x, y, z2):
                        key = (0 if z2 == zone else 1, abs(xp - 50) + abs(yp - 50))
                        if best is None or key < best[0]:
                            best = (key, z2, xp, yp)
        if not best:   # nobody who takes it in stands in the open world: one who stands inside a dungeon is shown as the dungeon's door
            for kind, e in all_enders(qid):
                for m, x, y in end_inst_spawns.get((kind, e), []):
                    door_ = ENTRANCE_POS.get(m)
                    if not door_ or m not in inst_map_name:
                        continue
                    for z2, (L2, R2, T2, B2) in bounds.items():
                        if zones[z2][1] != door_[0]:
                            continue
                        xp, yp = (L2 - door_[2]) / (L2 - R2) * 100, (T2 - door_[1]) / (T2 - B2) * 100
                        if 0 <= xp <= 100 and 0 <= yp <= 100:
                            key = (0 if z2 == zone else 1, max(abs(xp - 50), abs(yp - 50)))
                            if best is None or key < best[0]:
                                best = (key, z2, xp, yp)
                                gw_name = inst_map_name[m]
        if not best:
            return ""
        _, z2, xp, yp = best
        mz = re.search(r'pz="([^"]*)",px=([\d.]+),py=([\d.]+)', start_pin)
        if mz and mz.group(1) == zones[z2][0] and abs(float(mz.group(2)) - xp) < 2 and abs(float(mz.group(3)) - yp) < 2:
            return None
        c = locate_z.cont(zones[z2][1], zones[z2][0], xp, yp)
        ld = locate_z.land(zones[z2][1], zones[z2][0], xp, yp)
        return ",tz=%s,tx=%.1f,ty=%.1f%s%s%s" % (lua(zones[z2][0]), xp, yp, ",tcx=%.1f,tcy=%.1f" % c if c else "", ",tlx=%.1f,tly=%.1f" % ld if ld else "", (",tgw=" + lua(gw_name)) if gw_name else "")

    def turn_in(qid, zone, start_pin, giver_entities):
        """the whole turn-in part of a quest line: marker, name, and tu=1 when the quest is handed in at somebody else whose place is not known"""
        pin_ = ender_pin(qid, zone, start_pin)
        out_ = pin_ or ""
        out_ += ender_tg(qid)
        if pin_ == "" and all_enders(qid) and not (set(all_enders(qid)) & set(giver_entities)):
            out_ += ",tu=1"
        return out_

    inst_map_name = {r[0]: map_s(r[5]) for r in map_rows if r[2] in (1, 2)}   # dungeon / raid map id -> name: a giver who stands inside one (the Lunar Festival elders)

    def inside_instance(qid):
        """-> (map id, x, y) of the first giver of this quest who stands inside an instance, or None"""
        if QUEST_BY_HAND.get(qid, {}).get("inst"):   # a giver who has no spawn in the data (he appears in the dungeon): the spot is given by hand
            return QUEST_BY_HAND[qid]["inst"]
        for kind, e in starters.get(qid, []) + (item_src.get(qid, []) if qid in item_start else []):
            for m, x, y in inst_spawns.get((kind, e), []):
                if m in inst_map_name:
                    return m, x, y
        return None
    # quests that have no giver row in the database: EveryQuest_QuestGivers (a map-pin addon, LM_EQ_DIR) knows the stock giver of many of them
    qg = {}
    qg_file = os.path.join(EQ, "EveryQuest_QuestGivers", "data.lua")
    if os.path.exists(qg_file):
        norm_ = lambda n_: re.sub(r"[^a-z]", "", n_.lower()).replace("the", "", 1) if n_.lower().startswith("the") else re.sub(r"[^a-z]", "", n_.lower())
        by_norm = {norm_(v_[0]): z_ for z_, v_ in zones.items()}
        alias_ = {"ogrimmar": "orgrimmar", "hilsbrad": "hillsbradfoothills", "aszhara": "azshara", "sunwell": "isleofquel'danas", "barrens": "barrens"}
        def zone_by_key(k_):
            k_ = alias_.get(k_.lower(), k_.lower())
            k_ = re.sub(r"[^a-z]", "", k_)
            if k_ in by_norm:
                return by_norm[k_]
            for n_, z_ in by_norm.items():
                if n_.startswith(k_) and len(k_) >= 5:
                    return z_
            return None
        zone_k = None
        for line_ in open(qg_file, encoding="utf8", newline="").read().replace("\r", "").split("\n"):
            m_ = re.match(r'\t\["([^"]+)"\] = \{', line_)
            if m_:
                zone_k = m_.group(1)
                continue
            m_ = re.match(r'\t\t\["(\d{8})"\] = "(.*)",?$', line_)
            if m_ and zone_k:
                zid_ = zone_by_key(zone_k)
                p_ = m_.group(2).split("\x1f")
                if zid_ and len(p_) >= 3:
                    for qq_ in re.findall(r"(\d+)%\d", "".join(p_[2:])):
                        qg.setdefault(int(qq_), (p_[1], zid_, int(m_.group(1)[:4]) / 100.0, int(m_.group(1)[4:]) / 100.0))

    def where(qid, zone):
        if zone not in bounds and zone > 0 and zone not in BG_SORTS:
            return ""
        if zone not in bounds:   # a profession quest: no zone of its own, so say where the giver really stands
            for kind, e in starters.get(qid, []):
                for m, x, y in spawns.get((kind, e), []):
                    for z2, (L2, R2, T2, B2) in bounds.items():
                        if zones[z2][1] != m:
                            continue
                        xp, yp = (L2 - y) / (L2 - R2) * 100, (T2 - x) / (T2 - B2) * 100
                        if 0 <= xp <= 100 and 0 <= yp <= 100:
                            return "%s (%.0f, %.0f)" % ((cr_name if kind == "c" else go_name).get(e, "?"), xp, yp)
            L, R, T, B = 0, 0, 0, 0
        else:
            L, R, T, B = bounds[zone]
        for kind, e in starters.get(qid, []) if zone in bounds else []:
            for m, x, y in spawns.get((kind, e), []):
                if m != zones[zone][1]:
                    continue
                xp, yp = (L - y) / (L - R) * 100, (T - x) / (T - B) * 100
                if 0 <= xp <= 100 and 0 <= yp <= 100:
                    return "%s (%.0f, %.0f)" % ((cr_name if kind == "c" else go_name).get(e, "?"), xp, yp)
        for kind, e in starters.get(qid, []):
            return (cr_name if kind == "c" else go_name).get(e, "")
        if qid in qg and qid not in item_start:
            n_, z_, x_, y_ = qg[qid]
            return "%s (%.0f, %.0f)" % (n_, x_, y_)
        # no NPC or object gives this quest: name what does (an item); the name only, the place is the grey line under it (the map position)
        if qid in item_start:
            return item_start[qid] + " (item)"
        if zone in SEASON_ZONES:   # a holiday quest with no giver row in the quest tables: say which event
            return "Given during %s" % SEASON_ZONES[zone]
        if qid in RIDING_PAMPHLET_RACES:
            return "Riding Training Pamphlet (arrives in the mail)"
        return "Unknown giver"
    same_q = defaultdict(list)   # (title, zone) -> quest ids: a quest the game keeps in two versions
    for r in q_rows:
        same_q[(re.sub(r'\s*\.\.\.$', '', r[1].strip()).lower(), int(r[2]))].append(int(r[0]))
    # the same quest kept once per zone / giver (Report to Kadrak 6541 from the Barrens, 6542 from Stonetalon): same title AND the same quest after it
    # (RewardNextQuest). Doing one of them is doing the other: they are alternatives of each other even though they are filed under different zones
    rnext = {int(a_): int(b_) for a_, b_ in sql("SELECT ID, RewardNextQuest FROM quest_template WHERE RewardNextQuest > 0")}
    same_next = defaultdict(list)
    for r in q_rows:
        if int(r[0]) in rnext:
            same_next[(re.sub(r'\s*\.\.\.$', '', r[1].strip()).lower(), rnext[int(r[0])])].append(int(r[0]))
    locate_z = zone_locator()

    def where_xy(qid, zone):
        # a quest filed under an area with no map rectangle of its own (Blackrock Mountain, the Caverns of Time, ...) still gets the pin of the zone its giver stands in
        L, R, T, B = bounds.get(zone, (0, 0, 0, 0))
        for kind, e in starters.get(qid, []) if zone in bounds else []:
            for m, x, y in spawns.get((kind, e), []):
                if m != zones[zone][1]:
                    continue
                # givers who stand on a border where the filed zone's map rectangle overlaps the real zone: skip so the pin goes to the real one
                if (kind, e) in GIVER_NOT_IN_FILED_ZONE and zones[zone][0] == GIVER_NOT_IN_FILED_ZONE[(kind, e)][0]:
                    continue
                xp, yp = (L - y) / (L - R) * 100, (T - x) / (T - B) * 100
                if 0 <= xp <= 100 and 0 <= yp <= 100:
                    at = zone
                    if not fits(m, x, y, zone):     # this giver is inside a city the zone's map covers: the same giver, on the map of the city
                        at = in_city[(m, x, y)]
                        L2, R2, T2, B2 = bounds[at]
                        xp, yp = (L2 - y) / (L2 - R2) * 100, (T2 - x) / (T2 - B2) * 100
                    c = locate_z.cont(zones[at][1], zones[at][0], xp, yp)
                    ld = locate_z.land(zones[at][1], zones[at][0], xp, yp)
                    return ",pz=%s,px=%.1f,py=%.1f%s%s" % (lua(zones[at][0]), xp, yp, ",cx=%.1f,cy=%.1f" % c if c else "", ",lx=%.1f,ly=%.1f" % ld if ld else "")
        # the giver stands in ANOTHER zone than the one the quest is filed under (Befouled by Satyr is filed under Orgrimmar, Takata Steelblade is in Desolace):
        # pin it on the zone the giver is really in (the zone whose map rectangle holds the spawn closest to its middle)
        best = None
        for kind, e in starters.get(qid, []):
            for m, x, y in spawns.get((kind, e), []):
                for z2, (L2, R2, T2, B2) in bounds.items():
                    if z2 == zone or zones[z2][1] != m:
                        continue
                    xp, yp = (L2 - y) / (L2 - R2) * 100, (T2 - x) / (T2 - B2) * 100
                    if 0 <= xp <= 100 and 0 <= yp <= 100:
                        off = abs(xp - 50) + abs(yp - 50)
                        if best is None or off < best[0]:
                            best = (off, z2, xp, yp, (m, x, y))
        if best:
            _, z2, xp, yp, spot = best
            if not fits(*spot, z2):                 # the same giver, on the map of the city he is in
                z2 = in_city[spot]
                L2, R2, T2, B2 = bounds[z2]
                xp, yp = (L2 - spot[2]) / (L2 - R2) * 100, (T2 - spot[1]) / (T2 - B2) * 100
            c = locate_z.cont(zones[z2][1], zones[z2][0], xp, yp)
            ld = locate_z.land(zones[z2][1], zones[z2][0], xp, yp)
            return ",pz=%s,px=%.1f,py=%.1f%s%s" % (lua(zones[z2][0]), xp, yp, ",cx=%.1f,cy=%.1f" % c if c else "", ",lx=%.1f,ly=%.1f" % ld if ld else "")
        hand_ = QUEST_BY_HAND.get(qid, {}).get("pos")   # a spot given by hand (map, x, y): the Scarab Gong for "Bang a Gong!"
        if hand_:
            best_ = None
            for z2, (L2, R2, T2, B2) in bounds.items():
                if zones[z2][1] != hand_[0] or (len(hand_) > 3 and zones[z2][0] != hand_[3]):   # a 4th value names the zone (rectangles overlap)
                    continue
                xp, yp = (L2 - hand_[2]) / (L2 - R2) * 100, (T2 - hand_[1]) / (T2 - B2) * 100
                if 0 <= xp <= 100 and 0 <= yp <= 100:
                    off_ = abs(xp - 50) + abs(yp - 50)   # map rectangles overlap at the borders: take the zone the spot is deepest in
                    if best_ is None or off_ < best_[0]:
                        best_ = (off_, z2, xp, yp)
            if best_:
                _, z2, xp, yp = best_
                c = locate_z.cont(zones[z2][1], zones[z2][0], xp, yp)
                ld = locate_z.land(zones[z2][1], zones[z2][0], xp, yp)
                return ",pz=%s,px=%.1f,py=%.1f%s%s" % (lua(zones[z2][0]), xp, yp, ",cx=%.1f,cy=%.1f" % c if c else "", ",lx=%.1f,ly=%.1f" % ld if ld else "")
        # an item starts it: the pin goes where the item drops (that is where you begin), on the spawn nearest the middle of all the source's spawns in the zone;
        # when the drop is unknown it falls through to where the quest is handed in
        if qid in item_start and not starters.get(qid):
            cand_ = []
            for kind, e in item_src.get(qid, []):
                for m, x, y in spawns.get((kind, e), []):
                    for z2, (L2, R2, T2, B2) in bounds.items():
                        if zones[z2][1] != m:
                            continue
                        xp, yp = (L2 - y) / (L2 - R2) * 100, (T2 - x) / (T2 - B2) * 100
                        if 0 <= xp <= 100 and 0 <= yp <= 100:
                            cand_.append((z2, xp, yp))
            if not cand_:   # the item is a quest reward (or comes out of one): it is given where that quest is handed in
                for rq_ in item_reward_quests.get(qid, []):
                    for e_ in ends.get(rq_, []):
                        for m, x, y in spawns.get(("c", e_), []):
                            for z2, (L2, R2, T2, B2) in bounds.items():
                                if zones[z2][1] != m:
                                    continue
                                xp, yp = (L2 - y) / (L2 - R2) * 100, (T2 - x) / (T2 - B2) * 100
                                if 0 <= xp <= 100 and 0 <= yp <= 100:
                                    cand_.append((z2, xp, yp))
            best_ = None
            if cand_:
                zsel = zone if any(c_[0] == zone for c_ in cand_) else max({c_[0] for c_ in cand_}, key=lambda z_: sum(1 for c_ in cand_ if c_[0] == z_))
                pts_ = [c_ for c_ in cand_ if c_[0] == zsel]
                mx_, my_ = sum(c_[1] for c_ in pts_) / len(pts_), sum(c_[2] for c_ in pts_) / len(pts_)
                _, z2, xp, yp = min((abs(c_[1] - mx_) + abs(c_[2] - my_), c_[0], c_[1], c_[2]) for c_ in pts_)
                best_ = (0, z2, xp, yp)
            if best_:
                _, z2, xp, yp = best_
                c = locate_z.cont(zones[z2][1], zones[z2][0], xp, yp)
                ld = locate_z.land(zones[z2][1], zones[z2][0], xp, yp)
                return ",pz=%s,px=%.1f,py=%.1f%s%s" % (lua(zones[z2][0]), xp, yp, ",cx=%.1f,cy=%.1f" % c if c else "", ",lx=%.1f,ly=%.1f" % ld if ld else "")
        ins = inside_instance(qid)
        door_ = ENTRANCE_POS.get(ins[0]) if ins else None
        if door_:   # the giver stands inside an instance: pin the dungeon's door on the world map, the dungeon's name is the grey line under the giver (gw)
            best_ = None
            for z2, (L2, R2, T2, B2) in bounds.items():
                if zones[z2][1] != door_[0]:
                    continue
                xp, yp = (L2 - door_[2]) / (L2 - R2) * 100, (T2 - door_[1]) / (T2 - B2) * 100
                if 0 <= xp <= 100 and 0 <= yp <= 100:
                    off_ = max(abs(xp - 50), abs(yp - 50))
                    if best_ is None or off_ < best_[0]:
                        best_ = (off_, z2, xp, yp)
            if best_:
                _, z2, xp, yp = best_
                c = locate_z.cont(zones[z2][1], zones[z2][0], xp, yp)
                ld = locate_z.land(zones[z2][1], zones[z2][0], xp, yp)
                return ",pz=%s,px=%.1f,py=%.1f%s%s,gw=%s" % (lua(zones[z2][0]), xp, yp, ",cx=%.1f,cy=%.1f" % c if c else "", ",lx=%.1f,ly=%.1f" % ld if ld else "", lua(inst_map_name[ins[0]]))
        if not starters.get(qid) and qid in qg and qid not in item_start:   # the stock giver (EveryQuest_QuestGivers)
            _, z_, xp, yp = qg[qid]
            c = locate_z.cont(zones[z_][1], zones[z_][0], xp, yp)
            ld = locate_z.land(zones[z_][1], zones[z_][0], xp, yp)
            return ",pz=%s,px=%.1f,py=%.1f%s%s" % (lua(zones[z_][0]), xp, yp, ",cx=%.1f,cy=%.1f" % c if c else "", ",lx=%.1f,ly=%.1f" % ld if ld else "")
        if qid in item_start and not starters.get(qid):
            # an item starts it and nothing says where the item comes from: no marker (a hand-in or a guess would send you to someone who has nothing for you)
            return ""
        if not starters.get(qid) and zone in bounds:   # nobody gives it: put the pin where it is handed in
            sp = ender_spot(qid, zone)
            if sp:
                xp, yp = sp[1], sp[2]
                c = locate_z.cont(zones[zone][1], zones[zone][0], xp, yp)
                ld = locate_z.land(zones[zone][1], zones[zone][0], xp, yp)
                return ",pz=%s,px=%.1f,py=%.1f%s%s" % (lua(zones[zone][0]), xp, yp, ",cx=%.1f,cy=%.1f" % c if c else "", ",lx=%.1f,ly=%.1f" % ld if ld else "")
        return ""
    # quests nothing in the database can start (no giver, no starting item, no earlier quest that leads to them) and that have no real level: left-over
    # Cataclysm quests (Tablets of the Earth, Twilight's Hammer, ...)
    roots = {int(r[0]) for r in sql("SELECT quest FROM creature_queststarter")} | {int(r[0]) for r in sql("SELECT quest FROM gameobject_queststarter")} \
        | {int(r[0]) for r in sql("SELECT startquest FROM item_template WHERE startquest > 0")}
    parents = defaultdict(set)
    for q_, p_ in prev_pairs():
        parents[int(q_)].add(int(p_))
    for q_, n_ in sql("SELECT ID, NextQuestID FROM quest_template_addon WHERE NextQuestID > 0"):
        parents[int(n_)].add(int(q_))
    for q_, n_ in sql("SELECT ID, RewardNextQuest FROM quest_template WHERE RewardNextQuest > 0"):
        parents[int(n_)].add(int(q_))
    for r_ in q_rows:   # a quest's PrevQuestID is its parent too (Gerenzo's Orders 1092 comes after 1090)
        if int(r_[8]) > 0:
            parents[int(r_[0])].add(int(r_[8]))
    _anc = {}
    def ancestors(q_):
        if q_ not in _anc:
            seen, todo = set(), list(parents.get(q_, ()))
            while todo:
                x_ = todo.pop()
                if x_ not in seen and x_ != q_:
                    seen.add(x_)
                    todo.extend(parents.get(x_, ()))
            _anc[q_] = seen
        return _anc[q_]
    for k_ in list(parents):   # a quest that is not listed is no step of any chain
        if k_ in SKIP_QUESTS:
            del parents[k_]
        else:
            parents[k_] -= SKIP_QUESTS
    def related(a_, b_):
        # one is a step in front of the other, however many steps apart (Captain Sanders' Hidden Treasure 136 -> 138 -> 139 -> 140): two quests with the same
        # title in one zone are then a CHAIN (get the ore, deliver the ore), not two versions
        return b_ in ancestors(a_) or a_ in ancestors(b_)
    obtainable, changed = set(roots), True
    while changed:
        changed = False
        for q_, ps in parents.items():
            if q_ not in obtainable and any(p_ in obtainable for p_ in ps):
                obtainable.add(q_)
                changed = True
    zone_skill = {int(r[0]): int(r[1]) for r in sql("SELECT ID, RequiredSkillID FROM quest_template_addon WHERE RequiredSkillID > 0")}
    # (groups with one title only are left out below: Northern Cooking, Gem Perfection ... are dailies, not a specialty)
    excl_group = {int(a_): int(b_) for a_, b_ in sql("SELECT ID, ExclusiveGroup FROM quest_template_addon WHERE ExclusiveGroup > 0")}   # profession quests that exclude each other (the choice of a specialty)
    xg_titles = defaultdict(set)   # a real choice has different titles in its group (a daily has the same title every time)
    for r_ in q_rows:
        if int(r_[0]) in excl_group:
            xg_titles[excl_group[int(r_[0])]].add(r_[1].strip().lower())
    # the same quest kept once per giver / city (The Ashenvale Hunt 235 Orgrimmar, 742 Thunder Bluff, 6382 Barrens): same title AND the same positive
    # ExclusiveGroup, so doing one shuts the others out. They are alternatives of each other even though they are filed under different zones.
    # (A group whose titles differ is a real choice, e.g. a profession specialty, and is left alone.)
    xg_same = defaultdict(list)
    for r_ in q_rows:
        if int(r_[0]) in excl_group:
            xg_same[(re.sub(r'\s*\.\.\.$', '', r_[1].strip()).lower(), excl_group[int(r_[0])])].append(int(r_[0]))
    # an either / or with DIFFERENT titles (Get the Gnomes Drunk / Get the Goblins Drunk: same ExclusiveGroup, doing one shuts out the other): each is an alternative of
    # the other (the chain panel and the "done" of a step use that). Profession specialties (TRADE_SORTS) are NOT. Every real choice (different titles) also gets xg=: once you
    # took one (done or in your log) the journal HIDES the others and what follows them (the Anachronos paths in Tanaris: Protector / Conqueror / Invoker).
    xg_all = defaultdict(list)
    for r_ in q_rows:
        if int(r_[0]) in excl_group and int(r_[0]) not in SKIP_QUESTS and int(r_[2]) not in TRADE_SORTS:
            xg_all[excl_group[int(r_[0])]].append(int(r_[0]))
    byzone = defaultdict(list)
    for r in q_rows:
        if int(r[0]) in SKIP_QUESTS or int(r[0]) in COLLECTORS_VOUCHER_QUESTS:
            continue
        if int(r[2]) in BG_SORTS:
            if int(r[0]) not in obtainable or int(r[0]) in dead_quests():
                continue   # a battleground quest is listed when something (a giver, an item, an earlier quest) can give it
        elif int(r[0]) in season_of:
            pass   # seasonal quests are always listed (EveryQuest and the obtainable check do not know most of them)
        elif eq_zone:
            if int(r[0]) not in eq_zone and int(r[0]) not in QUEST_BY_HAND:   # EveryQuest (the stock quest list) does not know it: not a quest of this game (Cataclysm leftovers, test quests, ...)
                continue
        elif (int(r[4]) <= 0 and int(r[0]) not in obtainable) or int(r[0]) in dead_quests():
            continue
        qid, ttl, zone = int(r[0]), r[1], int(r[2])
        if QUEST_BY_HAND.get(qid, {}).get("zone"):   # filed under a dungeon (not a zone of the journal): list it under the zone of the dungeon's door
            zone = next((z_ for z_, v_ in zones.items() if v_[0] == QUEST_BY_HAND[qid]["zone"]), zone)
        if (zone not in zones and zone not in TRADE_SORTS and zone not in SEASON_ZONES and zone not in CLASS_SORTS and zone not in BG_SORTS) or (((int(r[6]) & 4096) or (int(r[10]) & 1)) and qid not in REPEATABLE_STEPS and zone not in SEASON_ZONES and zone not in BG_SORTS) or not ttl or re.search(r'^<|^\[|<[^>]*>|unused|deprecated|\bDNT\b|\bTEST\b|zzold|\(old\)|\breuse\b|\bPH\b|\bobsolete\b|\bflag\b|\bCOPY\b|DEPR[A-Z]*|\bToWoW\b|^[\W_]+$', ttl, re.I) \
                or re.search(r'\[PLACEHOLDER\]|<[A-Z ]{3,}>|\bTODO\b', r[21] if len(r) > 21 else '', re.I):
            continue
        if qid in RIDING_PAMPHLET_RACES:
            continue   # hide the "Learn to Ride" pamphlet quests (item / mail started, no giver, only for some races)
        if zone in SEASON_ZONES and where(qid, zone).startswith("Given during"):
            continue   # a holiday quest nobody is known to give (no giver in the database or in EveryQuest_QuestGivers): hidden for now
        prev, nxt = int(r[8]), int(r[9])
        rewards = [int(x) for x in r[11:21] if int(x)]
        byzone[zone].append("{id=%d,t=%s,l=%d,a=%d,rm=%d,cm=%d,f=%d,alt={%s}%s%s,g=%s,pre=%s,fol=%s,obj=%s,r={%s}}" % (
            qid, lua(ttl), int(r[4]), int(r[3]), int(r[5]), int(r[7]), qside.get(qid, 0), ",".join(str(a) for a in dict.fromkeys(same_q.get((re.sub(r'\s*\.\.\.$', '', ttl.strip()).lower(), zone), []) + (same_next.get((re.sub(r'\s*\.\.\.$', '', ttl.strip()).lower(), rnext[qid]), []) if qid in rnext else []) + (xg_same.get((re.sub(r'\s*\.\.\.$', '', ttl.strip()).lower(), excl_group[qid]), []) if qid in excl_group else []) + (xg_all.get(excl_group[qid], []) if qid in excl_group and zone not in TRADE_SORTS else [])) if a != qid and not related(qid, a)), ((",sk=%d" % zone_skill[qid]) if qid in zone_skill else "") + (",xg=%d" % excl_group[qid] if qid in excl_group and len(xg_titles[excl_group[qid]]) > 1 else ""), (lambda w_: w_ + turn_in(qid, zone, w_, starters.get(qid, [])))(where_xy(qid, zone)), lua(QUEST_BY_HAND.get(qid, {}).get("g") or where(qid, zone)),
            lua(title.get(prev, "") if prev > 0 else ""), lua(title.get(nxt, "") if nxt > 0 else ""), lua(QUEST_BY_HAND.get(qid, {}).get("obj") or objectives(r[0], r[21] if len(r) > 21 else "")), ",".join(str(x) for x in rewards)))
        if qid in item_start and not starters.get(qid) and "note" not in QUEST_BY_HAND.get(qid, {}) and zone not in SEASON_ZONES:   # an item starts it: say so, say where it comes from and what the marker shows
            _src = [cr_name.get(e_, "") for k_, e_ in item_src.get(qid, []) if k_ == "c"] + [go_name.get(e_, "") for k_, e_ in item_src.get(qid, []) if k_ == "g"]
            _src = list(dict.fromkeys(n_ for n_ in _src if n_))
            _drop = (("It comes from " + ", ".join(_src[:3]) + (" and others" if len(_src) > 3 else "") + ".") if _src else (("The item is a reward of the quest \"%s\", or comes out of one of its rewards." % item_reward_of[qid]) if qid in item_reward_of else "The server data does not say where the item comes from."))
            _where = "The marker shows one place you can get the item." if any(spawns.get(k_) for k_ in item_src.get(qid, [])) else ("The marker shows where that quest is handed in." if not _src and qid in item_reward_of and item_reward_quests.get(qid) else ("There is no marker for it." if not _src and qid not in item_reward_of else ""))
            if _src:
                _drop += chance_text([drop_chance.get((qid, k_, e_)) for k_, e_ in item_src[qid]])
            QUEST_BY_HAND.setdefault(qid, {})["note"] = "This quest starts from an item (%s), not from an NPC. %s %s" % (item_start[qid], _drop, _where)
        _multi = all_of_note(qid, QUEST_BY_HAND.get(qid, {}).get("note", ""))
        if _multi:
            _h = QUEST_BY_HAND.setdefault(qid, {})
            _h["note"] = ((_h.get("note", "") + " ") if _h.get("note") else "") + _multi
        if qid in never_offered():
            _h = QUEST_BY_HAND.setdefault(qid, {})
            _h["un"] = True
            _h.setdefault("note", NEVER_NOTE)
        if qid in QUEST_BY_HAND:
            _s = byzone[zone][-1]
            _i = _s.rfind(",r={")
            _extra = (",un=1" if QUEST_BY_HAND[qid].get("un") else "") + (",note=" + lua(QUEST_BY_HAND[qid]["note"]) if QUEST_BY_HAND[qid].get("note") else "")
            byzone[zone][-1] = _s[:_i] + _extra + _s[_i:]
        byzone[zone].append(("lvl", int(r[3]) or int(r[4])))
    # a place to send you for EVERY quest of a chain, also the ones the journal hides or cannot pin: "show on map" marks where the next step of a chain is picked up.
    # Order: the giver's own spawn (any zone) / door of the dungeon he stands in / stock giver list; else where the PREVIOUS step is handed in (a chain
    # usually goes on with the NPC you just reported to); else where this quest itself is handed in.
    def pin_at(entries, exclude_zone=None):
        best = None
        for e in entries:
            for m, x, y in spawns.get(("c", e), []):
                for z2, (L2, R2, T2, B2) in bounds.items():
                    if zones[z2][1] != m:
                        continue
                    xp, yp = (L2 - y) / (L2 - R2) * 100, (T2 - x) / (T2 - B2) * 100
                    if 0 <= xp <= 100 and 0 <= yp <= 100 and fits(m, x, y, z2):
                        off = abs(xp - 50) + abs(yp - 50)
                        if best is None or off < best[0]:
                            best = (off, z2, xp, yp)
        if not best:
            return ""
        _, z2, xp, yp = best
        c = locate_z.cont(zones[z2][1], zones[z2][0], xp, yp)
        ld = locate_z.land(zones[z2][1], zones[z2][0], xp, yp)
        return ",pz=%s,px=%.1f,py=%.1f%s%s" % (lua(zones[z2][0]), xp, yp, ",cx=%.1f,cy=%.1f" % c if c else "", ",lx=%.1f,ly=%.1f" % ld if ld else "")
    name_entries = defaultdict(list)
    for e_, n_ in cr_name.items():
        name_entries[n_].append(e_)
    CHAIN_PINS.clear()
    for r in q_rows:
        q_ = int(r[0])
        pin_ = where_xy(q_, 0)
        if not pin_:   # the giver has no spawn of his own (a phased / scripted copy): another creature with the same name that does
            nm_ = {cr_name.get(e_, "") for k_, e_ in starters.get(q_, []) if k_ == "c"} - {""}
            pin_ = pin_at([e_ for n_ in nm_ for e_ in name_entries.get(n_, []) if spawns.get(("c", e_))])
        if not pin_ and q_ not in item_start:
            for pq_ in ([prevq[q_]] if q_ in prevq else []) + sorted(parents.get(q_, ())):
                pin_ = pin_at(ends.get(pq_, []))
                if pin_:
                    break
        if not pin_ and q_ not in item_start:
            pin_ = pin_at(ends.get(q_, []))
        if pin_:
            CHAIN_PINS[q_] = pin_
    lines = ["-- GENERATED by tools/make-lore-master-data.py from the server's quest_template (+ quest_template_addon), creature / gameobject starters and AreaTable / WorldMapArea.dbc. Do not edit by hand.",
             "-- LM_Zones = { { id, name, map, lvl = typical level (median of the quests' minimum levels), quests = { {id, t=title, l=level, a=min level, rm=race mask (0 all), cm=class mask (0 all), f=faction (0 both, 1 Alliance, 2 Horde), g=giver (x, y on the zone map), pre, fol, obj, r={reward ids}} } } }",
             "LM_Zones = {"]
    zl = []
    for zone, items in byzone.items():
        quests = [i for i in items if isinstance(i, str)]
        lv = sorted(i[1] for i in items if not isinstance(i, str))
        zl.append((0 if zone < 0 or zone in BG_SORTS else (lv[len(lv) // 2] if lv else 0), BG_SORTS[zone][0] if zone in BG_SORTS else SEASON_ZONES[zone] if zone in SEASON_ZONES else (CLASS_SORTS[zone][0] if zone in CLASS_SORTS else TRADE_SORTS[zone] if zone < 0 else zones[zone][0]), zone, quests))
    for lvl, name, zone, quests in sorted(zl):
        if zone in BG_SORTS:   # a battleground: its quests under its own name, listed after everything else
            lines.append("{id=%d,name=%s,bg=1,so=%d,map=-1,lvl=0,quests={\n%s}}," % (zone, lua(name), BG_SORTS[zone][1], ",\n".join(quests)))
            continue
        if zone < 0:   # a profession: its quests are listed under the name of the skill, only for characters that have it; a season: always listed
            sd_ = SEASON_DATES.get(name) if zone in SEASON_ZONES else None
            kind_ = ("class=%d" % CLASS_SORTS[zone][1]) if zone in CLASS_SORTS else ("season=1" if zone in SEASON_ZONES else "trade=1")
            lines.append("{id=%d,name=%s,%s%s,map=-1,lvl=0,quests={\n%s}}," % (zone, lua(name), kind_, (",so=%d,dt=%s" % (sd_[0], lua(sd_[1]))) if sd_ else "", ",\n".join(quests)))
            continue
        lines.append("{id=%d,name=%s%s,map=%d,lvl=%d,quests={\n%s}}," % (zone, lua(short_zone(name)), (",zn=" + lua(name)) if short_zone(name) != name else "", zones[zone][1], lvl, ",\n".join(quests)))
    lines.append("}")
    # the server refuses a quest for good once the quest it leads to is started or done (Player::SatisfyQuestNextChain: RewardNextQuest; SatisfyQuestBreadcrumb: BreadcrumbForQuestId)
    closed_by = defaultdict(list)
    for q_, n_, b_, rep_ in sql("SELECT q.ID, q.RewardNextQuest, IFNULL(a.BreadcrumbForQuestId, 0), IFNULL((n.Flags & 4096) OR (IFNULL(na.SpecialFlags, 0) & 1), 0) FROM quest_template q LEFT JOIN quest_template_addon a ON a.ID = q.ID "
                                "LEFT JOIN quest_template n ON n.ID = q.RewardNextQuest LEFT JOIN quest_template_addon na ON na.ID = n.ID WHERE q.RewardNextQuest > 0 OR a.BreadcrumbForQuestId > 0"):
        for x_ in ([int(n_)] if int(n_) > 0 and rep_ == "0" else []) + ([int(b_)] if int(b_) > 0 else []):   # a finished repeatable quest does not count as done
            if x_ in title and x_ != int(q_) and x_ not in season_of and x_ not in closed_by[int(q_)]:   # a holiday quest opens again next year
                closed_by[int(q_)].append(x_)
    lines.append("-- LM_ClosedBy[quest] = { quests }: once one of these is in your log or done, the server no longer gives you the quest")
    lines.append("LM_ClosedBy = {" + ",".join("[%d]={%s}" % (q_, ",".join(map(str, v_))) for q_, v_ in sorted(closed_by.items()) if v_) + "}")
    open(OUT_ZONES, "w", encoding="utf8").write("\n".join(lines) + "\n")
    print("wrote %s: %d zones, %d quests" % (os.path.relpath(OUT_ZONES), len(zl), sum(len(z[3]) for z in zl)))


ATLAS_MAP_OVERRIDES = {"TempestKeepTheEye": [550], "TempestKeepArcatraz": [552],
                       "HCEnt": [540, 542, 543, 544], "CoilfangReservoirEnt": [545, 546, 547, 548], "CoTEnt": [269, 534, 560, 595]}   # Atlas map key -> map id, where the names do not say


def atlas_maps(inst_names):
    """-> {map id: [ {key, label, legend = [lines]} ]} from the Atlas addon: its instance map images and their numbered legends (boss / area numbers on the
    map). inst_names = {map id: our instance name}. The images are copied into the addon (Maps/<key>.blp)."""
    base = os.path.join(ATLAS, "Atlas")
    src = open(os.path.join(base, "AtlasMaps.lua"), encoding="utf8", errors="replace").read()
    starts = [(m.start(), m.group(1)) for m in re.finditer(r"^\t(\w+) = \{", src, re.M)]
    area_rows, _ = dbc("AreaTable.dbc")
    area_map = {r[0]: r[1] for r in area_rows}
    norm = lambda t: re.sub(r"[^a-z0-9]", "", t.lower())
    string = re.compile(r'"((?:[^"\\]|\\.)*)"')
    out = defaultdict(list)
    unmatched = []
    for i, (pos, key) in enumerate(starts):
        block = src[pos:starts[i + 1][0] if i + 1 < len(starts) else len(src)]
        if not os.path.exists(os.path.join(base, "Images", "Maps", key + ".blp")):
            continue
        zn = re.search(r"ZoneName = \{(.*?)(?:, (\d+))? \}", block)
        if not zn:
            continue
        pieces = re.findall(r'\["([^"]+)"\]', zn.group(1))
        label = pieces[-1] if len(pieces) > 1 else (pieces[0] if pieces else key)
        if len(pieces) > 1 and pieces[0] in pieces[-1]:
            label = pieces[-1]
        # the instance(s) this map belongs to: by the map the area is on, else by name (entrance maps and wings name the instance)
        aid = int(zn.group(2)) if zn.group(2) else 0
        mids = [area_map.get(aid)] if area_map.get(aid) in inst_names else []
        if not mids:
            nl, n0, nk = norm(label), norm(pieces[0]) if pieces else "", norm(re.sub(r"Ent$", "", key))
            for mid, nm_ in inst_names.items():
                nn = norm(nm_)
                if key.endswith("Ent"):   # an entrance map serves every instance behind that door (Hellfire Citadel: three dungeons)
                    ok = any(t and len(t) >= 6 and nn.startswith(t) for t in (n0, nk))
                else:
                    ok = nn in (nl, n0, nk) or (len(nl) >= 6 and nn.endswith(nl))
                if ok:
                    mids.append(mid)
        if key in ATLAS_MAP_OVERRIDES:
            mids = list(ATLAS_MAP_OVERRIDES[key])
        if not mids:
            unmatched.append(key)
            continue
        legend = []
        body = block[block.index("\n", block.index("Acronym")) :] if "Acronym" in block else block
        for em in re.finditer(r"^\t\t\{ (.*?) \};", body, re.M):
            expr = re.split(r",\s*(?:NPC|OBJECT|ZONE|ITEM|RARE)\b", em.group(1))[0]
            text = "".join(string.findall(expr)).replace("\\'", "'")
            text = re.sub(r"^\s*", "", text) if "INDENT" not in expr[:25] else "   " + text.strip()
            if text.strip():
                legend.append(text)
        for mid in mids:
            out[mid].append({"key": key, "label": label, "legend": legend})
    if unmatched:
        print("Atlas maps with no instance:", ", ".join(unmatched))
    # entrances first
    for mid in out:
        out[mid].sort(key=lambda d: (0 if d["key"].endswith("Ent") else 1))
    return out


def write_chains():
    """Chains.lua: for every quest of the addon that belongs to a chain, the whole chain in order (earlier quests first) with each step's title and where
    its giver is, so the journal can show which step you are on. The links come from PrevQuestID / NextQuestID / RewardNextQuest."""
    area_rows, area_s = dbc("AreaTable.dbc")
    area_name = {r[0]: area_s(r[11]) for r in area_rows}
    parents, children = defaultdict(set), defaultdict(set)
    prevq = {q_: abs(p_) for q_, p_ in prev_pairs("PrevQuestID <> 0")}
    def link(a, b):
        if a and b and a != b and a not in SKIP_QUESTS and b not in SKIP_QUESTS:   # a quest that is not listed is no step of a chain
            parents[b].add(a)
            children[a].add(b)
    # a quest that has a prerequisite follows exactly that quest. "Offered after" links (NextQuestID / RewardNextQuest) only count when the quest they
    # point at has no prerequisite of its own: otherwise it belongs to another chain (Kirtonos the Herald is not a step after Krastinov's Bag)
    for b, a in prevq.items():
        link(a, b)
    for q_, n_ in sql("SELECT ID, NextQuestID FROM quest_template_addon WHERE NextQuestID > 0"):
        if prevq.get(int(n_), 0) in (0, int(q_)):
            link(int(q_), int(n_))
    for q_, n_ in sql("SELECT ID, RewardNextQuest FROM quest_template WHERE RewardNextQuest > 0"):
        if prevq.get(int(n_), 0) in (0, int(q_)):
            link(int(q_), int(n_))
    # ONE correction to that, found with 11204 "Return to Krog". The game accepts ANY of: the quest's own PrevQuestID, or any quest whose NextQuestID points at it
    # (ObjectMgr.cpp "fill additional data stores", Player::SatisfyQuestPreviousQuest). When the PrevQuestID has nothing behind it (that prerequisite does not itself
    # name the quest, and it is not the same NPC / object that takes it in and gives the next one) and ANOTHER quest names it with NextQuestID, the journal follows that
    # other quest, but only if its history is longer (1276 The Black Shield, a 5 step chain, against 1273 Questioning Reethe, 2 steps). A short shortcut never cuts a long
    # chain short (The Agony and the Darkness stays at the end of its 14 steps, not after the one step Vile Plans). Decided from the world DB alone, for every player.
    named_by = defaultdict(set)   # quest -> the quests that name it with NextQuestID
    for q_, n_ in sql("SELECT ID, NextQuestID FROM quest_template_addon WHERE NextQuestID > 0"):
        named_by[int(n_)].add(int(q_))
    ends, starts = defaultdict(set), defaultdict(set)   # who takes a quest in / gives it out
    for kind, tab in (("c", "creature"), ("g", "gameobject")):
        for e_, q_ in sql("SELECT id, quest FROM %s_questender" % tab):
            ends[int(q_)].add((kind, int(e_)))
        for e_, q_ in sql("SELECT id, quest FROM %s_queststarter" % tab):
            starts[int(q_)].add((kind, int(e_)))
    depth_memo = {}
    def depth(x):
        """quests leading up to x along its longest way in, x included"""
        if x not in depth_memo:
            depth_memo[x] = 1   # a cycle in the data stops here
            depth_memo[x] = 1 + max((depth(p) for p in parents.get(x, ()) if p != x), default=0)
        return depth_memo[x]
    switch = {}
    for b, p_ in sorted(prevq.items()):
        if p_ in named_by.get(b, ()) or ends.get(p_, set()) & starts.get(b, set()):
            continue   # the prerequisite is backed up: p names b, or the same NPC / object hands over
        rivals = [n for n in named_by.get(b, ()) if n != p_ and n not in SKIP_QUESTS]
        best = max(rivals, key=lambda n: (depth(n), -n), default=None)
        if best is not None and depth(best) > depth(p_):
            switch[b] = (p_, best)
    for b, (p_, best) in sorted(switch.items()):   # applied only after all were decided, so the depths above are those of the plain graph
        children[p_].discard(b)
        parents[b].discard(p_)
        link(best, b)
        prevq[b] = best
    print("chains: %d unbacked PrevQuestID links replaced by a longer NextQuestID way in: %s" % (len(switch), sorted(switch)))
    masks = {int(r[0]): (int(r[1]), int(r[2])) for r in sql("SELECT q.ID, q.AllowableRaces, IFNULL(a.AllowableClasses, 0) FROM quest_template q LEFT JOIN quest_template_addon a ON a.ID = q.ID")}
    title = {int(r[0]): r[1] for r in sql("SELECT ID, LogTitle FROM quest_template")}
    cname = {int(r[0]): r[1] for r in sql("SELECT entry, name FROM creature_template")}
    gname = {int(r[0]): r[1] for r in sql("SELECT entry, name FROM gameobject_template")}
    locate = zone_locator()
    cpos, gpos = {}, {}   # entry -> where the first spawn is: "Zone (x, y)"
    def place(m, x, y):
        zn, xp, yp = locate.xy(m, x, y)
        return "%s (%.0f, %.0f)" % (zn, xp, yp) if zn else ""
    for e, m, x, y in sql("SELECT id, map, position_x, position_y FROM creature WHERE map IN (0,1,530,571) ORDER BY guid DESC"):
        cpos[int(e)] = (int(m), float(x), float(y))
    for e, m, x, y in sql("SELECT id, map, position_x, position_y FROM gameobject WHERE map IN (0,1,530,571) ORDER BY guid DESC"):
        gpos[int(e)] = (int(m), float(x), float(y))
    giver = {}
    for e, q in sql("SELECT id, quest FROM creature_queststarter"):
        giver.setdefault(int(q), (cname.get(int(e), ""), place(*cpos[int(e)]) if int(e) in cpos else ""))
    for e, q in sql("SELECT id, quest FROM gameobject_queststarter"):
        giver.setdefault(int(q), (gname.get(int(e), ""), place(*gpos[int(e)]) if int(e) in gpos else ""))
    for it, nm_ in sql("SELECT startquest, name FROM item_template WHERE startquest > 0"):
        giver.setdefault(int(it), (nm_ + " (item)", ""))
    # a quest given by a different NPC per faction (Theldurin the Lost: Gerrig Bonegrip in Ironforge / Zaruk in Arathi): the journal shows the one of your faction
    ft_rows, _ = dbc("FactionTemplate.dbc")
    ft_enemy = {r[0]: r[5] for r in ft_rows}   # enemyGroup: 2 = Alliance, 4 = Horde
    cr_faction = {int(r[0]): int(r[1]) for r in sql("SELECT entry, faction FROM creature_template")}
    def side(e):
        en = ft_enemy.get(cr_faction.get(e, 0), 0)
        return 1 if en & 4 and not en & 2 else 2 if en & 2 and not en & 4 else 0   # 1 = Alliance creature, 2 = Horde creature
    giver_side = defaultdict(dict)
    for e, q in sql("SELECT id, quest FROM creature_queststarter"):
        if side(int(e)) and int(e) in cpos:
            giver_side[int(q)].setdefault(side(int(e)), (cname.get(int(e), ""), place(*cpos[int(e)])))
    wanted = set()
    haspin = set()
    for fn in (OUT, OUT_ZONES):
        txt = open(fn, encoding="utf8").read()
        haspin |= {int(m_.group(1)) for m_ in re.finditer(r"^\{id=(\d+),t=.*?,(?:pz|im)=", txt, re.M)}
        wanted |= {int(x) for x in re.findall(r"[{,]id=(\d+),t=", txt)}
        for m in re.findall(r"alt=\{([0-9,]+)\}", txt):
            wanted |= {int(x) for x in m.split(",") if x}
    def chain_of(x):
        up, cur, seen = [], x, {x}
        while parents.get(cur):
            cand = {prevq[cur]} if cur in prevq else parents[cur]   # a quest with a prerequisite has exactly one way in
            nxt = min((p for p in cand if p not in seen), default=None)
            if nxt is None:
                break
            up.append(nxt); seen.add(nxt); cur = nxt
        down, cur = [], x
        while children.get(cur):
            nxt = min((c for c in children[cur] if c not in seen), key=lambda c: (prevq.get(c, 0) != cur, c), default=None)
            if nxt is None:
                break
            down.append(nxt); seen.add(nxt); cur = nxt
        return list(reversed(up)) + [x] + down
    xgrp = {int(a_): int(b_) for a_, b_ in sql("SELECT ID, ExclusiveGroup FROM quest_template_addon WHERE ExclusiveGroup > 0")}
    def variants(y):
        """the quests that are the same step: (1) the other faction's version, the same quests before and after and race masks that do not overlap (Myzrael's Allies
        653 / 688); (2) the other half of an either / or, the same quests before and after and the same positive ExclusiveGroup (Get the Gnomes Drunk 1120 / Get the
        Goblins Drunk 1121: doing one shuts out the other, both lead to Report Back to Fizzlebub)"""
        ry = masks.get(y, (0, 0))[0]
        out = {y}
        sib = set()
        for pz in parents.get(y, ()):
            sib |= children.get(pz, set())
        for cz in children.get(y, ()):
            sib |= parents.get(cz, set())
        for z in sib:
            if z == y or parents.get(z, set()) != parents.get(y, set()) or children.get(z, set()) != children.get(y, set()):
                continue
            rz = masks.get(z, (0, 0))[0]
            if (ry and rz and not rz & ry) or (xgrp.get(y) and xgrp.get(y) == xgrp.get(z)):
                out.add(z)
        return tuple(sorted(out))
    chains, index, members = [], {}, {}
    for x in sorted(wanted):
        c = chain_of(x)
        if len(c) < 2:
            continue
        steps = [variants(y) for y in c]
        key = tuple(steps)
        if key not in index:
            index[key] = len(chains) + 1
            chains.append(steps)
        members[x] = index[key]
        for st in steps:
            for y in st:
                members.setdefault(y, index[key])
    used = {y for c in chains for st in c for y in st}
    lines = ["-- GENERATED by tools/make-lore-master-data.py. Do not edit by hand.",
             "-- LM_Chains = { { step, ... } } (first quest first; a step is a quest id, or { ids } = the same step for other races / factions), LM_ChainOf[quest id] = index into LM_Chains, LM_ChainInfo[quest id] = { t = title, g = giver, z = where, gh / zh = the Horde giver where the Alliance one is g / z, rm = race mask, cm = class mask }",
             "LM_Chains = {"]
    lines += ["{%s}," % ",".join(str(st[0]) if len(st) == 1 else "{%s}" % ",".join(str(y) for y in st) for st in c) for c in chains]
    lines.append("}\nLM_ChainOf = {")
    lines += ["[%d]=%d," % (k, v) for k, v in sorted(members.items())]
    lines.append("}\nLM_ChainInfo = {")
    for y in sorted(used):
        g, z = giver.get(y, ("", ""))
        rm_, cm_ = masks.get(y, (0, 0))
        gs = giver_side.get(y, {})
        if 1 in gs and 2 in gs:   # one giver per faction: g / z = the Alliance one, gh / zh = the Horde one
            (g, z), horde = gs[1], ',gh=%s,zh=%s' % (lua(gs[2][0]), lua(gs[2][1]))
        else:
            horde = ""
        pin_ = CHAIN_PINS.get(y, "") if y not in haspin else ""   # only for steps the journal has no pin for (the addon uses it when the step's own record has none)
        lines.append("[%d]={t=%s,g=%s,z=%s%s%s%s%s}," % (y, lua(title.get(y, "?")), lua(g), lua(z), horde, ",rm=%d" % rm_ if rm_ else "", ",cm=%d" % cm_ if cm_ else "", pin_))
    lines.append("}")
    path = os.path.join(os.path.dirname(OUT), "Chains.lua")
    open(path, "w", encoding="utf8").write("\n".join(lines) + "\n")
    print("wrote %s: %d chains, %d quests in them" % (os.path.relpath(path), len(chains), len(used)))


def write_reps():
    """Reps.lua: the reputation rules of the quests in Zones.lua / Data.lua. "min" / "max": to take the quest, "end": to hand it in. A quest whose givers all
    belong to a faction that starts below Neutral gets a "min" of 0 (they do not talk to you before that). The addon shows a rule only while it is in the way."""
    listed = set()
    for fn in (OUT, OUT_ZONES):
        listed |= {int(x) for x in re.findall(r'\{id=(\d+),t="', open(fn, encoding="utf8").read())}
    fac_rows, fs = dbc("Faction.dbc")
    fac = {r[0]: r for r in fac_rows}
    signed = lambda v: v - 2 ** 32 if v >= 2 ** 31 else v
    playable = 1791   # the ten races of 3.3.5

    def bases(f):   # [(race mask, starting reputation)]
        return [(fac[f][2 + i] & playable, signed(fac[f][10 + i])) for i in range(4) if fac[f][2 + i] & playable]
    rules = defaultdict(dict)   # quest -> {(faction, kind): value}

    def rule(q, f, kind, v):
        if q in listed and f in fac:
            old = rules[q].get((f, kind))
            rules[q][(f, kind)] = v if old is None else (min if kind == "max" else max)(old, v)
    for r in sql("SELECT ID, RequiredMinRepFaction, RequiredMinRepValue, RequiredMaxRepFaction, RequiredMaxRepValue FROM quest_template_addon"):
        q, f1, v1, f2, v2 = map(int, r)
        if f1:
            rule(q, f1, "min", v1)
        if f2:
            rule(q, f2, "max", v2)
    # the reputation objective: the first is needed to finish, the second is a maximum to take the quest (Player::SatisfyQuestReputation in the core)
    for r in sql("SELECT ID, RequiredFactionId1, RequiredFactionValue1, RequiredFactionId2, RequiredFactionValue2 FROM quest_template WHERE RequiredFactionId1 > 0 OR RequiredFactionId2 > 0"):
        q, f1, v1, f2, v2 = map(int, r)
        if f1:
            rule(q, f1, "end", v1)
        if f2:
            rule(q, f2, "max", v2)
    tmpl = {r[0]: r[1] for r in dbc("FactionTemplate.dbc")[0]}
    givers = defaultdict(set)
    for q, t in sql("SELECT s.quest, t.faction FROM creature_queststarter s JOIN creature_template t ON t.entry = s.id"):
        givers[int(q)].add(tmpl.get(int(t), 0))
    other = {int(r[0]) for r in sql("SELECT quest FROM gameobject_queststarter UNION SELECT startquest FROM item_template WHERE startquest > 0")}
    for q, fs_ in givers.items():
        if q in other or len(fs_) != 1:
            continue
        f = next(iter(fs_))
        if f in fac and signed(fac[f][1]) >= 0 and bases(f) and all(v < 0 for _, v in bases(f)):
            rule(q, f, "min", 0)
    lines, used = ["-- generated by tools/make-lore-master-data.py: do not edit", "LM_Reps={"], set()
    for q in sorted(rules):
        rs_ = [(f, v, kind) for (f, kind), v in rules[q].items()]
        rs_ = [x for x in rs_ if not (x[2] == "end" and rules[q].get((x[0], "min"), -99999) >= x[1])]   # finishing asks no more than taking it does
        rs_.sort(key=lambda x: ({"min": 0, "max": 1, "end": 2}[x[2]], x[0]))
        used |= {x[0] for x in rs_}
        lines.append("[%d]={%s}," % (q, ",".join('{%d,%d,"%s"}' % x for x in rs_)))
    lines += ["}", "LM_RepFactions={"]
    for f in sorted(used):
        lines.append("[%d]={n=%s,b={%s}}," % (f, lua(fs(fac[f][23])), ",".join("{%d,%d}" % x for x in bases(f))))
    lines.append("}")
    # Aldor / Scryers: the quests of one side (its reputation is asked for, all givers belong to it, or it follows such a quest). 0 = the way back for somebody who
    # changes sides ("Strained Supplies", "Voren'thal's Visions": only below Neutral with the side they help)
    side = {}
    for q in listed:
        mins = {f for (f, kind) in rules.get(q, {}) if f in (932, 934) and kind == "min"}
        if len(mins) == 1:
            side[q] = next(iter(mins))
        elif q not in other and len(givers.get(q, ())) == 1 and next(iter(givers[q])) in (932, 934):
            side[q] = next(iter(givers[q]))
        elif any(f in (932, 934) and kind == "max" and v <= 0 for (f, kind), v in rules.get(q, {}).items()):
            side[q] = 0
    prev = {int(a): int(b) for a, b in sql("SELECT ID, PrevQuestID FROM quest_template_addon WHERE PrevQuestID > 0")}
    for _ in range(12):
        for q in listed - set(side):
            if side.get(prev.get(q)):
                side[q] = side[prev[q]]
    lines.append("-- LM_RepSide[quest] = 932 The Aldor, 934 The Scryers, 0 = the way back when you change sides")
    lines.append("LM_RepSide={" + ",".join("[%d]=%d" % x for x in sorted(side.items())) + "}")
    path = os.path.join(ADDON_DIR, "Reps.lua")
    open(path, "w", encoding="utf8").write("\n".join(lines) + "\n")
    print("wrote %s: %d quests, %d factions" % (os.path.relpath(path), len(rules), len(used)))


def main():
    global ENTRANCE_ZONES
    ENTRANCE_ZONES = instance_zones()
    ENTRANCE_POS[109] = (0, -10429.9, -3828.52)   # Sunken Temple: the entrance trigger of the data is the portal INSIDE the temple, 300 yards from the door; the game's own map icon (AreaPOI 1013, Temple of Atal'Hakkar) is the door
    if 229 in ENTRANCE_POS:
        ENTRANCE_POS[469] = ENTRANCE_POS[229]   # Blackwing Lair is entered through Blackrock Spire: its own entry in the data lies inside the mountain, off every zone map, so it gets the Spire door
    maps_rows, ms = dbc("Map.dbc")
    maps = {r[0]: (ms(r[5]), r[2]) for r in maps_rows if r[2] in (1, 2)}   # 1 = dungeon, 2 = raid
    enc_rows, es = dbc("DungeonEncounter.dbc")
    # encounters per map, deduplicated by name (the same boss is listed once per difficulty); the client table holds NO creature ids, only the
    # names and an order index: the creatures are found by name below
    enc = defaultdict(dict)
    for r in sorted(enc_rows, key=lambda r: r[0]):
        mid, name, order = r[1], es(r[5]), r[4]
        if mid in maps and name not in enc[mid]:
            enc[mid][name] = order
    enc = {m: [{"name": n, "order": o, "entries": set()} for n, o in sorted(v.items(), key=lambda kv: (kv[1], kv[0]))] for m, v in enc.items()}
    for m, extra in EXTRA_BOSSES.items():
        for n, before in extra:
            at = next(i for i, b in enumerate(enc[m]) if b["name"] == before)
            enc[m].insert(at, {"name": n, "order": enc[m][at]["order"], "entries": set()})

    # creature templates: loot ids, difficulty variants
    ct = {}
    for row in sql("SELECT entry, lootid, difficulty_entry_1, difficulty_entry_2, difficulty_entry_3 FROM creature_template"):
        ct[int(row[0])] = tuple(int(x) for x in row[1:])
    loot = defaultdict(list)
    for e, item, ref, chance, group in sql("SELECT Entry, Item, Reference, Chance, GroupId FROM creature_loot_template"):
        loot[int(e)].append((int(item), int(ref), float(chance), int(group)))
    refs = defaultdict(list)
    for e, item, ref, chance, group in sql("SELECT Entry, Item, Reference, Chance, GroupId FROM reference_loot_template"):
        refs[int(e)].append((int(item), int(ref), float(chance), int(group)))

    def expand(rows, table, depth=0):
        """-> {item: chance %}: a group with chance 0 rows shares what is left of 100 equally; a reference row is expanded (its items share the row's chance)"""
        out = {}
        groups = defaultdict(list)
        for item, ref, chance, group in rows:
            groups[group].append((item, ref, chance))
        for g, members in groups.items():
            if g == 0:
                for item, ref, chance in members:
                    if ref and depth < 4:
                        sub = expand(refs.get(ref, []), table, depth + 1)
                        for i, c in sub.items():
                            out[i] = max(out.get(i, 0), c if chance == 0 else c * chance / 100.0)
                    elif item:
                        out[item] = max(out.get(item, 0), chance)
            else:
                fixed = sum(c for _, _, c in members if c)
                free = [m for m in members if not m[2]]
                share = max(0.0, 100.0 - fixed) / len(free) if free else 0
                for item, ref, chance in members:
                    c = chance or share
                    if ref and depth < 4:
                        sub = expand(refs.get(ref, []), table, depth + 1)
                        for i, cc in sub.items():
                            out[i] = max(out.get(i, 0), cc * c / 100.0)
                    elif item:
                        out[item] = max(out.get(item, 0), c)
        return out

    def loot_of(entry):
        info = ct.get(entry)
        if not info:
            return {}
        lootid = info[0] or entry
        return expand(loot.get(lootid, []), loot)

    names = {int(r[0]): r[1] for r in sql("SELECT entry, name FROM creature_template")}
    quality = {int(r[0]): int(r[1]) for r in sql("SELECT entry, Quality FROM item_template")}
    spawn = {}
    for cid, mid in sql("SELECT id, map FROM creature WHERE map IN (%s) GROUP BY id, map" % ",".join(str(m) for m in maps)):
        spawn[(int(cid), int(mid))] = True
    quests = atlas_quests()
    atlas = atlas_maps({m: v[0] for m, v in maps.items()})   # the Atlas instance maps, with their numbered legends
    mapdir = os.path.join(os.path.dirname(OUT), "Maps")
    os.makedirs(mapdir, exist_ok=True)
    for key in {d["key"] for v in atlas.values() for d in v}:   # copied into the addon so it does not need Atlas
        shutil.copyfile(os.path.join(ATLAS, "Atlas", "Images", "Maps", key + ".blp"), os.path.join(mapdir, key + ".blp"))
    # dailies and repeatable quests are left out, as on the Zones tab (that includes Indurium Ore)
    repeat = {int(r[0]) for r in sql("SELECT q.ID FROM quest_template q LEFT JOIN quest_template_addon a ON a.ID = q.ID WHERE (q.Flags & 4096) OR (IFNULL(a.SpecialFlags, 0) & 1)")}
    quests = {m: [d for d in ql if d["id"] not in repeat] for m, ql in quests.items()}   # AtlasQuest decides which quests a dungeon has
    norm_title = lambda t: re.sub(r"\s*\.\.\.$", "", t.strip()).lower()
    qinfo = {int(r[0]): (r[1], int(r[2])) for r in sql("SELECT ID, LogTitle, QuestSortID FROM quest_template")}
    same = defaultdict(list)   # (title, sort) -> quest ids: a quest the game keeps twice (one per start, or per faction version)
    for qid_, (t_, sort_) in qinfo.items():
        same[(norm_title(t_), sort_)].append(qid_)
    locate = zone_locator()
    cr_pos = {}
    for e_, m_, x_, y_ in sql("SELECT id, map, position_x, position_y FROM creature WHERE map IN (0,1,530,571) ORDER BY guid"):
        cr_pos.setdefault(int(e_), (int(m_), float(x_), float(y_)))
    cr_names = {int(r[0]): r[1] for r in sql("SELECT entry, name FROM creature_template")}
    start_of = defaultdict(list)
    for e_, q_ in sql("SELECT id, quest FROM creature_queststarter"):
        start_of[int(q_)].append(int(e_))

    go_names_ = {int(r[0]): r[1] for r in sql("SELECT entry, name FROM gameobject_template")}
    go_end_of = defaultdict(list)
    for e_, q_ in sql("SELECT id, quest FROM gameobject_questender"):
        go_end_of[int(q_)].append(int(e_))
    go_pos = {}
    for e_, m_, x_, y_ in sql("SELECT id, map, position_x, position_y FROM gameobject WHERE map IN (0,1,530,571) ORDER BY guid"):
        go_pos.setdefault(int(e_), (int(m_), float(x_), float(y_)))
    door_spawns = defaultdict(list)   # turn-in NPCs / objects that stand inside an instance
    for e_, m_, x_, y_ in sql("SELECT id, map, position_x, position_y FROM creature WHERE map NOT IN (0,1,530,571) AND id IN (SELECT id FROM creature_questender)"):
        door_spawns[("c", int(e_))].append((int(m_), float(x_), float(y_)))
    for e_, m_, x_, y_ in sql("SELECT id, map, position_x, position_y FROM gameobject WHERE map NOT IN (0,1,530,571) AND id IN (SELECT id FROM gameobject_questender)"):
        door_spawns[("g", int(e_))].append((int(m_), float(x_), float(y_)))
    for (k_, e_), (m_, x_, y_) in ENTITY_POS.items():   # script-spawned givers / turn-ins (places read from the server's scripts)
        if m_ in (0, 1, 530, 571):
            (cr_pos if k_ == "c" else go_pos).setdefault(e_, (m_, x_, y_))
        else:
            door_spawns[(k_, e_)].append((m_, x_, y_))
    entrance_zone_of = ENTRANCE_ZONES
    inst_names_ = {m_: short_name(v_[0]) for m_, v_ in maps.items()}
    end_of = defaultdict(list)   # quest id -> NPCs that take it in
    for e_, q_ in sql("SELECT id, quest FROM creature_questender"):
        end_of[int(q_)].append(int(e_))

    import difflib
    loc_re = re.compile(r"\(\s*([^;()]+?)(?:\s+-\s+[^;()]*)?;\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*\)")

    def pin_text(m, zn, xp, yp):
        c = locate.cont(m, zn, xp, yp)
        ld = locate.land(m, zn, xp, yp)
        return ",pz=%s,px=%.1f,py=%.1f%s%s" % (lua(zn), xp, yp, ",cx=%.1f,cy=%.1f" % c if c else "", ",lx=%.1f,ly=%.1f" % ld if ld else "")

    def pin_from_loc(loc):
        """AtlasQuest says where the giver is ("Pozzik (Thousand Needles - Mirage Raceway; 80.1, 75.9)"): that is more exact than working it out from a spawn"""
        mt = loc_re.search(loc or "")
        if not mt:
            return ""
        zn = mt.group(1).strip()
        if zn not in locate.names:
            close = difflib.get_close_matches(zn, list(locate.names), 1, 0.85)
            if not close:
                return ""
            zn = close[0]
        return pin_text(locate.names[zn], zn, float(mt.group(2)), float(mt.group(3)))

    def alt_info(qid, loc):
        t_, sort_ = qinfo.get(qid, ("", 0))
        alts = [a for a in same.get((norm_title(t_), sort_), []) if a != qid]
        extra = []
        for a in alts:
            for e_ in start_of.get(a, []):
                nm = cr_names.get(e_, "")
                if nm and nm not in loc and nm not in extra:
                    where_ = locate(*cr_pos[e_]) if e_ in cr_pos else ""
                    extra.append("%s (%s)" % (nm, where_) if where_ else nm)
        return alts, extra
    skill_of = {int(r[0]): int(r[1]) for r in sql("SELECT ID, RequiredSkillID FROM quest_template_addon WHERE RequiredSkillID > 0")}   # profession (or riding) a quest asks for
    class_mask = {int(r[0]): int(r[1]) for r in sql("SELECT ID, AllowableClasses FROM quest_template_addon WHERE AllowableClasses > 0")}
    loot_tables, loot_bosses, loot_sections = atlasloot_tables()
    # find each boss's creatures: same name as the boss (or one part of "A & B" / "A and B") among the creatures that spawn on that map; a boss that is
    # only summoned by a script (no spawn row) falls back to any creature of that name that has loot. Heroic / 25 player copies are NOT picked (they are
    # reached through difficulty_entry_N of the base creature).
    variant = {x for info in ct.values() for x in info[1:] if x}
    all_by_name = defaultdict(list)
    for e, n in names.items():
        all_by_name[n.lower()].append(e)
    on_map = defaultdict(set)
    for (cid, mid) in spawn:
        on_map[mid].add(cid)
    unresolved = []
    for mid, bosses in enc.items():
        for b in bosses:
            if b["name"] in ALIASES:
                parts = ALIASES[b["name"]]
            elif "&" in b["name"] or " and " in b["name"]:
                parts = [b["name"]] + [x.strip() for x in b["name"].replace(" and ", " & ").split("&")]
            else:
                parts = [b["name"]]
            found = set()
            for part in parts:
                pl = part.lower()
                found |= {e for e in on_map[mid] if names.get(e, "").lower() == pl and e not in variant}
            if not found and b["name"] not in ALIASES:
                for part in parts:
                    pl = part.lower()
                    found |= {e for e in on_map[mid] if pl and (names.get(e, "").lower().startswith(pl.split(" ")[0] + " ") or names.get(e, "").lower() == pl.split(" ")[0]) and e not in variant and ct.get(e, (0,))[0]}
            if not found:
                for part in parts:
                    found |= {e for e in all_by_name.get(part.lower(), []) if e not in variant and ct.get(e, (0,))[0]}
            b["entries"] = found
            if not found:
                unresolved.append((maps[mid][0], b["name"]))
    if unresolved:
        print("bosses with no creature found (no loot shown): %d" % len(unresolved), "; ".join("%s: %s" % u for u in unresolved[:25]))

    lines = ["-- GENERATED by tools/make-lore-master-data.py from the server's own creature_loot_template, quest_template, Map.dbc and DungeonEncounter.dbc. Do not edit by hand.",
             "-- LM_Data = { { map, name, kind (1 dungeon / 2 raid), exp (1 classic, 2 tbc, 3 wotlk), bosses = { { name, entries = {creature ids}, loot = { [variant] = {item, chance x10, ...} } } }, quests = { {id, t=title, l=level, a=min level, f=faction (0 both, 1 alliance, 2 horde), loc, aim, note, pre, fol, r={reward item ids}} } } }\n-- quests: from the AtlasQuest addon (GPL); loot lists filtered with the AtlasLoot addon's boss tables (GPL)",
             "-- loot variants: dungeon 0 normal / 1 heroic; raid 0 = 10 normal, 1 = 25 normal, 2 = 10 heroic, 3 = 25 heroic",
             "LM_Data = {"]
    count_b = count_i = 0
    matched_none = 0
    inst_starters = defaultdict(list)   # quest -> [("c" / "g", entry)] of the creatures / objects that give it
    for e_, q_ in sql("SELECT id, quest FROM creature_queststarter"):
        inst_starters[int(q_)].append(("c", int(e_)))
    for e_, q_ in sql("SELECT id, quest FROM gameobject_queststarter"):
        inst_starters[int(q_)].append(("g", int(e_)))
    inst_spawn = {}   # filled per instance below: ("c" / "g", entry) -> (x, y) of its first spawn on that instance's map
    for mid in sorted(enc, key=lambda m: (expansion(m), maps[m][1], maps[m][0])):
        if not enc[mid]:
            continue
        name, kind = maps[mid]
        inst_spawn.clear()
        for e_, x_, y_ in sql("SELECT id, position_x, position_y FROM creature WHERE map = %d ORDER BY guid" % mid):
            inst_spawn.setdefault(("c", int(e_)), (float(x_), float(y_)))
        for e_, x_, y_ in sql("SELECT id, position_x, position_y FROM gameobject WHERE map = %d ORDER BY guid" % mid):
            inst_spawn.setdefault(("g", int(e_)), (float(x_), float(y_)))
        for key_, (m_, x_, y_) in ENTITY_POS.items():   # script-spawned NPCs inside this instance
            if m_ == mid:
                inst_spawn.setdefault(key_, (x_, y_))
        parts = []
        for b in enc[mid]:
            variants = {}
            for ent in sorted(b["entries"]):
                info = ct.get(ent)
                if not info:
                    continue
                for slot, e in enumerate((ent, info[1], info[2], info[3])):
                    if e:
                        items = loot_of(e)
                        if items and slot not in variants:
                            variants[slot] = items
            # keep only what AtlasLoot lists for this boss (that drops the trash and world drops the loot table shares with it)
            keys = LOOT_KEYS.get(mid, "").split()
            mparts = [b["name"]] + [x.strip() for x in b["name"].replace(" and ", " & ").split("&")]
            kind_, tname, sec_, tscore = best_table(mparts, keys, loot_bosses, loot_tables, loot_sections, maps[mid][0]) if keys else (None, None, None, 0.0)
            if tname and tscore >= 0.8:
                allowed = {}
                if kind_ == "section":
                    allowed.update(loot_sections[tname][sec_])
                else:
                    for k, v in loot_tables.items():
                        if k == tname or (k.startswith(tname) and k[len(tname):] in ("HEROIC", "25Man", "25ManHEROIC", "10Man", "10ManHEROIC", "Heroic", "25Man10Man")):
                            allowed.update(v)
                for slot in list(variants):
                    variants[slot] = {i: c for i, c in variants[slot].items() if i in allowed}
                    if not variants[slot]:
                        del variants[slot]
                if not variants:
                    # nothing of the database loot matched: show AtlasLoot's own list (normal)
                    def pct(t):
                        t = t.replace("%", "").strip()
                        try: return float(t)
                        except ValueError: return 0.0
                    variants[0] = {i: pct(c) for i, c in (loot_sections[tname][sec_] if kind_ == "section" else loot_tables[tname]).items()}
            else:
                matched_none += 1
                # no AtlasLoot list for this boss: the database list is mostly the shared world-drop pool (cloth, greens, ...). Keep the rare and better items only.
                for slot in list(variants):
                    variants[slot] = {i: c for i, c in variants[slot].items() if quality.get(i, 0) >= 3}
                    if not variants[slot]:
                        del variants[slot]
            allents = set(b["entries"])
            for ent in list(allents):
                info = ct.get(ent)
                if info:
                    allents.update(x for x in info[1:] if x)
            vs = []
            for slot in sorted(variants):
                flat = []
                for item, chance in sorted(variants[slot].items(), key=lambda kv: (-kv[1], kv[0])):
                    flat += [item, int(round(chance * 10))]
                    count_i += 1
                vs.append("[%d]={%s}" % (slot, ",".join(str(x) for x in flat)))
            parts.append("{name=%s,entries={%s},loot={%s}}" % (lua(b["name"]), ",".join(str(x) for x in sorted(allents)), ",".join(vs)))
            count_b += 1
        qs = []
        qlv = []   # the level each quest asks for, to split a classic raid's quests from its level 80 ones
        for q in sorted(quests.get(mid, []), key=lambda d: (d["attain"], d["level"], d["id"], d["faction"])):
            alts, extra = alt_info(q["id"], q["loc"])
            skill_id = next((skill_of[i] for i in [q["id"]] + alts if i in skill_of), 0)
            skill = ",sk=%d" % skill_id if skill_id else ""
            pin = pin_from_loc(q["loc"])
            for qq in [q["id"]] + alts:
                for e_ in start_of.get(qq, []):
                    if e_ in cr_pos and not pin:
                        zn, xp_, yp_ = locate.xy(*cr_pos[e_])
                        if zn:
                            pin = pin_text(cr_pos[e_][0], zn, xp_, yp_)
            if not pin:   # the giver stands INSIDE the instance: a pin on the instance's own map (the client has one for every instance; see lm_instance_map.py)
                for qq in [q["id"]] + alts:
                    for kind_, e_ in inst_starters.get(qq, []):
                        spot = inst_spawn.get((kind_, e_))
                        if spot and not pin:
                            fl_ = lm_instance_map.place(mid, spot[0], spot[1])
                            if fl_:
                                pin = ",im=%d,il=%d,ix=%.1f,iy=%.1f" % (mid, fl_[0], fl_[1], fl_[2])
            # where the quest is handed in: an NPC or an object in the open world, or the DOOR of the dungeon when the one who takes it in stands inside one
            _enders = [("c", e_) for e_ in end_of.get(q["id"], [])] + [("g", e_) for e_ in go_end_of.get(q["id"], [])]
            _tg = next(((cr_names if k_ == "c" else go_names_).get(e_) for k_, e_ in _enders if (cr_names if k_ == "c" else go_names_).get(e_)), "")
            _tpin = ""
            for k_, e_ in _enders:
                pos_ = (cr_pos if k_ == "c" else go_pos).get(e_)
                if pos_:
                    tzn_, txp_, typ_ = locate.xy(*pos_)
                    if tzn_:
                        _tpin = pin_text(pos_[0], tzn_, txp_, typ_)
                        break
            _tgw = ""
            if not _tpin:
                for k_, e_ in _enders:
                    for m_, x_, y_ in door_spawns.get((k_, e_), []):
                        door_ = ENTRANCE_POS.get(m_)
                        if door_ and entrance_zone_of.get(m_):
                            xy_ = locate.xy_in(door_[0], entrance_zone_of[m_], door_[1], door_[2]) or locate.xy_in(door_[0], entrance_zone_of[m_], door_[1], door_[2], 15)
                            if xy_:
                                _tpin = pin_text(door_[0], entrance_zone_of[m_], xy_[0], xy_[1])
                                _tgw = inst_names_[m_]
                                break
                    if _tpin:
                        break
            if _tpin:
                for a_, b_ in (("pz=", "tz="), ("px=", "tx="), ("py=", "ty="), ("cx=", "tcx="), ("cy=", "tcy="), ("lx=", "tlx="), ("ly=", "tly=")):
                    _tpin = _tpin.replace("," + a_, "," + b_)
                pin += _tpin + ((",tgw=" + lua(_tgw)) if _tgw else "")
            if _tg:
                pin += ",tg=" + lua(_tg)
            if _enders and not _tpin and not (set(_enders) & ({("c", e_) for e_ in start_of.get(q["id"], [])})):
                pin += ",tu=1"
            loc = q["loc"] + (("\n" if q["loc"] else "") + "Also given by: " + "; ".join(extra) if extra else "")
            qlv.append(q["attain"])
            qs.append(("{id=%d,t=%s,l=%d,a=%d,cm=%d,f=%d,alt={%s}" + skill + pin + (",un=1" if QUEST_BY_HAND.get(q["id"], {}).get("un") else "") + ",loc=%s,aim=%s,note=%s,pre=%s,fol=%s,r={%s}}") % (q["id"], lua(q["title"]), q["level"], q["attain"], class_mask.get(q["id"], 0), q["faction"],
                      ",".join(str(x) for x in alts), lua(loc), lua(objectives(q["id"], q["aim"]) if q["id"] else q["aim"]), lua((q["note"] + " " if q["note"] else "") + all_of_note(q["id"], q["note"]) if q["id"] and all_of_note(q["id"], q["note"]) else q["note"]), lua(q["pre"]), lua(q["fol"]), ",".join(str(r) for r in q["rewards"])))
        if mid in CLASSIC_RAIDS:   # quests up to level 60 belong to the level 60 entry, the rest stay on the level 80 one
            qs60 = [x for x, lv in zip(qs, qlv) if lv <= 60]
            qs = [x for x, lv in zip(qs, qlv) if lv > 60]
        lo = rec = LEVELS.get(mid, 0)
        entrance_zone = ENTRANCE_ZONES.get(mid, "")
        door = ""   # a map marker for the entrance: the same pz / px / py / cx / cy / lx / ly fields a quest has
        if mid in DOOR_BY_HAND:
            zn_, xp_, yp_ = DOOR_BY_HAND[mid]
            door = ",pz=%s,px=%.1f,py=%.1f" % (lua(zn_), xp_, yp_)
        elif mid in ENTRANCE_POS and entrance_zone:
            m_, x_, y_ = ENTRANCE_POS[mid]
            xy_ = locate.xy_in(m_, entrance_zone, x_, y_) or locate.xy_in(m_, entrance_zone, x_, y_, 15)   # a door just off the edge of its zone map (the Ruins of Ahn'Qiraj) sits on the edge
            if not xy_:
                zn_, xp_, yp_ = locate.xy(m_, x_, y_)
                xy_ = (xp_, yp_) if zn_ == entrance_zone else None
            if xy_:
                door = pin_text(m_, entrance_zone, xy_[0], xy_[1])
        mp_ = ",".join("{k=%s,n=%s,l={%s}}" % (lua(d["key"]), lua(d["label"]), ",".join(lua(x) for x in d["legend"])) for d in atlas.get(mid, []))
        lines.append("{map=%d,name=%s%s,kind=%d,exp=%d,lvl=%d,rec=%d,ord=%d,zone=%s%s,maps={%s},bosses={\n%s},quests={\n%s}}," % (mid, lua(short_name(name)), (",zn=" + lua(name)) if short_name(name) != name else "", kind, expansion(mid), lo, rec, ORDER.index(mid) if mid in ORDER else 999, lua(entrance_zone), door, mp_, ",\n".join(parts), ",\n".join(qs)))
        if mid in CLASSIC_RAIDS:   # the level 60 version of this raid, with the loot the server really gives
            cname, ord_shift, cbosses = CLASSIC_RAIDS[mid]
            cparts = []
            for bname, bents, chest in cbosses:
                items = {}
                for e_ in bents:
                    for i_, c_ in loot_of(e_).items():
                        items[i_] = max(items.get(i_, 0), c_)
                if chest:
                    crow = [(int(i_), int(r_), float(c_), int(g_)) for i_, r_, c_, g_ in sql("SELECT Item, Reference, Chance, GroupId FROM gameobject_loot_template WHERE Entry = %d" % chest)]
                    for i_, c_ in expand(crow, loot).items():
                        items[i_] = max(items.get(i_, 0), c_)
                flat = []
                for item, chance in sorted(items.items(), key=lambda kv: (-kv[1], kv[0])):
                    flat += [item, int(round(chance * 10))]
                    count_i += 1
                cparts.append("{name=%s,entries={%s},loot={[0]={%s}}}" % (lua(bname), ",".join(str(x) for x in bents), ",".join(str(x) for x in flat)))
                count_b += 1
            lines.append("{map=%d,name=%s,kind=%d,exp=1,lvl=60,rec=60,ord=%d,zone=%s%s,maps={%s},bosses={\n%s},quests={\n%s}}," % (mid, lua(cname), kind, (ORDER.index(531) + 1) if ord_shift > 0 else (ORDER.index(409) - 1), lua(entrance_zone), door, mp_, ",\n".join(cparts), ",\n".join(qs60)))
    lines.append("}")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w", encoding="utf8").write("\n".join(lines) + "\n")
    write_zones()
    write_chains()
    write_reps()
    print("wrote %s: %d instances, %d bosses (%d with no AtlasLoot match: their loot is unfiltered), %d loot entries, %d quests" % (os.path.relpath(OUT), sum(1 for m in enc if enc[m]), count_b, matched_none, count_i, sum(len(v) for v in quests.values())))


if __name__ == "__main__":
    write_reps() if "--reps" in sys.argv else main()   # --reps: only Reps.lua, from the Zones.lua / Data.lua that are there
