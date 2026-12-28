-- "Show low level quests on map" / "Show current level quests on map" (the gear menu): on the map of a zone every quest giver who has a quest for you that you
-- never did gets a "!". Only what the server would offer you now: the quests before it done, your side, class, profession and reputation. (Needs.lua: generated.)
-- Low level = the server no longer shows its own "!": more than 4 levels under you (Quests.LowLevelHideDiff). These are silver, those of your level gold.
local _, ns = ...
local LOW = 4
local pins, spots, drawnZone, asked, entries = {}, nil, nil, -100, -1
local byZone                            -- zone name -> the quests whose giver stands there
local seasonOf = {}                     -- quest id -> the holiday it belongs to: shown only while that runs
local today = {}                        -- the holidays of today: { title, texture }
-- filed under a city in the list, but their givers come and go with an event (false: the Scourge Invasion, which never runs here)
local EVENT = { [7905] = "Darkmoon Faire", [7926] = "Darkmoon Faire", [12616] = false }
-- the Faire goes round three places, all with the same title in the calendar: only the picture tells them apart
local FAIRE = { ["Elwynn Forest"] = "elwynn", ["Ironforge"] = "elwynn", ["Mulgore"] = "mulgore", ["Orgrimmar"] = "mulgore", ["Terokkar Forest"] = "terokkar" }

-- from the game's own calendar (the server sends it after OpenCalendar). Kept as it was while the player has the calendar on another month
local function ReadCalendar()
    local _, month, day, year = CalendarGetDate()
    local shown, shownYear = CalendarGetMonth()
    if shown ~= month or shownYear ~= year then return end
    wipe(today)
    for i = 1, CalendarGetNumDayEvents(0, day) do
        local title, _, _, kind, _, _, texture = CalendarGetDayEvent(0, day, i)
        if title and kind == "HOLIDAY" then today[#today + 1] = { title, (texture or ""):lower() } end
    end
end

local function InSeason(q)
    local season = seasonOf[q.id]
    if season == nil then return true end
    if not season then return false end
    for _, event in ipairs(today) do
        if event[1]:find(season, 1, true) and (season ~= "Darkmoon Faire" or event[2]:find(FAIRE[q.pz] or "?", 1, true)) then return true end
    end
    return false
end

local function Index()
    byZone = {}
    local seen = {}
    local function Add(q)           -- not the quests that begin with an item: nobody stands there to offer them
        if q.pz and q.px and not q.un and not (q.g or q.loc or ""):find("(item)", 1, true) and not seen[q.id] and (q.id or 0) > 0 then
            seen[q.id] = true
            byZone[q.pz] = byZone[q.pz] or {}
            table.insert(byZone[q.pz], q)
        end
    end
    for _, zone in ipairs(LM_Zones or {}) do
        for _, q in ipairs(zone.quests) do
            if zone.season then seasonOf[q.id] = zone.name elseif EVENT[q.id] ~= nil then seasonOf[q.id] = EVENT[q.id] end
            if zone.bg then seen[q.id] = true else Add(q) end
        end
    end
    for _, inst in ipairs(LM_Data or {}) do
        for _, q in ipairs(inst.quests or {}) do Add(q) end
    end
    for _, q in ipairs(LM_MapOnly or {}) do Add(q) end              -- the ones that only lead to another quest
end

local function Done(id)
    if ns.StateOf(id) ~= 4 then return false end
    for _, other in ipairs(LM_NeedsAll[id] or {}) do if ns.StateOf(other) ~= 4 then return false end end
    return true
end

-- would the giver offer it now?
local function Offered(q)
    if ns.QuestState(q) ~= 0 or ns.ReqLevel(q) > UnitLevel("player") then return false end
    for _, other in ipairs(LM_Shuts[q.id] or {}) do if ns.StateOf(other) ~= 0 then return false end end
    local needs = LM_Needs[q.id]
    if needs then
        local ok = false
        for _, id in ipairs(needs) do
            if id > 0 and Done(id) or id < 0 and ns.StateOf(-id) ~= 0 then ok = true break end
        end
        if not ok then return false end
    end
    local points = LM_NeedsPoints[q.id]
    if points and q.sk and ns.SkillPoints(q.sk) < points then return false end
    if not ns.QuestVisible(q) then return false end
    local rep = LM_RepText and LM_RepText(q.id, 0)
    return not (rep and rep:find("\nNeeds ", 1, true))
end

local function IsLow(q) return q.l > 0 and q.l + LOW < UnitLevel("player") end

-- the givers of a zone, quests of one place together
local function Collect(zone)
    if not byZone then Index() end
    ReadCalendar()
    local list, at = {}, {}
    for _, q in ipairs(byZone[zone] or {}) do
        local low = IsLow(q)
        if LM_DB[low and "mapLow" or "mapCurrent"] and InSeason(q) and Offered(q) then
            local key = math.floor(q.px * 2 + 0.5) .. ":" .. math.floor(q.py * 2 + 0.5)
            local spot = at[key]
            if not spot then
                spot = { x = q.px, y = q.py, low = true, quests = {} }
                at[key] = spot
                list[#list + 1] = spot
            end
            spot.low = spot.low and low
            table.insert(spot.quests, q)
        end
    end
    for _, spot in ipairs(list) do
        table.sort(spot.quests, function(a, b) if a.l ~= b.l then return a.l < b.l end return a.t < b.t end)
    end
    return list
end

local function OnEnter(self)
    GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
    local giver
    for _, q in ipairs(self.spot.quests) do
        local who = (q.g or q.loc or ""):gsub("%s*%b()", "")
        if who ~= "" and who ~= giver then GameTooltip:AddLine(who, 1, 1, 1); giver = who end
        local c = GetQuestDifficultyColor(q.l > 0 and q.l or UnitLevel("player"))
        GameTooltip:AddLine((q.l > 0 and "[" .. q.l .. "] " or "") .. q.t, c.r, c.g, c.b)
    end
    GameTooltip:Show()
end

local function Pin(i)
    if pins[i] then return pins[i] end
    local p = CreateFrame("Frame", nil, WorldMapButton)
    p:SetWidth(18); p:SetHeight(18); p:EnableMouse(true)
    p:SetFrameLevel(WorldMapButton:GetFrameLevel() + 15)            -- under the markers you set yourself
    p.tex = p:CreateTexture(nil, "OVERLAY"); p.tex:SetAllPoints(); p.tex:SetTexture("Interface\\GossipFrame\\AvailableQuestIcon")
    p:SetScript("OnEnter", OnEnter)
    p:SetScript("OnLeave", function() GameTooltip:Hide() end)
    pins[i] = p
    return p
end

local function Draw()
    local n = 0
    local c, z = GetCurrentMapContinent(), GetCurrentMapZone()
    local zone = c and c > 0 and z and z > 0 and select(z, GetMapZones(c))
    -- without the game's list of finished quests everything would look undone: wait for it
    if zone and WorldMapFrame:IsShown() and ns.completed and (LM_DB.mapLow or LM_DB.mapCurrent) then
        if not spots or drawnZone ~= zone then spots, drawnZone = Collect(zone), zone end
        local w, h = WorldMapDetailFrame:GetWidth(), WorldMapDetailFrame:GetHeight()
        for _, spot in ipairs(spots) do
            n = n + 1
            local p = Pin(n)
            p.spot = spot
            p.tex:SetDesaturated(spot.low)
            p:ClearAllPoints(); p:SetPoint("CENTER", WorldMapDetailFrame, "TOPLEFT", spot.x / 100 * w, -spot.y / 100 * h)
            p:Show()
        end
    end
    for i = n + 1, #pins do pins[i]:Hide() end
end

local function Again() spots = nil; Draw() end

-- the quest log, the skills and the finished quests as they are now (the last come a moment later, with QUEST_QUERY_COMPLETE)
local function Read()
    if not (LM_DB.mapLow or LM_DB.mapCurrent) then return end
    ns.ScanQuestLog(); ns.ScanSkills()
    entries = select(2, GetNumQuestLogEntries())
    if GetTime() - asked > 2 then asked = GetTime(); ns.RequestCompleted() end
end

function ns.MapOptionChanged()
    Read(); Again()
    if ns.MapButtonLook then ns.MapButtonLook() end                 -- changed in the gear menu
end

-- the button on the world map that shows and hides the quest givers. The Master and Collector addons share one row, and look alike.
-- It works the two switches of the gear menu: hiding turns both off and remembers which were on, showing brings those back (the first time: the quests of your level)
local function MakeMapButton()
    WillScarletMapButtons = WillScarletMapButtons or {}
    local btn = CreateFrame("Button", "LMMapButton", WorldMapButton)
    btn:SetWidth(24); btn:SetHeight(24); btn:SetFrameLevel(WorldMapButton:GetFrameLevel() + 25)
    table.insert(WillScarletMapButtons, 1, btn)                     -- far left: those already there move one place to the right, later ones go to the end
    for i, b in ipairs(WillScarletMapButtons) do b:ClearAllPoints(); b:SetPoint("TOPLEFT", WorldMapDetailFrame, "TOPLEFT", 10 + (i - 1) * 30, -10) end
    btn.back = btn:CreateTexture(nil, "BACKGROUND"); btn.back:SetPoint("TOPLEFT", -2, 2); btn.back:SetPoint("BOTTOMRIGHT", 2, -2); btn.back:SetTexture("Interface\\Buttons\\WHITE8X8")
    btn.tex = btn:CreateTexture(nil, "ARTWORK"); btn.tex:SetAllPoints(); btn.tex:SetTexture("Interface\\Icons\\INV_Misc_Book_09"); btn.tex:SetTexCoord(0.07, 0.93, 0.07, 0.93)
    btn:SetHighlightTexture("Interface\\Buttons\\ButtonHilight-Square")
    local function On() return LM_DB.mapLow or LM_DB.mapCurrent end
    local function Look(self)       -- on: gold frame; off: gray and dim
        local on = On()
        self.tex:SetDesaturated(not on); self.tex:SetAlpha(on and 1 or 0.6)
        if on then self.back:SetVertexColor(1, 0.82, 0) else self.back:SetVertexColor(0.25, 0.25, 0.25) end
    end
    local function Tip(self)
        GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
        GameTooltip:AddLine("Lore Master")
        GameTooltip:AddLine((not On() and "Quests: hidden. Click to show." or (LM_DB.mapLow and LM_DB.mapCurrent and "Quests" or LM_DB.mapLow and "Low level quests" or "Current level quests") .. ": shown. Click to hide."), 1, 1, 1)
        GameTooltip:Show()
    end
    btn:SetScript("OnClick", function(self)
        if On() then
            LM_DB.mapWas = { low = LM_DB.mapLow, current = LM_DB.mapCurrent }
            LM_DB.mapLow, LM_DB.mapCurrent = false, false
            ns.ClearPins()                                          -- hidden: the marks set by hand go too
        else
            local was = LM_DB.mapWas or { current = true }
            LM_DB.mapLow, LM_DB.mapCurrent = was.low or false, was.current or false
        end
        PlaySound("igMainMenuOptionCheckBoxOn")
        ns.MapOptionChanged()
        Look(self); Tip(self)
    end)
    btn:SetScript("OnEnter", Tip)
    btn:SetScript("OnLeave", function() GameTooltip:Hide() end)
    btn:SetScript("OnShow", Look)
    ns.MapButtonLook = function() Look(btn) end
    Look(btn)
end

local ev = CreateFrame("Frame")
for _, event in ipairs({ "WORLD_MAP_UPDATE", "QUEST_QUERY_COMPLETE", "QUEST_LOG_UPDATE", "PLAYER_LEVEL_UP", "PLAYER_LOGIN", "CALENDAR_UPDATE_EVENT_LIST" }) do ev:RegisterEvent(event) end
ev:SetScript("OnEvent", function(_, event)
    if not LM_DB then return end
    if event == "QUEST_QUERY_COMPLETE" then
        ns.completed = true
        Again()
    elseif event == "PLAYER_LOGIN" then
        local _, month, _, year = CalendarGetDate()
        CalendarSetAbsMonth(month, year); OpenCalendar()            -- asks the server for the holidays
        MakeMapButton()
    elseif event == "CALENDAR_UPDATE_EVENT_LIST" then
        if WorldMapFrame:IsShown() then Again() end
    elseif event == "PLAYER_LEVEL_UP" then
        spots = nil
    elseif event == "QUEST_LOG_UPDATE" then         -- taken, dropped or handed in while the map is open
        if WorldMapFrame:IsShown() and select(2, GetNumQuestLogEntries()) ~= entries then Read(); Again() end
    else
        Draw()
    end
end)
WorldMapFrame:HookScript("OnShow", function() if LM_DB then Read(); Again() end end)
