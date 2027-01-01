local cache = {}

local function expensive(n)
	return { id = n, text = string.rep("x", n) }
end

local function get(n)
	local hit = cache[n]
	if hit then
		return hit
	end
	hit = expensive(n)
	cache[n] = hit
	return hit
end

print(get(3).text, get(3) == get(3))

local memo = setmetatable({}, { __mode = "k" })
local function size(t)
	if memo[t] == nil then
		local n = 0
		for _ in pairs(t) do
			n += 1
		end
		memo[t] = n
	end
	return memo[t]
end
print(size({ 1, 2, a = 3 }))

local instance
local function getInstance()
	if not instance then
		instance = { started = false, jobs = {} }
	end
	return instance
end
getInstance().started = true
table.insert(getInstance().jobs, "a")
print(instance.started, #instance.jobs)

local fib = setmetatable({ 1, 1 }, {
	__index = function(self, n)
		local v = self[n - 1] + self[n - 2]
		rawset(self, n, v)
		return v
	end,
})
print(fib[30])

local config
local function load()
	config = { volume = 5, keys = { jump = "space" } }
end
local function volume()
	return config.volume
end
load()
print(volume(), config.keys.jump)
config = nil
local ok = pcall(volume)
print(ok)
load()
print(config.volume + 1)

local lastUsed = {}
local function touch(key)
	lastUsed[key] = (lastUsed[key] or 0) + 1
	return lastUsed[key]
end
touch("a")
touch("a")
print(touch("a"), lastUsed.a, lastUsed.b)
