local function deepCopy(t, seen)
	if type(t) ~= "table" then
		return t
	end
	seen = seen or {}
	if seen[t] then
		return seen[t]
	end
	local copy = {}
	seen[t] = copy
	for k, v in pairs(t) do
		copy[deepCopy(k, seen)] = deepCopy(v, seen)
	end
	return setmetatable(copy, getmetatable(t))
end
local src = { a = { b = { 1, 2 } }, name = "x" }
src.self = src
local cp = deepCopy(src)
print(cp.a.b[2], cp.self == cp, cp.name:upper(), cp.a ~= src.a)

local function merge(base, ...)
	local out = table.clone(base)
	for _, extra in { ... } do
		for k, v in extra do
			if type(v) == "table" and type(out[k]) == "table" then
				out[k] = merge(out[k], v)
			else
				out[k] = v
			end
		end
	end
	return out
end
local m = merge({ a = 1, sub = { x = 1 } }, { b = 2, sub = { y = 2 } }, { c = "z" })
print(m.a, m.b, m.c, m.sub.x, m.sub.y)

local function filter(list, pred)
	local out = {}
	for _, v in ipairs(list) do
		if pred(v) then
			out[#out + 1] = v
		end
	end
	return out
end
local function reduce(list, fn, init)
	local acc = init
	for i, v in ipairs(list) do
		if acc == nil then
			acc = v
		else
			acc = fn(acc, v, i)
		end
	end
	return acc
end
local function keys(t)
	local out = {}
	for k in pairs(t) do
		table.insert(out, k)
	end
	table.sort(out)
	return out
end
local nums = { 1, 2, 3, 4 }
print(#filter(nums, function(v) return v % 2 == 0 end))
print(reduce(nums, function(a, b) return a + b end))
print(reduce(nums, function(a, b) return a .. b end, ""))
print(reduce(nums, function(acc, v) acc[v] = true return acc end, {})[3])
print(reduce({}, math.max))
print(table.concat(keys({ b = 1, a = 2 }), ","))
local people = { { name = "Bo", age = 3 }, { name = "Al", age = 9 }, { name = "Cy" } }
table.sort(people, function(a, b)
	return (a.age or 0) < (b.age or 0)
end)
print(people[1].name, people[3].name)
local groups = {}
for _, p in people do
	local key = if p.age and p.age > 5 then "old" else "young" -- false: missing-union-property
	if not groups[key] then
		groups[key] = {}
	end
	table.insert(groups[key], p.name)
end
print(#groups.old, #groups.young, groups.none)
local idx = table.find(nums, 3)
print(idx + 1, table.find(nums, 99)) -- false: optional-value
if idx then
	table.remove(nums, idx)
end
print(#nums)
local function equals(a, b)
	if a == b then
		return true
	end
	if type(a) ~= "table" or type(b) ~= "table" then
		return false
	end
	for k, v in a do
		if not equals(v, b[k]) then
			return false
		end
	end
	for k in b do
		if a[k] == nil then
			return false
		end
	end
	return true
end
print(equals({ 1, { 2 } }, { 1, { 2 } }), equals({ 1 }, { 1, 2 }), equals(1, "1"))
local function flatten(t, out)
	out = out or {}
	for _, v in t do
		if type(v) == "table" then
			flatten(v, out)
		else
			table.insert(out, v)
		end
	end
	return out
end
print(table.concat(flatten({ 1, { 2, { 3 } }, 4 }), ""))
local function compose(...)
	local fns = { ... }
	return function(x)
		for i = #fns, 1, -1 do
			x = fns[i](x)
		end
		return x
	end
end
print(compose(tostring, function(x) return x + 1 end)(1))
local function curry(f, n)
	n = n or 2
	local function step(args, left)
		return function(x)
			local a = table.clone(args)
			a[#a + 1] = x
			if left == 1 then
				return f(table.unpack(a))
			end
			return step(a, left - 1)
		end
	end
	return step({}, n)
end
print(curry(math.pow)(2)(3), curry(function(a, b, c) return a + b + c end, 3)(1)(2)(3))
local function once(fn)
	local done, result = false, nil
	return function(...)
		if not done then
			done = true
			result = fn(...)
		end
		return result
	end
end
local init = once(function(v) return { v = v } end)
print(init(1).v, init(2).v)
local function debounce(fn, n)
	local calls = 0
	local last
	return function(v)
		calls += 1
		last = v
		if calls >= n then
			calls = 0
			fn(last)
			last = nil
		end
	end
end
local d = debounce(print, 2)
d("a")
d("b")
d("c")
local a, b, c
a = 1
b, c = a + 1, a + 2
print(a + b + c)
local best
local bestScore = -math.huge
for name, score in { x = 1, y = 5, z = 3 } do
	if score > bestScore then
		best, bestScore = name, score
	end
end
print(best:upper(), bestScore)
