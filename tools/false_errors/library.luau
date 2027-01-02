-- Calls of Luau's library that work, above all those that turn numbers into strings and back.
local text = "abc"
print(math.floor(text:find("b"))) -- false: type-mismatch
local score = 1234
print(string.len(score), string.reverse(score)) -- false: type-mismatch
for _, digit in string.split(score, "") do -- false: type-mismatch
	print(digit)
end
print(string.rep("=", "3"), string.char("65"), math.max("3", 2)) -- false: type-mismatch

local number = ("x=12.5"):match("[%d.]+")
print(math.floor(number)) -- false: type-mismatch
local function round(value: string)
	return math.floor(value) -- false: type-mismatch
end
print(round("2.5"))

local next = coroutine.wrap(function()
	for i = 1, 3 do
		coroutine.yield(i)
	end
end)
print(next() + next())
local nextId: () -> number = coroutine.wrap(function()
	while true do
		coroutine.yield(1)
	end
end)
print(nextId())

print((("a b"):gsub("%w", function(c)
	if c == "a" then
		return 1
	end
end)))
print((text:gsub("%w+", function()
	return nil
end)))
local ESCAPES = table.freeze({ ["<"] = "&lt;" })
print((string.gsub("<a>", "<", ESCAPES)))
print(#"1.2.3" - #("1.2.3"):gsub("%.", ""))

local s = "Hello World"
print(s:upper(), s:len(), #s, s:sub(1, 5), s:byte())
local first, last = s:find("World")
print(first, last, s:sub(first, last)) -- false: type-mismatch
for k, v in ("a=1,b=2"):gmatch("(%w+)=(%w+)") do
	print(k:upper(), tonumber(v) * 2) -- false: optional-value
end
local y, m = ("2024-01-02"):match("(%d+)-(%d+)")
print(tonumber(y) + tonumber(m)) -- false: optional-value
local digits = s:match("^%a+", 1)
print(#digits) -- false: optional-value
local nums = { 1, 2, 3, 4 }
print(table.find(nums, 3) + 1, table.find(nums, 99)) -- false: optional-value
