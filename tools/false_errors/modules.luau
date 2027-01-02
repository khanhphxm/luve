local Counter = require("./lib/counter")
local config = require("./lib/config")
local state = require("./lib/state")
local c = Counter.new()
c:inc()
c:inc(5)
print(c.n, c:last() + 1, Counter.instances)
local d = Counter.new(10)
d.label = "second"
print(d.label, #Counter.all(), Counter.all()[1].n, Counter.all()[2].label) -- false: unknown-property
config.set("name", "game")
print(config.name, config.get("name"), config.get("nope", 3) + 1)
config.name = "other"
print(config.name:upper())
config.on("hi", function(who)
	return "hi " .. who
end)
print(config.emit("hi", "Bo"))
print(config.emit("no"))
config.handlers.bye = print
config.handlers.bye("x")
config.limits.min = 1
print(config.limits.min + config.limits.max)
print(state.get())
state.set({ level = 3 })
print(state.get().level, state.require().level + 1)
state.player = { hp = 5 }
print(state.player.hp) -- false: unknown-property
state.items.sword = { dmg = 2 }
print(state.items.sword.dmg)
state.extra = function() return 1 end
print(state.extra())
function Counter:reset()
	self.n = 0
	return self
end
print(d:reset().n, c:reset():inc())
