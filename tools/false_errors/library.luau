-- Calls of Luau's library that work, above all those that turn numbers into strings and back.
local text = "abc"
print(math.floor(text:find("b"))) -- false: type-mismatch
print(math.atan2(1, 0, 5)) -- false: argument-count
local score = 1234
print(string.len(score), string.reverse(score)) -- false: type-mismatch
for _, digit in string.split(score, "") do -- false: type-mismatch
	print(digit)
end
print(string.find("a.b", ".", 1, 1)) -- false: type-mismatch
print(string.rep("=", "3"), string.char("65"), math.max("3", 2)) -- false: type-mismatch

local number = ("x=12.5"):match("[%d.]+")
print(math.floor(number), number * 2) -- false: invalid-operation, type-mismatch
local function round(value: string)
	return math.floor(value) -- false: type-mismatch
end
print(round("2.5"))

local next = coroutine.wrap(function()
	for i = 1, 3 do
		coroutine.yield(i)
	end
end)
print(next() + next()) -- false: invalid-operation
local nextId: () -> number = coroutine.wrap(function() -- false: type-mismatch
	while true do
		coroutine.yield(1)
	end
end)
print(nextId())

print((("a b"):gsub("%w", function(c)
	if c == "a" then
		return 1 -- false: type-mismatch
	end
end))) -- false: missing-return
print((text:gsub("%w+", function()
	return nil -- false: type-mismatch
end)))
local ESCAPES = table.freeze({ ["<"] = "&lt;" })
print((string.gsub("<a>", "<", ESCAPES)))
print(#"1.2.3" - #("1.2.3"):gsub("%.", ""))

local s = "Hello World"
print(s:upper(), s:len(), #s, s:sub(1, 5), s:byte(), s:rep(2, "-")) -- false: argument-count
local first, last = s:find("World")
print(first, last, s:sub(first, last)) -- false: type-mismatch
for k, v in ("a=1,b=2"):gmatch("(%w+)=(%w+)") do
	print(k:upper(), v + 1, tonumber(v) * 2) -- false: invalid-operation, optional-value
end
local y, m, d = ("2024-01-02"):match("(%d+)-(%d+)-(%d+)")
print(y + 0, m * 1, d / 1) -- false: invalid-operation
print(tonumber(y) + tonumber(m)) -- false: optional-value
print("10" + 5, "3" * "4", 10 .. 20) -- false: invalid-operation
local digits = s:match("^%a+", 1)
print(#digits) -- false: optional-value
local nums = { 1, 2, 3, 4 }
print(table.find(nums, 3) + 1, table.find(nums, 99)) -- false: optional-value
