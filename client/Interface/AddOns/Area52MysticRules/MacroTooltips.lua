local busy = false

local function active()
    return GetRealmName() == "Area 52 - Free-Pick" and C_Player and C_Player:IsHero()
end

local function spellID(value)
    if not value or value == "" then return end
    value = tostring(value):gsub("^%s+", ""):gsub("%s+$", ""):gsub("^!", "")
    local id = tonumber(value)
    if id and GetSpellInfo(id) then return id end
    if GetSpellIdByName then
        id = GetSpellIdByName(value)
        if id and id > 0 then return id end
    end
    local link = GetSpellLink and GetSpellLink(value)
    id = link and tonumber(link:match("spell:(%d+)"))
    if id then return id end
    -- Literal spell names can contain parentheses that a name/rank lookup
    -- interprets as a rank. A spellbook slot supplies the learned spell ID.
    local getName = GetSpellBookItemName or GetSpellName
    if not getName or not GetSpellLink or not GetNumSpellTabs or not GetSpellTabInfo then return end
    local book = BOOKTYPE_SPELL or "spell"
    local learned
    for tab = 1, GetNumSpellTabs() do
        local _, _, offset, count = GetSpellTabInfo(tab)
        if offset and count then
            for slot = offset + 1, offset + count do
                local name = getName(slot, book)
                if name and name:lower() == value:lower() then
                    link = GetSpellLink(slot, book)
                    local candidate = link and tonumber(link:match("spell:(%d+)"))
                    if candidate then learned = candidate end
                end
            end
        end
    end
    return learned
end

local function resolve(macro)
    local _, _, body = GetMacroInfo(macro)
    if not body then return end
    local directive
    for line in body:gmatch("[^\r\n]+") do
        local command, value = line:match("^%s*(#%S+)%s*(.-)%s*$")
        if command and command:lower() == "#showtooltip" then
            directive = value
            break
        end
    end
    if directive == nil then return end
    -- Let the client's parser resolve explicit conditions, items and sequences.
    local name, _, id = GetMacroSpell(macro)
    if id and GetSpellInfo(id) then return id end
    if name then
        id = spellID(name)
        if id then return id end
    end
    local item
    if GetMacroItem then
        local _, link = GetMacroItem(macro)
        item = link
    end
    if item then return nil, item end
    if directive ~= "" then
        local value = SecureCmdOptionParse(directive)
        return spellID(value)
    end
    -- A failed native lookup must not turn a sequence into its first spell.
    for line in body:gmatch("[^\r\n]+") do
        local command, value = line:match("^%s*(/%S+)%s+(.+)%s*$")
        command = command and command:lower()
        if command == "/castsequence" or command == "/castrandom" or command == "/use" then return end
        if command == "/cast" then
            return spellID(SecureCmdOptionParse(value))
        end
    end
end

local function update(tooltip, slot)
    if busy or not active() then return end
    local kind, macro = GetActionInfo(slot)
    if kind ~= "macro" then return end
    local _, _, current = tooltip:GetSpell()
    if current and tooltip:NumLines() > 1 then return end
    local id, item = resolve(macro)
    if not id and not item then return end
    busy = true
    local ok, message
    if id then
        ok, message = pcall(tooltip.SetSpellByID, tooltip, id)
    else
        ok, message = pcall(tooltip.SetHyperlink, tooltip, item)
    end
    busy = false
    if not ok then error(message, 0) end
    tooltip:Show()
end

hooksecurefunc(GameTooltip, "SetAction", update)
