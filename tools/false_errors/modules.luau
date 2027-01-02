-- What a module gives, as another file uses it.
local Counter = require("./lib/counter")
local Derived = require("./lib/derived")
local cycle = require("./lib/cycle_a")
local options = require("./lib/options")
local state = require("./lib/state")

local counter = Counter.new()
local labeled = Counter.new(10)
labeled.label = "b"
print(counter.n, labeled.label, #Counter.all(), Counter.all()[1].n, Counter.all()[2].label) -- false: unknown-property

state.player = { hp = 5 }
print(state.player.hp) -- false: unknown-property

print(options.sum(vector.create(1, 2, 3)), options.sum({ x = 1, y = 1, z = 1 })) -- false: type-mismatch

local derived = Derived.new("x")
print(derived:hello(), derived.name, derived:getObject())
print(cycle.go())
