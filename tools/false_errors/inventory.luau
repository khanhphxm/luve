local Inventory = require("./lib/inventory")

local changes = {}
local bag = Inventory.new({
	capacity = 10,
	onChange = function(item, delta)
		table.insert(changes, `{item.id}{delta}`)
	end,
})
print(bag:add({ id = "sword", kind = "weapon", amount = 1, damage = 5 }))
print(bag:add({ id = "apple", kind = "food", amount = 3, heals = 2, tags = { "fruit" } }))
local stone = { id = "stone", kind = "misc" :: "misc", amount = 9 }
local ok, problem = bag:add(stone) -- false: type-mismatch
print(ok, problem)
if not ok and problem then
	print(problem:upper())
end
print(bag:use("sword"), bag:use("apple"), bag:use("nothing"))
local food = bag:find(function(item)
	return item.kind == "food"
end)
if food and food.tags then
	print(food.id, food.tags[1]:upper(), food.amount)
end
local summary = bag:summary()
print(summary.food, summary.weapon, summary.misc)
local taken = bag:remove("sword")
print(taken and taken.id, bag:remove("sword"), #bag.order)
print(table.concat(changes, " "), #bag.history, bag.history[1].id)

local function describe(target: Inventory.Inventory, detail)
	local lines = {}
	for index, id in target.order do
		local item = target.items[id]
		lines[index] = if detail then `{id}: {item.amount} {item.kind}` else id
	end
	return table.concat(lines, ", ")
end
print(describe(bag), describe(bag, true))
print(Inventory.new().capacity, Inventory.new({ capacity = 3 }):count())
