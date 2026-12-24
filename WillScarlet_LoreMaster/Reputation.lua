-- The "Reputation" note of a quest: shown only while a reputation keeps you from taking (or finishing) it, gone once you qualify.
-- LM_Reps / LM_RepFactions come from Reps.lua (generated).

local RANKS = { { 42000, "Exalted" }, { 21000, "Revered" }, { 9000, "Honored" }, { 3000, "Friendly" }, { 0, "Neutral" }, { -3000, "Unfriendly" }, { -6000, "Hostile" } }
local RACE = { Human = 1, Orc = 2, Dwarf = 4, NightElf = 8, Scourge = 16, Tauren = 32, Gnome = 64, Troll = 128, BloodElf = 512, Draenei = 1024 }

local function Rank(value)
    for _, r in ipairs(RANKS) do if value >= r[1] then return r[2] end end
    return "Hated"
end

local mine, dirty, scanning = {}, true, false   -- faction name -> your reputation

local function Scan()
    dirty, scanning = false, true
    wipe(mine)
    local closed = {}   -- a collapsed group hides its factions from the list: open it, read, close it again
    local i = 1
    while i <= GetNumFactions() do
        local name, _, _, _, _, value, _, _, isHeader, isCollapsed, hasRep = GetFactionInfo(i)
        if name and isHeader and isCollapsed and not closed[name] then
            closed[name] = true
            ExpandFactionHeader(i)
        end
        if name and (not isHeader or hasRep) then mine[name] = value end
        i = i + 1
    end
    if next(closed) then
        for j = GetNumFactions(), 1, -1 do
            local name, _, _, _, _, _, _, _, isHeader, isCollapsed = GetFactionInfo(j)
            if name and isHeader and not isCollapsed and closed[name] then CollapseFactionHeader(j) end
        end
    end
    scanning = false
end

local ev = CreateFrame("Frame")
ev:RegisterEvent("UPDATE_FACTION")
ev:SetScript("OnEvent", function() if not scanning then dirty = true end end)

local function Start(faction)   -- what your race starts with
    local _, race = UnitRace("player")
    for _, b in ipairs(faction.b) do if bit.band(b[1], RACE[race] or 0) ~= 0 then return b[2] end end
    return 0
end

local function Have(faction)
    return mine[faction.n] or Start(faction)   -- not in your reputation list: you never met them
end

-- Aldor or Scryers: true for a quest of the side you did not choose. Your side is the one you are at least Neutral with while the other is below Neutral, once you
-- did its Allegiance quest or earned your way to Friendly (blood elves and draenei START friendly with one: that is no choice yet). Before that both are shown;
-- changing sides changes the list with it. state(quest id) = the journal's state of a quest, 4 = done.
local function Chose(mineId, otherId, allegiance, state)
    local have = Have(LM_RepFactions[mineId])
    return have >= 0 and Have(LM_RepFactions[otherId]) < 0 and (state(allegiance) == 4 or have >= 3000 and have > Start(LM_RepFactions[mineId]))
end

function LM_OtherSide(id, state)
    local side = LM_RepSide and LM_RepSide[id]
    if not side then return false end
    if dirty then Scan() end
    local mySide = Chose(932, 934, 10551, state) and 932 or Chose(934, 932, 10552, state) and 934
    return mySide and side ~= mySide or false
end

-- state: the quest's state in the journal (0 not taken, 1 / 2 in your log, 3 failed, 4 done). Returns nil when nothing is in the way.
function LM_RepText(id, state)
    local rules = LM_Reps and LM_Reps[id]
    if not rules or state == 2 or state == 4 then return nil end
    if dirty then Scan() end
    local out = {}
    for _, r in ipairs(rules) do
        local faction, limit, kind = LM_RepFactions[r[1]], r[2], r[3]
        local have = Have(faction)
        local blocked = kind == "max" and have >= limit or kind ~= "max" and have < limit
        if blocked and (kind == "end" or state ~= 1) then
            local want = kind == "max" and limit - 1 or limit
            local text = (kind == "end" and "To finish it: " or "Needs ") .. Rank(want) .. (kind == "max" and want >= -6000 and " or lower" or "") .. " with " .. faction.n
            if Rank(want) == Rank(have) then   -- the right standing, but not far enough into it
                text = text .. string.format(", %d or %s (you have %d)", want, kind == "max" and "less" or "more", have)
            else
                text = text .. " (you are " .. Rank(have) .. ")"
            end
            table.insert(out, text)
        end
    end
    if #out == 0 then return nil end
    return "|cffffd100Reputation|r\n" .. table.concat(out, "\n")
end
