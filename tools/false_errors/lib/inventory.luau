export type ItemKind = "weapon" | "food" | "misc"
export type Item = {
	id: string,
	kind: ItemKind,
	amount: number,
	damage: number?,
	heals: number?,
	tags: { string }?,
}
export type Options = { capacity: number?, onChange: ((item: Item, delta: number) -> ())? }
type Data = {
	items: { [string]: Item },
	order: { string },
	capacity: number,
	onChange: ((item: Item, delta: number) -> ())?,
	history: { { id: string, delta: number, at: number } },
}

local Inventory = {}
Inventory.__index = Inventory
export type Inventory = typeof(setmetatable({} :: Data, Inventory))

local DEFAULT_CAPACITY = 20
local clock = 0
local function tick()
	clock += 1
	return clock
end

function Inventory.new(options: Options?): Inventory
	local given = options or {}
	return setmetatable({
		items = {},
		order = {},
		capacity = given.capacity or DEFAULT_CAPACITY,
		onChange = given.onChange,
		history = {},
	} :: Data, Inventory)
end

local function record(self, item, delta)
	table.insert(self.history, { id = item.id, delta = delta, at = tick() })
	if self.onChange then
		self.onChange(item, delta)
	end
end

function Inventory.count(self: Inventory): number
	local total = 0
	for _, item in self.items do
		total += item.amount
	end
	return total
end

function Inventory.add(self: Inventory, item: Item): (boolean, string?)
	if self:count() + item.amount > self.capacity then
		return false, "full"
	end
	local known = self.items[item.id]
	if known then
		known.amount += item.amount
	else
		local copy = table.clone(item)
		self.items[item.id] = copy
		table.insert(self.order, item.id)
	end
	record(self, item, item.amount)
	return true -- false: return-count
end

function Inventory.remove(self: Inventory, id: string, amount: number?): Item?
	local item = self.items[id]
	if not item then
		return -- false: return-count
	end
	local taken = math.min(amount or item.amount, item.amount)
	item.amount -= taken
	if item.amount == 0 then
		self.items[id] = nil
		local at = table.find(self.order, id)
		if at then
			table.remove(self.order, at)
		end
	end
	record(self, item, -taken)
	return item
end

function Inventory:find(predicate: (Item) -> boolean): Item?
	for _, id in self.order do
		local item = self.items[id]
		if predicate(item) then
			return item
		end
	end
	return nil
end

function Inventory:use(id)
	local item = self.items[id]
	if not item then
		return 0
	end
	local effect = if item.kind == "weapon" then -(item.damage or 0) elseif item.kind == "food" then item.heals or 1 else 0
	if item.kind == "food" then
		self:remove(id, 1)
	end
	return effect
end

function Inventory.summary(self: Inventory): { [ItemKind]: number }
	local result: { [ItemKind]: number } = {}
	for _, item in self.items do
		result[item.kind] = (result[item.kind] or 0) + item.amount
	end
	return result
end

function Inventory.__len(self: Inventory)
	return #self.order
end

return Inventory
