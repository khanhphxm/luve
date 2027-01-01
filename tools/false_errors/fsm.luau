local Machine = {}
Machine.__index = Machine
function Machine.new(def)
	local self = setmetatable({}, Machine)
	self.states = def.states
	self.current = def.initial
	self.data = def.data or {}
	self.history = {}
	self.listeners = {}
	for name, state in pairs(self.states) do
		state.name = name
	end
	return self
end
function Machine:can(event)
	local state = self.states[self.current]
	return state.on ~= nil and state.on[event] ~= nil
end
function Machine:send(event, ...)
	if not self:can(event) then
		return false, "no " .. event .. " in " .. self.current
	end
	local target = self.states[self.current].on[event]
	local from = self.states[self.current]
	if type(target) == "function" then
		target = target(self.data, ...)
	end
	if from.exit then
		from.exit(self.data)
	end
	table.insert(self.history, self.current)
	self.current = target
	local to = self.states[target]
	if to.enter then
		to.enter(self.data, ...)
	end
	for _, l in self.listeners do
		l(from.name, to.name)
	end
	return true
end
function Machine:undo()
	local prev = table.remove(self.history)
	if prev then
		self.current = prev
	end
	return prev
end
local m = Machine.new({
	initial = "idle",
	data = { coins = 0 },
	states = {
		idle = {
			on = {
				coin = function(data, n)
					data.coins += n
					return if data.coins >= 2 then "ready" else "idle"
				end,
			},
		},
		ready = {
			enter = function(data)
				data.opened = os.clock() >= 0
			end,
			on = { push = "idle" },
			exit = function(data)
				data.coins = 0
			end,
		},
		broken = {},
	},
})
table.insert(m.listeners, function(a, b)
	print(a, "->", b)
end)
print(m:send("push"))
print(m:send("coin", 1))
print(m:send("coin", 1))
print(m.data.coins, m.data.opened) -- false: missing-union-property, unknown-property
print(m:send("push"))
print(m.data.coins) -- false: missing-union-property
print(m:undo(), m.current)
m.current = "broken"
print(m:can("x"))
