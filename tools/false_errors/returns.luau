local function area(shape)
	if not shape then
		return
	end
	return shape.w * 2
end
print(area({ w = 2 }) + 1) -- false: optional-value
print(area())
local function valid(x)
	if not x then
		return false, "missing"
	end
	return true
end
print(valid(1))
print(valid())
local function ok(x)
	if x then
		return true
	end
	return false, "missing"
end
local fine, message = ok()
print(fine, message:upper())
local function label(x)
	if x then
		return "a"
	end
	return 8
end
print(label(true), label(false))
local function found(id)
	if id == 1 then
		return { name = "a" }
	end
	return false
end
print(found(1).name, found(2)) -- false: missing-union-property
local function letters(n)
	if n == nil then
		return {}
	end
	local out = {}
	for i = 1, n do
		out[i] = "l" .. i
	end
	return out
end
print(letters(2)[1], letters()[1])
local function positive(x)
	if x > 0 then
		return x
	end
end
print(positive(1), (positive(-1)))
local function load(name)
	if name == "" then
		return print("no name")
	end
	return { name = name }
end
load("")
print(load("a").name) -- false: optional-value
