if Area52Wallet then
    local function PositionWalletCounter(prefix, x, active, centerX, iconX)
        local background = Store[prefix .. "Counter_BackgroundTexture"]
        local icon = Store[prefix .. "Counter_Icon"]
        local text = Store[prefix .. "Counter_Text"]
        local button = Store[prefix .. "CounterHintButton"]
        for _, region in ipairs({background, icon, text, button}) do region:ClearAllPoints() end
        if active then
            background:SetTexture(Addon.AwTexPath .. "Collections\\" .. (prefix == "SP" and "DP_Counter" or "SP_Counter"))
            background:SetVertexColor(1, 1, 1, 1)
            background:SetSize(110, 55)
            background:SetPoint("CENTER", Store, "TOPLEFT", x + 45, -49.5)
            icon:SetPoint("TOPLEFT", Store, "TOPLEFT", x + 2, -35)
            text:SetPoint("LEFT", icon, "RIGHT", 3, -4)
            text:SetSize(78, 24)
            text:SetJustifyH("LEFT")
            button:SetSize(110, 24)
            button:SetPoint("TOPLEFT", Store, "TOPLEFT", x, -33)
        else
            background:SetTexture(Addon.AwTexPath .. "Collections\\" .. (prefix == "SP" and "DP_Counter" or "SP_Counter"))
            background:SetVertexColor(1, 1, 1, 1)
            background:SetSize(110, 55)
            background:SetPoint("CENTER", centerX, 206)
            icon:SetPoint("CENTER", iconX, 210)
            text:SetSize(0, 0)
            text:SetJustifyH("CENTER")
            text:SetPoint("CENTER", centerX + 5, 204.5)
            button:SetSize(38, 38)
            button:SetPoint("CENTER", iconX, 210)
        end
    end
    local function WalletCurrencyIcon(id)
        return GetItemIcon(id) or select(10, GetItemInfo(id)) or "Interface\\Icons\\INV_Misc_QuestionMark"
    end
    local function UpdateWalletHeader()
        local active = Area52Wallet.rows ~= nil
        PositionWalletCounter("SP", 76, active, -115, -147.5)
        PositionWalletCounter("DP", 190, active, -17, -49.5)
        RefreshSelectedWalletAffordability()
        if not Area52Wallet.rows then
            SetPortraitToTexture(Store.SPCounter_Icon, "Interface\\Icons\\inv_archaeology_70_demon_orbofinnerchaos")
            SetPortraitToTexture(Store.DPCounter_Icon, "Interface\\Store\\dp_icon")
            UpdateBalance(GetAscensionDonationPoints(), GetItemCount(ItemData.SEASONAL_POINTS))
            return
        end
        UpdateBalance()
        if Store.ItemInternal and Store.ItemInternal ~= 0 then showMasterPrice(Store.ItemInternal) end
        SetPortraitToTexture(Store.SPCounter_Icon, WalletCurrencyIcon(975001))
        SetPortraitToTexture(Store.DPCounter_Icon, WalletCurrencyIcon(375250))
    end
    Area52Wallet.Listen(UpdateWalletHeader)
    Store:HookScript("OnShow", UpdateWalletHeader)
    local iconUpdates = CreateFrame("Frame", nil, Store)
    iconUpdates:RegisterEvent("GET_ITEM_INFO_RECEIVED")
    iconUpdates:SetScript("OnEvent", function(_, _, itemID)
        if Area52Wallet.rows and (itemID == 975001 or itemID == 375250) then UpdateWalletHeader() end
    end)
    for _, pair in ipairs({{Store.SPCounterHintButton, 975001}, {Store.DPCounterHintButton, 375250}}) do
        local button, currency = pair[1], pair[2]
        local oldEnter, oldClick = button:GetScript("OnEnter"), button:GetScript("OnClick")
        button:SetScript("OnEnter", function(self)
            if not Area52Wallet.rows then if oldEnter then oldEnter(self) end return end
            GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
            GameTooltip:SetHyperlink("item:" .. currency)
            GameTooltip:AddLine(Area52Wallet.Balance(currency) or "0", 1, 1, 1)
            GameTooltip:AddLine("Shared across this account on this realm", 1, 0.82, 0)
            GameTooltip:Show()
        end)
        button:SetScript("OnClick", function(self)
            if not Area52Wallet.rows and oldClick then oldClick(self) end
        end)
    end
end
