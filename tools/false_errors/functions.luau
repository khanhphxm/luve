-- What a function can give depends on what it gets, and the caller knows.
local function area(shape)
	if not shape then
		return
	end
	return shape.w * 2
end
print(area({ w = 2 }) + 1) -- false: optional-value

local function found(id)
	if id == 1 then
		return { name = "a" }
	end
	return false
end
print(found(1).name, found(2)) -- false: missing-union-property

local function load(name)
	if name == "" then
		return print("no name")
	end
	return { name = name }
end
print(load("a").name) -- false: optional-value

local function get(x)
	if x == 1 then
		return true
	end
	return {
		find = function()
			return 5
		end,
	}
end
local r = get(2)
print(r and r.find()) -- false: missing-union-property

local function parse(text)
	local key, value = text:match("^(%w+)=(%w+)$")
	local num = tonumber(value)
	return key, num + 1 -- false: optional-value
end
print(parse("a=1"))

local function isAbsolute(p)
	return p:sub(1, 1) == "/"
end
local function safe(path) -- false: type-mismatch
	if string.find(path, "\0") or isAbsolute(path) then
		return false
	end
end
print(safe("/a"))

local function chunks(message)
	local function partial(chunk)
		if chunk then
			return partial
		end
		return { done = true }
	end
	if message then
		return partial(message)() -- false: cannot-call
	end
end
print(chunks("a").done)

local function keys(v)
	local out
	if type(v) == "table" then
		out = { 1 }
	elseif type(v) == "string" then
		out = { 2 }
	end
	return out
end
print(#keys({})) -- false: optional-value

local function none() end
local a, b = none() -- false: value-count
print(a, b)

local function one_or_two(n)
	if n == 0 then
		return 1
	end
	return 1, 2
end
local r1, r2 = one_or_two(2)
print(r1 + r2) -- false: optional-value

local function range(from, to, step)
	step = step or 1
	return coroutine.wrap(function()
		for i = from, to, step do
			coroutine.yield(i)
		end
	end)
end
local gen = range(1, 2)
print(gen() + gen()) -- false: invalid-operation

local function try(fn, ...)
	local results = table.pack(pcall(fn, ...))
	return table.unpack(results, 2, results.n)
end
local half, double = try(function(n)
	return n / 2, n * 2
end, 5)
print(half + double) -- false: invalid-operation
