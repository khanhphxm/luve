local function readonly(t)
	return setmetatable({}, {
		__index = t,
		__newindex = function(_, k)
			error("can't write " .. tostring(k), 2)
		end,
		__len = function()
			return #t
		end,
	})
end
local days = readonly({ "mon", "tue", first = "mon" })
print(days[1], days.first, #days, days.nope) -- false: unknown-property
print(pcall(function()
	days.x = 1
end))

local function observable(initial)
	local values = initial or {}
	local listeners = {}
	local proxy = {}
	function proxy.onChange(key, fn)
		listeners[key] = listeners[key] or {}
		table.insert(listeners[key], fn)
	end
	return setmetatable(proxy, {
		__index = function(_, k)
			return values[k]
		end,
		__newindex = function(_, k, v)
			local old = values[k]
			values[k] = v
			for _, fn in listeners[k] or {} do
				fn(v, old)
			end
		end,
	})
end
local state = observable({ hp = 10 })
state.onChange("hp", function(new, old)
	print("hp", old, new, new - old)
end)
state.hp = 5
state.hp -= 1
state.name = "Bob"
print(state.hp, state.name:upper(), state.none)

local defaults = { size = 1, color = "red" }
local function withDefaults(t)
	return setmetatable(t, { __index = defaults })
end
local o = withDefaults({ size = 3 })
print(o.size, o.color:upper(), rawget(o, "color"))

local lazy = setmetatable({}, {
	__index = function(t, k)
		local v = { key = k, sub = {} }
		t[k] = v
		return v
	end,
})
lazy.a.sub.x = 1
lazy.b.key = "changed"
print(lazy.a.key, lazy.a.sub.x, lazy.b.key)

local counts = setmetatable({}, { __index = function() return 0 end })
for c in ("hello"):gmatch(".") do
	counts[c] += 1
end
print(counts.l, counts.h, counts.z)

local Account = {}
Account.__index = function(self, key)
	if key == "balance" then
		return self._cents / 100
	end
	return Account[key]
end
Account.__newindex = function(self, key, value)
	if key == "balance" then
		rawset(self, "_cents", value * 100)
	else
		rawset(self, key, value)
	end
end
function Account.new(cents)
	return setmetatable({ _cents = cents }, Account)
end
function Account:deposit(n)
	self._cents += n
	return self.balance
end
local acc = Account.new(1000)
print(acc.balance, acc:deposit(50))
acc.balance = 2
print(acc._cents, acc.balance)
acc.owner = "Ann"
print(acc.owner)
