local function sum(...)
	local total = 0
	for _, v in { ... } do
		total += v
	end
	return total
end
print(sum(), sum(1), sum(1, 2, 3))

local function bind(fn, ...)
	local bound = { ... }
	local n = select("#", ...)
	return function(...)
		local args = table.clone(bound)
		for i = 1, select("#", ...) do
			args[n + i] = (select(i, ...))
		end
		return fn(unpack(args, 1, n + select("#", ...)))
	end
end
print(bind(sum, 1, 2)(3, 4))
print(bind(math.max, 10)(3))

local function pack(...)
	return { n = select("#", ...), ... }
end
local p = pack(1, nil, 3)
print(p.n, p[1], p[2], p[3])

local function tail(_, ...)
	return ...
end
print(tail(1, 2, 3))
local function count(...)
	return select("#", ...)
end
print(count(tail(1)), count(nil, nil))

local function map(list, fn, ...)
	local out = {}
	for i, v in ipairs(list) do
		out[i] = fn(v, ...)
	end
	return out
end
print(table.concat(map({ 1, 2 }, function(v, k)
	return v * k
end, 10), " "))
print(table.concat(map({ "a", "b" }, string.rep, 2), " "))
print(table.concat(map({ "a", "b" }, string.upper), " "))

local function log(fmt, ...)
	print(string.format(fmt, ...))
end
log("%d %s", 1, "x")
log("plain")

local function swap(a, b)
	return b, a
end
local x, y = swap(1, "one")
print(x:upper(), y + 1)
local function multi()
	return 1, 2, 3
end
local t = { multi(), multi() }
print(#t)
local a, b, c, d = multi() -- false: value-count
print(a, b, c, d)
print((multi()))
local function varret(n)
	if n == 0 then
		return
	elseif n == 1 then
		return 1 -- false: return-count
	end
	return 1, 2 -- false: return-count
end
local r1, r2 = varret(2) -- false: value-count
print(r1 + r2) -- false: invalid-operation
print(varret(0))
print(varret(1))

local function optional(a, b, c)
	if b == nil and c == nil then
		return a
	end
	return a + (b or 0) + (c or 0)
end
print(optional(1), optional(1, 2), optional(1, 2, 3), optional(1, nil, 3))
