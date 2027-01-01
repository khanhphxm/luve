local Derived = require("./lib/derived")
local a = require("./lib/cycle_a")
local helpers = require("./lib/helpers")
local d = Derived.new("x")
print(d:hello(), d.name, d:getObject()) -- false: unknown-property
print(a.go())
print(helpers.stored().n) -- false: argument-count
print(helpers.default().n, helpers.default(2).n) -- false: argument-count
print(helpers.assigned().n) -- false: argument-count
print(helpers.try(function() -- false: type-mismatch
	print("no result")
end))
for _, name in ("red blue green"):split(" ") do
	print(helpers.colors[name]) -- false: invalid-index
end
helpers.list[1] = "a"
helpers.byId[1001] = { price = 2 }
print(helpers.list[1]:upper(), helpers.byId[1001].price)
local made = helpers.make()
made[1] = "b"
print(made[1], #made)
