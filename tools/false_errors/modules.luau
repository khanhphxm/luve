local Counter = require("./lib/counter")
local config = require("./lib/config")
local state = require("./lib/state")
local c = Counter.new() -- false: argument-count
c:inc()
c:inc(5)
print(c.n, c:last() + 1, Counter.instances)
local d = Counter.new(10)
d.label = "second" -- false: unknown-property
print(d.label, #Counter.all(), Counter.all()[1].n, Counter.all()[2].label) -- false: unknown-property
config.set("name", "game")
print(config.name, config.get("name"), config.get("nope", 3) + 1)
config.name = "other" -- false: type-mismatch
print(config.name:upper()) -- false: unknown-property
config.on("hi", function(who)
	return "hi " .. who
end)
print(config.emit("hi", "Bo"))
print(config.emit("no"))
config.handlers.bye = print
config.handlers.bye("x") -- false: cannot-call
config.limits.min = 1 -- false: unknown-property
print(config.limits.min + config.limits.max) -- false: unknown-property
print(state.get())
state.set({ level = 3 })
print(state.get().level, state.require().level + 1)
state.player = { hp = 5 } -- false: type-mismatch
print(state.player.hp) -- false: unknown-property
state.items.sword = { dmg = 2 } -- false: unknown-property
print(state.items.sword.dmg) -- false: unknown-property
state.extra = function() return 1 end -- false: unknown-property
print(state.extra()) -- false: unknown-property
function Counter:reset() -- false: unknown-property
	self.n = 0
	return self
end
print(d:reset().n, c:reset():inc()) -- false: unknown-property
