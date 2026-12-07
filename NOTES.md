# Lore Master: developer notes (not for players)

## Layout
- This repo folder is the MASTER copy. The addon itself is the `WillScarlet_LoreMaster/` subfolder; `README.md` and this file stay outside it so they are not installed. Edit here, then copy `WillScarlet_LoreMaster/` into the client's AddOns folder.
- `WillScarlet_LoreMaster.lua`: the whole UI and logic (~1,100 lines). `.toc` loads Data, Zones, Chains, then the UI. SavedVariables `LM_DB`.
- `Data.lua` (`LM_Data`: dungeons/raids, bosses, loot, quests, `maps`, entrance fields `pz/px/py/cx/cy/lx/ly`), `Zones.lua` (`LM_Zones`), `Chains.lua` (`LM_Chains`, `LM_ChainOf`, `LM_ChainInfo`), `Maps/*.blp` (512x512 Atlas images). **All generated.** Never edit by hand.
- Generator: `make-lore-master-data.py`. It is not in this repo: it lives in the AzerothCore server project's `scripts/` folder, because it needs that project's local database and DBC files. Run it from there. It writes into this folder's `WillScarlet_LoreMaster/` (`LM_ADDON_DIR` overrides the target). It reads a local `acore_world` database (read only), the DBC files (`AUTOCAST_DBC_DIR`), a copy of the Atlas addons (`LM_ATLAS_DIR`) for map images and AtlasQuest data, and a copy of EveryQuest (`LM_EQ_DIR`).
- Folder renamed 2026-12-06 from `LoreMaster` to `WillScarlet_LoreMaster`. The saved-variables file is named after the folder, so settings (`LM_DB`) of existing installs reset once (the old file is `WTF/Account/<account>/SavedVariables/LoreMaster.lua`; copy it to `WillScarlet_LoreMaster.lua` with the game closed to keep them).
- Install: copy `WillScarlet_LoreMaster/` into the game's `Interface/AddOns/` folder and restart the game.

## Rules that are easy to forget
- The author plays on a DIFFERENT server than the dev box: local logs / characters DB say nothing about a player's progress. "Did I complete X" must come from the addon in game.
- Addon API limits of 3.3.5: `QueryQuestsCompleted()` is asynchronous (`QUEST_QUERY_COMPLETE`); item names arrive late (the loot list retries a few times); lists are `FauxScrollFrame`s; the UI uses the `Size()`/`ShowIf()` helpers, not newer API.
- Lupa runs Lua 5.5 in the test venvs (loop variables are const): test stubs only.

## Generator decisions (why the data looks the way it does)
- **Filters:** skip dailies (`Flags & 4096`) and repeatables (`SpecialFlags & 1`) for dungeon quests; placeholder titles/objectives (regexes: "change to gossip", COPY, FLAG, "aaa", ...). Zone quests are remapped from sub-areas to the parent zone (AreaTable), skipping sub-areas named after instances. Unobtainable quests are dropped.
- **Who decides which quests are listed (decided 2026-12-06):** ZONES = **EveryQuest** (the stock 3.3.5 quest list, `LM_EQ_DIR`, `everyquest()` in the generator). A quest is on the Zones tab only if EveryQuest lists it, even when the server data has no giver (it then reads "no NPC gives it in the server data"); a quest EveryQuest does not list is dropped even if the database has it (Cataclysm leftovers, "Revered Among ...", test quests; 42 quests + the dead ones). A quest the database files under a class / profession sort but EveryQuest puts in a zone is placed in that zone (instance-named zones excepted). The database still supplies the details (level, giver, rewards, chain), and the author's filters (dailies, repeatables, placeholders, other faction / class) still apply on top. DUNGEONS = **AtlasQuest** (`atlas_quests()`): the quest lists come straight from it, nothing is removed for lack of a giver. If EveryQuest is not found the generator falls back to `dead_quests()` (no giver / turn-in / chain parent anywhere = hidden).
- **Zones list:** only zones with at least one quest the player's side can take; grouped by expansion with divider rows; instance names excluded.
- **Chains:** only `PrevQuestID` is a hard link. `NextQuestID` / `RewardNextQuest` count only when the target's prerequisite is 0 or the source. Steps are filtered by race/class masks (`rm`, `cm`). "Implied done": steps before the furthest done or in-log step count as done.
- **Loot:** from `creature_loot_template` with references expanded and group chances worked out; normal/heroic/25-man variants.
- **Maps:** matched Atlas map to instance by area id -> map id, then by name; forced mappings in `ATLAS_MAP_OVERRIDES` (Tempest Keep: The Eye 550, Arcatraz 552; Hellfire Citadel 540-544; Coilfang 545-548; Caverns of Time 269/534/560/595; Auchindoun entrance). Strict name matching: loose matching wrongly attached Tempest Keep wing maps to every Tempest Keep dungeon.
- **Entrance markers:** position from `areatrigger_teleport` + `AreaTrigger.dbc` on the zone maps. `ENTRANCE_POS` keeps the first trigger per instance; `PREFERRED_DOOR={329:2216}` (Stratholme main gate); `DOOR_BY_HAND={608:("Dalaran",66.7,68.4)}` (Violet Hold, Dalaran has no map rectangle); `ENTRANCE_OVERRIDES` fixes which zone an entrance belongs to. `locate.xy_in` clamps to 1..99 with a 15-point fallback for doors just off a map edge.

## UI facts
- Tabs on the dungeon view: Quests, Rewards, Map (98x24 each, top right). The map panel has a 380x380 image, wing buttons (up to 6), a **Mark on map** button, and a legend (blue letter markers, gold numbers, white names, "(Rare)" in light blue).
- `ShowOnMap(q, journal)` reuses the quest-marker code; instance markers use `id=-map` and a skull icon.
- After opening, the window redraws a few times (retry timer) because the very first draw on a fresh computer happens before frames are sized, item names are cached and the completed-quest list has arrived (added 2026-12-06 for "looks weird on first open"; the exact cause was never confirmed).

## Known limits / not verified in game
- The map tab, markers and chain display were written and tested only with stubs, not in the real client by Claude.
- Vault of Archavon's marker is in Icecrown, it belongs in Wintergrasp (not a zone in the data).
- Some hand-corrected entrances may be a little off (Blackrock Depths, Violet Hold from memory); the Ruins of Ahn'Qiraj marker sits at Silithus (29.5, 99).
- Counts at last generation: 74 instances, ~500 dungeon quests, 74 zones, ~5,277 zone quests, 1,563 chains, 104 map images, 36 MB.
- Data was compared with EveryQuest (`cmp2.py` in the old scratchpad); remaining differences were judged to be server-specific.

## If you publish it
- Say in the README that the data is from an AzerothCore server (already there). Keep the Atlas credit. Consider whether 36 MB of maps is acceptable for the target; the images can be dropped (the Map tab hides itself when an instance has no `maps`).
- Regenerate the data right before publishing so it matches the server.
