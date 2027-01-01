local job = { busy = false, state = "idle" }
job.count = 1
function job:work()
	self.busy = true
end
if not job.busy then
	job:work() -- false: unknown-property
	print(job.count) -- false: unknown-property
end
if job.state == "idle" then
	print(job.count) -- false: unknown-property
end
local count = job.busy and job.count -- false: unknown-property
print(count)

local KINDS = table.freeze({ A = true, B = true })
for _, name in ("A C"):split(" ") do
	print(KINDS[name]) -- false: invalid-index
end

local events = { { type = "hit", from = 1 }, { type = "tick", share = 5 } }
for _, event in events do
	if event.from then -- false: missing-union-property
		print(event.from) -- false: missing-union-property
	end
end

local KEY = newproxy()
local function object(value)
	local inner = { value = value }
	function inner.get()
		return inner.value
	end
	return setmetatable({ kind = "b", [KEY] = inner }, {
		__index = {
			getValue = function(self)
				return self[KEY].get()
			end,
		},
	})
end
print(object(1):getValue()) -- false: cannot-call

local Slider = {}
Slider.__index = Slider
function Slider.new()
	return setmetatable({ value = 0, target = false }, Slider)
end
function Slider:set(value)
	self.value = value
	self.target = { name = value }
end
local slider = Slider.new()
slider:set("x")
print(slider.value:upper(), slider.target.name) -- false: unknown-property
function Slider:first(word)
	return word:sub(1, 1)
end
print(slider:first("abc")) -- false: type-mismatch

local Late = {}
local function show()
	return getmetatable(Late).__tostring(Late) -- false: unknown-property
end
setmetatable(Late, {
	__tostring = function()
		return "late"
	end,
})
print(show())
