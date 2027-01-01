local function area(shape)
	local isCircle = shape.kind == "circle"
	local hasSize = shape.size ~= nil
	if isCircle then
		return shape.r * shape.r
	end
	if not hasSize then
		return 0
	end
	return shape.size.w * shape.size.h
end
print(area({ kind = "circle", r = 2 })) -- false: missing-field
print(area({ kind = "rect", size = { w = 2, h = 3 } }))
print(area({ kind = "none" })) -- false: missing-field

local function greet(name, options)
	options = options or {}
	local prefix = options.prefix or "Hello"
	local suffix = options.suffix and (" " .. options.suffix) or ""
	name = name or "world"
	return prefix .. " " .. name .. suffix
end
print(greet())
print(greet("Ann"))
print(greet("Bob", { prefix = "Hi" }))
print(greet("Cid", { suffix = "!" }))

local function first(list, predicate)
	local found
	for _, v in ipairs(list) do
		if predicate(v) then
			found = v
			break
		end
	end
	if found == nil then
		return nil, "nothing found"
	end
	return found
end
local v, err = first({ 1, 2, 3 }, function(x)
	return x > 1
end)
print(v, err)
v, err = first({}, function()
	return true
end)
print(v, err)
if err then
	print(err:upper())
end

local function parse(text)
	local key, value = text:match("^(%w+)=(%w+)$")
	if not key then
		return nil
	end
	local num = tonumber(value)
	local isNumber = num ~= nil
	if isNumber then
		return key, num + 1 -- false: optional-value
	end
	return key, value:lower()
end
print(parse("a=1"))
print(parse("b=XY"))
print(parse("??"))

local function check(x)
	assert(x, "need x")
	assert(type(x) == "table", "need table")
	return x.a
end
print(check({ a = 1 }))
print(pcall(check))

local state = nil
local function start()
	if state ~= nil then
		return false
	end
	state = { time = 0 }
	return true
end
local function step(dt)
	if state == nil then
		return
	end
	state.time += dt
	if state.time > 1 then
		state = nil
	end
end
print(start(), start())
step(0.5)
print(state.time)
step(0.6)
print(state)
print(start())
print(state.time)
