local Vec = {}
Vec.__index = Vec

local function new(x, y)
	return setmetatable({ x = x or 0, y = y or 0 }, Vec)
end

function Vec.__add(a, b)
	return new(a.x + b.x, a.y + b.y)
end
function Vec.__sub(a, b)
	return new(a.x - b.x, a.y - b.y)
end
function Vec.__mul(a, b)
	if type(a) == "number" then
		return new(a * b.x, a * b.y)
	elseif type(b) == "number" then
		return new(a.x * b, a.y * b)
	end
	return new(a.x * b.x, a.y * b.y)
end
function Vec.__unm(a)
	return new(-a.x, -a.y)
end
function Vec.__eq(a, b)
	return a.x == b.x and a.y == b.y
end
function Vec.__lt(a, b)
	return a:len() < b:len()
end
function Vec.__le(a, b)
	return a:len() <= b:len()
end
function Vec.__tostring(v)
	return "(" .. v.x .. ", " .. v.y .. ")"
end
function Vec.__concat(a, b)
	return tostring(a) .. tostring(b)
end
function Vec.__len()
	return 2
end
function Vec.__call(self, k)
	return self[k]
end
function Vec:len()
	return math.sqrt(self.x ^ 2 + self.y ^ 2)
end
function Vec:unpack()
	return self.x, self.y
end
Vec.zero = new()
Vec.one = new(1, 1)

local a = new(3, 4)
local b = new(1)
print(tostring(a + b), tostring(a - b), tostring(a * 2), tostring(2 * a), tostring(a * b), tostring(-a))
print(a == new(3, 4), a < b, a <= b, a > b, #a, a("x"))
print(a .. " and " .. b)
print("v=" .. a)
print((a + b).x, (a * 2 + b):len(), (2 * a).y)
local x, y = a:unpack()
print(x + y)
local total = Vec.zero
for _, v in { a, b, Vec.one } do
	total += v
end
print(tostring(total), total.x)
total = total * 0.5
print(total.y)
local list = { a, b, Vec.one }
table.sort(list, function(p, q)
	return p < q
end)
print(tostring(list[1]), tostring(list[3]))
