# Lore Master: developer notes (not for players)

## Layout
- This repo folder is the MASTER copy. The addon itself is the `WillScarlet_LoreMaster/` subfolder; `README.md` and this file stay outside it so they are not installed. Edit here, then copy `WillScarlet_LoreMaster/` into the client's AddOns folder.
- `WillScarlet_LoreMaster.lua`: the whole UI and logic (~1,100 lines). `.toc` loads Data, Zones, Chains, then the UI. SavedVariables `LM_DB`.
- `Data.lua` (`LM_Data`: dungeons/raids, bosses, loot, quests, `maps`, entrance fields `pz/px/py/cx/cy/lx/ly`), `Zones.lua` (`LM_Zones`), `Chains.lua` (`LM_Chains`, `LM_ChainOf`, `LM_ChainInfo`), `Maps/*.blp` (512x512 Atlas images). **All generated.** Never edit by hand.
- Generator: `tools/make-lore-master-data.py` (+ `lm_names.py`, `lm_instance_map.py`). Run `python3 tools/make-lore-master-data.py`; it writes `WillScarlet_LoreMaster/` (`LM_ADDON_DIR` overrides). It reads, all read only:
  - the server's world database in a local MySQL (`LM_MYSQL_USER` / `LM_MYSQL_PASSWORD` / `LM_MYSQL_HOST` / `LM_MYSQL_DB`; default acore / acore / 127.0.0.1 / acore_world),
  - the server's extracted DBC files (`LM_DBC_DIR`, default `dbc/` here) and the game client's DungeonMap.dbc (`LM_CLIENT_DBC_DIR`, default `client-dbc/`),
  - copies of the Atlas, AtlasQuest, AtlasLoot (`LM_ATLAS_DIR`) and EveryQuest (`LM_EQ_DIR`) addons, default `sources/`.
  `dbc/`, `client-dbc/` and `sources/` are git-ignored: they are inputs, not part of the repo.
- The folder was renamed from `LoreMaster` to `WillScarlet_LoreMaster`. The saved-variables file is named after the folder, so settings (`LM_DB`) of installs from before the rename reset once (the old file is `WTF/Account/<account>/SavedVariables/LoreMaster.lua`; copy it to `WillScarlet_LoreMaster.lua` with the game closed to keep them).
- Install: copy `WillScarlet_LoreMaster/` into the game's `Interface/AddOns/` folder and restart the game.

## Rules that are easy to forget
- The data is generated from one server's database, but players run the addon on their own: nothing about a player's progress can come from the database. "Did I complete X" must come from the addon in game (`QueryQuestsCompleted`).
- Addon API limits of 3.3.5: `QueryQuestsCompleted()` is asynchronous (`QUEST_QUERY_COMPLETE`); item names arrive late (the loot list retries a few times); lists are `FauxScrollFrame`s; the UI uses the `Size()`/`ShowIf()` helpers, not newer API.
- Lupa runs Lua 5.5 in the test venvs (loop variables are const): test stubs only.

## Generator decisions (why the data looks the way it does)
- **Filters:** skip dailies (`Flags & 4096`) and repeatables (`SpecialFlags & 1`) for dungeon quests; placeholder titles/objectives (regexes: "change to gossip", COPY, FLAG, "aaa", ...). Zone quests are remapped from sub-areas to the parent zone (AreaTable), skipping sub-areas named after instances. Unobtainable quests are dropped.
- **Who decides which quests are listed:** ZONES = **EveryQuest** (the stock 3.3.5 quest list, `LM_EQ_DIR`, `everyquest()` in the generator). A quest is on the Zones tab only if EveryQuest lists it, even when the server data has no giver (it then reads "no NPC gives it in the server data"); a quest EveryQuest does not list is dropped even if the database has it (Cataclysm leftovers, "Revered Among ...", test quests; 42 quests + the dead ones). A quest the database files under a class / profession sort but EveryQuest puts in a zone is placed in that zone (instance-named zones excepted). The database still supplies the details (level, giver, rewards, chain), and the generator's own filters (dailies, repeatables, placeholders, other faction / class) still apply on top. DUNGEONS = **AtlasQuest** (`atlas_quests()`): the quest lists come straight from it, nothing is removed for lack of a giver. If EveryQuest is not found the generator falls back to `dead_quests()` (no giver / turn-in / chain parent anywhere = hidden).
- **Zones list:** only zones with at least one quest the player's side can take; grouped by continent with divider rows (`MAP_GROUP`, `ZONE_GROUP`; dungeons are still grouped by expansion); instance names excluded.
- **Chains:** only `PrevQuestID` is a hard link. `NextQuestID` / `RewardNextQuest` count only when the target's prerequisite is 0 or the source. Steps are filtered by race/class masks (`rm`, `cm`). "Implied done": steps before the furthest done or in-log step count as done.
- **Loot:** from `creature_loot_template` with references expanded and group chances worked out; normal/heroic/25-man variants.
- **Maps:** matched Atlas map to instance by area id -> map id, then by name; forced mappings in `ATLAS_MAP_OVERRIDES` (Tempest Keep: The Eye 550, Arcatraz 552; Hellfire Citadel 540-544; Coilfang 545-548; Caverns of Time 269/534/560/595; Auchindoun entrance). Strict name matching: loose matching wrongly attached Tempest Keep wing maps to every Tempest Keep dungeon.
- **Entrance markers:** position from `areatrigger_teleport` + `AreaTrigger.dbc` on the zone maps. `ENTRANCE_POS` keeps the first trigger per instance; `PREFERRED_DOOR={329:2216}` (Stratholme main gate); `DOOR_BY_HAND={608:("Dalaran",66.7,68.4)}` (Violet Hold, Dalaran has no map rectangle); `ENTRANCE_OVERRIDES` fixes which zone an entrance belongs to. `locate.xy_in` clamps to 1..99 with a 15-point fallback for doors just off a map edge.

## Profession quests (2026-12-13)
- The generator takes the quests filed under a profession sort in `quest_template` (`TRADE_SORTS` in `tools/make-lore-master-data.py`: Herbalism, Fishing, Blacksmithing, Alchemy, Leatherworking, Engineering, Tailoring, Cooking, First Aid, Jewelcrafting) and writes each skill as an entry of `LM_Zones` with `trade=1`, `map=-1` (negative id = the quest sort). Their pins come from where the giver really stands. Enchanting, Mining and Skinning have no quests in the data.
- The addon lists a profession entry in the Zones tab, under "Professions", only when the character has that skill (`mySkills`).

## Changes of 2026-12-11 / 12 (generator + addon)
Generator (`tools/make-lore-master-data.py`):
- **Objectives are the real ones.** `objectives(qid, fallback)` builds the objective text from `quest_template`: one line per requirement ("Kill 6 Rockjaw Trogg", "Collect 8 Tough Wolf Meat", "Use <object>"; `ObjectiveText` replaces the creature name when set), or, for a quest with no requirement (talk / report quests), the whole `LogDescription` (no 220-character cut). Used for zone quests (`obj`) AND for dungeon quests that have a database id (`aim`, replacing the AtlasQuest text; AtlasQuest notes stay).
- **Alts (the same quest in two versions):** same-title quests are linked as alts across zones when their `RewardNextQuest` is the same (`same_next`; fixes Report to Kadrak 6541 / 6542), but NOT when one is a step in front of the other (`related()` via `parents`, incl. `PrevQuestID`; fixes Gerenzo's Orders 1090 / 1092).
- **Pins for givers outside the quest's zone:** `where_xy` falls back to the zone whose map rectangle holds the giver's spawn closest to its middle (Befouled by Satyr is filed under Orgrimmar, the giver Takata Steelblade is in Desolace). +305 quests got a marker.
- **"Learn to Ride ..." pamphlet quests are not listed** (`RIDING_PAMPHLET_RACES`, 10 quests: item-started, arrive by mail, no giver; decision 2026-12-12).
Addon:
- `QuestState`: a version of a quest that is in the log (1-3) wins over a done version. A chain step that was never done counts as done when a LATER step of its chain is done or in the log (A Threat in Feralas only sends you to Rok Orhan, who gives the next quest himself).
- Detail panel: the **Giver** (was "Started by") shows the NPC name only (coordinates stripped), with the zone and coordinates in grey on the line beneath; the separate Map line is gone (kept only for a quest with no giver text). "Quest chain" is now "Chain". "Objective" shows the real objectives (above).

## UI facts
- Tabs on the dungeon view: Summary, Quests / Rewards, Map (98x23 each, two by two in the top right corner; the line under the title has two lines there). The map panel has a 380x380 image, wing buttons (up to 6), a **Mark on map** button, and a legend (blue letter markers, gold numbers, white names, "(Rare)" in light blue).
- `ShowOnMap(q, journal)` reuses the quest-marker code; instance markers use `id=-map` and a skull icon.
- After opening, the window redraws a few times (retry timer) because the very first draw on a fresh computer happens before frames are sized, item names are cached and the completed-quest list has arrived (added 2026-12-06 for "looks weird on first open"; the exact cause was never confirmed).

## Known limits / not verified in game
- The map tab, markers and chain display were written and tested only with stubs, not in the real client by Claude.
- Vault of Archavon's marker is in Icecrown, it belongs in Wintergrasp (not a zone in the data).
- Some hand-corrected entrances may be a little off (Blackrock Depths, Violet Hold from memory); the Ruins of Ahn'Qiraj marker sits at Silithus (29.5, 99).
- Counts at last generation (2026-12-13): 74 instances, 500 dungeon quests, 84 entries in Zones.lua (74 zones + 10 professions), 5,214 quests, 1,555 chains (5,074 quests in them).

## If you publish it
- Say in the README that the data is from an AzerothCore server (already there). Keep the Atlas credit. Consider whether 36 MB of maps is acceptable for the target; the images can be dropped (the Map tab hides itself when an instance has no `maps`).
- Regenerate the data right before publishing so it matches the server.

## Level 60 Naxxramas and Onyxia (2026-12-13)
`CLASSIC_RAIDS` in `tools/make-lore-master-data.py` adds two extra Dungeons-tab entries next to the 80 versions: "Naxxramas" (40 players, the mod-vanilla-naxxramas creatures 351000-351040) and "Onyxia's Lair" (loot table 54003). Loot is read straight from the server's loot tables (AtlasLoot has no list for the 60 versions); the Four Horsemen add their chest (gameobject_loot_template 361000). The 60 entries have no quests (the quests stay on the 80 entries). Also fixed: a group-0 loot row pointing at a reference table now looks in reference_loot_template.

Quests up to level 60 of a raid in CLASSIC_RAIDS are shown on its level 60 entry only (Onyxia: Victory for the Horde / Alliance, The Forging of Quel'Serrar); the level 80 entry keeps the rest.

## Seasons (2026-12-13)
A "Seasons" group under Professions in the Zones tab: one entry per holiday / event (Brewfest, Hallow's End, Winter Veil, Lunar Festival, ...), always shown. A quest lands there when its quest sort is a holiday sort (`SEASON_SORTS`) or it is in game_event_seasonal_questrelation / game_event_creature_quest / game_event_gameobject_quest (`season_quests()` in the generator). Daily and repeatable quests ARE listed here (they are hidden elsewhere). The quests leave their old zone entry. Synthetic zone ids -1000 and below.

Unobtainable (2026-12-13): quests in QUEST_BY_HAND with "un": True get un=1: an orange "Unobtainable" tag in the list and the details title, not counted in progress, and a "Hide unobtainable" checkbox (LM_DB.hideUnob) at the top of the quest list.

## Givers for quests with no giver row (2026-12-13)
`EveryQuest_QuestGivers/data.lua` (LM_EQ_DIR) lists the stock giver NPC, zone and coordinates of ~6,200 quests (format: key = x*100 + y*100 digits; value `npcId \x1f name \x1f count \x1f questId%flag...`). The generator uses it as a fallback (`qg`) for quests that have no creature / object / item starter in the database: giver text and map pin. Holiday quests still without a giver say "Given during <event> (its giver is not in the server data)". EveryQuest_World_Events and EveryQuest_Professions only list quests per event / profession, no givers.

Filters (2026-12-13): a cog button left of the close X opens a menu (Hide completed quests / Hide unobtainable quests); the checkboxes at the bottom of the quest list are gone and the list shows 13 rows.

Seasons: a holiday quest with no known giver ("Given during ...") is hidden for now (generator, loop over q_rows).

Seasons (2026-12-13): SEASON_DATES in the generator gives each holiday a calendar order (so) and a date text (dt), shown after "Seasonal Event" in the details header; the list is in calendar order, Darkmoon Faire first.

## Reputation note (2026-12-23)
The quest details show a "Reputation" section ONLY while a reputation is in the way ("Needs Neutral with Bloodsail Buccaneers (you are Hated)"); it goes away once you qualify. Owner decision: no permanent note, it matters for about 4% of the quests.
- `Reps.lua` (generated, `write_reps()`): `LM_Reps[quest] = {{faction, value, kind}}`, kind "min" / "max" to take the quest, "end" to hand it in; `LM_RepFactions` has the faction's name and the starting reputation per race mask. Sources: `RequiredMinRep*` / `RequiredMaxRep*`, `RequiredFactionId1` (to finish), `RequiredFactionId2` (a MAXIMUM to take the quest in this core), and quests whose givers all belong to a faction every race starts below Neutral with (Kurenai, The Mag'har, Bloodsail, ...).
- Only this file: `python3 tools/make-lore-master-data.py --reps` (same environment variables as the full run; leaves Zones / Data / Chains alone).
- `Reputation.lua` (by hand): reads your standings (opens collapsed groups for a moment, closes them again) and builds the text; `LM_RepText(id, state)` is called from the details panel. A faction that is not in your list yet counts with your race's starting reputation. Names are matched in English.

## Repeatable quests that are chain steps (2026-12-23)
Repeatable quests are hidden, but three are flagged repeatable only because their item drops again and are a step of a normal chain: The Monogrammed Sash (8552), Recover the Key! (7846), Morrowgrain Research (3785). `REPEATABLE_STEPS` in the generator keeps them listed. They were the only such cases in the stock list (3629 Goblin Engineering is a real repeatable and stays hidden).

## Drop chance in the notes of item-started quests (2026-12-23)
"This quest starts from an item ..." notes also say "The chance is about 25% each time." when the item is not a sure drop (53 quests; nothing is said for a sure drop). `start_item_chances()` in the generator works it out from the server's loot tables (groups, equal shares, references); `chance_text()` words it. Loot conditions are ignored on purpose: they only ask whether your character can get the item (faction, earlier quest), so the chance is the one for a character who can. The range covers the sources the note is about (those at least half as good as the best one).

## Quests you skipped and can no longer get (2026-12-23)
The server refuses a quest for good once the quest it leads to is in your log or done (core: `SatisfyQuestNextChain` = `RewardNextQuest`, `SatisfyQuestBreadcrumb` = `BreadcrumbForQuestId`). `LM_ClosedBy` at the end of `Zones.lua` (generated) holds those links; `ClosedForGood()` in the main file hides such a quest, like a specialty you did not take, so it does not count towards the zone total either. A quest you hold or did (in any version) stays. Left out: links to repeatable quests (the server does not count them as done) and to holiday quests (open again next year).

## Aldor / Scryers: only your side (2026-12-23)
`LM_RepSide` in `Reps.lua` (generated by `write_reps()`): 932 = Aldor quest, 934 = Scryers quest (its minimum reputation, all givers of that faction, or it follows such a quest), 0 = the way back when you change sides (Strained Supplies, Voren'thal's Visions). `LM_OtherSide()` in `Reputation.lua` hides the other side's quests in every zone (Shattrath, Netherstorm, Shadowmoon Valley, Nagrand), and both "way back" quests, once you have a side: at least Neutral with it, below Neutral with the other, and its Allegiance quest done or Friendly earned. No side yet = both shown. Quests you did or hold stay. In the database `character_reputation.standing` leaves out the race's starting reputation (blood elf: Aldor -3500, Scryers +3500; draenei the other way round).

## Dead copies of quests (2026-12-23)
18 quests with "Unknown giver" were second copies of a listed quest that nothing on the server starts (12479 Onwards to Northrend!, ...): now in `SKIP_QUESTS`. 12480 (the copy with a stock giver, Serge Hinott) cannot be done on this server either: marked Unobtainable. Still listed with "Unknown giver": 1886 / 1899 (The Deathstalkers) and 1485 (Vile Familiars), because other quests ask for them, and 15 quests with no copy (1133, 1598, 1599, 7427, 8344, 11622, 12890, 13175, 13176, 13184, 13378, 13827, 13843, 13908, 14103), which nothing starts or takes in either.

## Which chain is shown when several lead to a quest (2026-12-23)
About 1,290 quests are a step of more than one chain (Aldor / Scryers, different ways in); `LM_ChainOf` knows only one of them. `BuildChain()` now looks at all of them (`ChainsWith()`): the usual one stays unless it runs through the side you did not choose, or you came another way (more steps before the quest done, fewer missing). `StepState()`: a step is also done when the quest's own page says so (another version of it, its `alt`), except when that version is itself a step of the same chain. List and page now always agree.

## Summary tab (2026-12-24)
`Summaries.lua` is WRITTEN BY HAND, the generator never touches it. Owner decision: LORE only (`h` history, `n` what it is now, `c` who you will meet), no tactics and no loot. For each of the 76 instances, in our own words and as things stand in 3.3.5; the background was compared with warcraft.wiki.gg where it could be read (it also describes later expansions: do not copy from it). Key = map id, or "map-expansion" when an instance is listed at 60 and at 80. `ZoneSummaries.lua` (`LM_ZoneSummaries[zone id]`) does the same for every zone, city and battleground; professions, classes and holidays have none, and the Summary / Quests buttons hide there. On the Zones view the search box stands under the two buttons, and typing a search switches to Quests. After a change, or a new entry in Data.lua / Zones.lua: `python3 tools/check-summaries.py` (0 errors).

## Quest givers on the world map (2026-12-26)
Gear menu: "Show low level quests on map" (`LM_DB.mapLow`, silver "!") and "Show current level quests on map" (`LM_DB.mapCurrent`, gold), both off by default. The button in the corner of the world map (2026-12-27, one row with the other journal addons, far left: `WillScarletMapButtons`) hides both and clears the marks set by hand; the next click brings back the ones that were on (`LM_DB.mapWas`; the first time the current level ones). `MapQuests.lua` draws them on the map of a zone; the main file shares its functions through `ns`.
Only quests the server would offer now: never done, not in the log, previous quests done, side / class / profession and its points / reputation. Low level = more than 4 levels under the player (server: `Quests.LowLevelHideDiff = 4`).
Left out: holiday and battleground quests, quests that begin with an item, givers inside an instance. Nothing is drawn before the client has the list of finished quests (`QUEST_QUERY_COMPLETE`; asked for when the map opens).
**Order after a rebuild:** `make-lore-master-data.py`, then `tools/fix-pins.py`, then `tools/make-needs-data.py`. `fix-pins.py` puts each pin on the map of the zone it is really in (area ids of the server's maps/ folder): the map rectangles of neighbours overlap, and the generator had more than 600 pins on the wrong one (Ratchet on Durotar, Stormwind on Elwynn Forest). Dungeon entrances keep their zone.

`Needs.lua` is generated by `tools/make-needs-data.py`. It also holds `LM_MapOnly`: quests that only lead to another one (Tinkmaster Overspark, to a Gnomeregan quest) and are in no list of the journal; the map shows them. Left out: several givers, a reputation asked, a giver inside a dungeon. A lead-in goes away once the quest it leads to is taken or done (`LM_Shuts`), as on the server. Tested with stubs only.

## Givers inside Ironforge, the Undercity, the Exodar (2026-12-26)
The map rectangles of Dun Morogh, Tirisfal Glades / Silverpine and Azuremyst Isle also cover these cities, so about 100 givers were pinned outside. `people_in_cities()` in the generator finds who stands far below the open ground (server `maps/` folder, `LM_MAPS_DIR`, default beside `dbc/`); those are pinned on the city's map.

## Quests nobody gives (2026-12-28)
`never_offered()` in the generator marks a zone quest `un=1` (Unobtainable, no pin, not counted) when nothing on the server gives it AND nothing takes it in, even if EveryQuest_QuestGivers names a giver. Reported with Fiora Longears (1132): pinned on Wiley the Black in Redridge, listed under Wetlands, offered by nobody. 32 quests; the same edit was made to the shipped `Zones.lua` without a full regeneration.

## Bosses the game's list leaves out (2026-12-30)
`DungeonEncounter.dbc` counts bosses fought together as one, so Scarlet Commander Mograine (with Whitemane) and his loot were missing. `EXTRA_BOSSES` in the generator adds such a boss; the same line was put in the shipped `Data.lua` without a full rebuild.
