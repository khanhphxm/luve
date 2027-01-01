local MyError = {}
MyError.__index = MyError
MyError.__tostring = function(e)
	return "MyError: " .. e.message
end
function MyError.new(message, code)
	return setmetatable({ message = message, code = code }, MyError)
end
local function risky(n)
	if n == 0 then
		error(MyError.new("zero", 7))
	elseif n == 1 then
		error("one", 0)
	elseif n == 2 then
		local t = nil
		return t.x
	end
	return n, n * 2
end
for i = 0, 3 do
	local ok, err, extra = pcall(risky, i) -- false: value-count
	if ok then
		print("ok", err + extra)
	elseif type(err) == "table" then
		print(tostring(err), err.code, err.message)
	else
		print("text", #err > 0)
	end
end
local ok, e = pcall(error, { code = 5 })
print(ok, e.code)
local ok2, res = xpcall(function(a, b)
	return a + b
end, debug.traceback, 1, 2)
print(ok2, res + 1)
local _, msg = xpcall(function()
	error("inner", 0)
end, function(m)
	return "handled " .. m
end)
print(msg:upper())
local function try(fn, ...)
	local r = table.pack(pcall(fn, ...))
	if not r[1] then
		return nil, r[2]
	end
	return table.unpack(r, 2, r.n) -- false: return-count
end
print(try(risky, 1))
local a, b = try(risky, 5)
print(a + b) -- false: invalid-operation
local function open(name)
	if name == "" then
		return nil, "empty name"
	end
	return { name = name, closed = false } -- false: return-count
end
local f, why = open("")
print(f, why)
f, why = open("x")
print(f.name, f.closed, why) -- false: optional-value
local g = assert(open("y"))
print(g.name)
print(select(2, pcall(function() return assert(open("")) end)))
local function must(v, text)
	if v == nil then
		error(text or "missing")
	end
	return v
end
print(must(5) + 1, must("x"):upper())
local done = false
local result
local okk, emsg = pcall(function()
	result = { 1, 2 }
	done = true
end)
print(okk, emsg, done, result[1])
local cleanup = {}
local function defer(fn)
	cleanup[#cleanup + 1] = fn
end
defer(function() print("a") end)
defer(function() print("b") end)
for i = #cleanup, 1, -1 do
	cleanup[i]()
	cleanup[i] = nil
end
print(next(cleanup))
