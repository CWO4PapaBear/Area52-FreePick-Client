from pathlib import Path
from lupa.lua51 import LuaRuntime
T=Path(__file__).resolve().parent
lua=LuaRuntime(unpack_returned_tuples=True)
lua.execute('''
function Region()
 local r={scripts={}}
 function r:ClearAllPoints() self.point=nil end
 function r:SetPoint(...) self.point={...} end
 function r:SetSize(w,h) self.w=w self.h=h end
 function r:SetTexture(v) self.texture=v end
 function r:SetVertexColor(...) self.color={...} end
 function r:SetJustifyH(v) self.justify=v end
 function r:SetText(v) self.text=v end
 function r:GetScript(v) return self.scripts[v] end
 function r:SetScript(k,v) self.scripts[k]=v end
 function r:HookScript(k,v) self.scripts[k]=v end
 function r:RegisterEvent(v) self.event=v end
 return r
end
Store=Region(); Addon={AwTexPath="Assets/"}; ItemData={SEASONAL_POINTS=99}
for _,p in ipairs({"SP","DP"}) do for _,s in ipairs({"Counter_BackgroundTexture","Counter_Icon","Counter_Text","CounterHintButton"}) do Store[p..s]=Region() end end
local old=0
Store.DPCounterHintButton:SetScript("OnClick",function() old=old+1 end)
function OldClicks() return old end
icons={[975001]="bazaar-icon",[375250]="rune-icon"}; infos={}
function GetItemIcon(id) return icons[id] end
function GetItemInfo(id) return nil,nil,nil,nil,nil,nil,nil,nil,nil,infos[id] end
function SetPortraitToTexture(region,icon) region.icon=icon end
function CreateFrame() iconFrame=Region(); return iconFrame end
function RefreshSelectedWalletAffordability() end
function UpdateBalance() updates=(updates or 0)+1 end
function GetAscensionDonationPoints() return 0 end
function GetItemCount() return 0 end
function showMasterPrice() end
Area52Wallet={rows={},Balance=function() return "18446744073709551615" end,Listen=function(f) listener=f end}
GameTooltip={SetOwner=function() end,SetHyperlink=function(_,v) tooltip=v end,AddLine=function() end,Show=function() end}
''')
lua.execute((T/'header.lua').read_text())
lua.execute('''
listener()
assert(Store.SPCounter_Icon.icon=="bazaar-icon" and Store.DPCounter_Icon.icon=="rune-icon")
assert(Store.SPCounter_BackgroundTexture.point[4]==121 and Store.DPCounter_BackgroundTexture.point[4]==235)
assert(76+110<190 and 190+110<447)
assert(Store.SPCounter_BackgroundTexture.texture=="Assets/Collections\\\\DP_Counter")
assert(Store.DPCounter_BackgroundTexture.texture=="Assets/Collections\\\\SP_Counter")
assert(Store.SPCounter_Text.justify=="LEFT" and Store.SPCounter_Text.point[4]==3)
assert(Store.SPCounter_Text.point[2]==Store.SPCounter_Icon and Store.SPCounter_Text.point[3]=="RIGHT")
assert(Store.SPCounterHintButton.w==110 and Store.DPCounterHintButton.h==24)
Store.DPCounterHintButton.scripts.OnEnter(Store.DPCounterHintButton);assert(tooltip=="item:375250")
Store.DPCounterHintButton.scripts.OnClick();assert(OldClicks()==0)
icons[975001]=nil;listener();assert(Store.SPCounter_Icon.icon=="Interface\\\\Icons\\\\INV_Misc_QuestionMark")
infos[975001]="cached-bazaar";iconFrame.scripts.OnEvent(nil,nil,975001);assert(Store.SPCounter_Icon.icon=="cached-bazaar")
local count=updates;iconFrame.scripts.OnEvent(nil,nil,42);assert(updates==count)
Area52Wallet.rows=nil;listener();assert(Store.SPCounter_BackgroundTexture.point[1]=="CENTER")
assert(Store.SPCounter_BackgroundTexture.point[2]==-115 and Store.SPCounterHintButton.w==38)
Store.DPCounterHintButton.scripts.OnClick();assert(OldClicks()==1)
Area52Wallet.rows={};Store.scripts.OnShow();assert(Store.DPCounter_BackgroundTexture.point[4]==235)
''')
print('PASS actual Lua header: currency icons, decorative backgrounds, three-pixel spacing, delayed item data, left anchors, reset/reopen and tooltip behavior')
