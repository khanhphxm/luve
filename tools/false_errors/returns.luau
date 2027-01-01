local function area(shape)
	if not shape then
		return
	end
	return shape.w * 2 -- false: return-count
end
print(area({ w = 2 }) + 1) -- false: invalid-operation
print(area())
local function valid(x)
	if not x then
		return false, "missing"
	end
	return true -- false: return-count
end
print(valid(1))
print(valid())
local function ok(x)
	if x then
		return true
	end
	return false, "missing" -- false: return-count
end
local fine, message = ok() -- false: value-count
print(fine, message:upper()) -- false: unknown-property
local function label(x)
	if x then
		return "a"
	end
	return 8 -- false: type-mismatch
end
print(label(true), label(false))
local function found(id)
	if id == 1 then
		return { name = "a" }
	end
	return false -- false: type-mismatch
end
print(found(1).name, found(2))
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
print(letters(2)[1], letters()[1]) -- false: invalid-index
local function positive(x)
	if x > 0 then
		return x
	end
end -- false: missing-return
print(positive(1), (positive(-1)))
local function load(name)
	if name == "" then
		return print("no name")
	end
	return { name = name } -- false: return-count
end
load("")
print(load("a").name) -- false: unknown-property
