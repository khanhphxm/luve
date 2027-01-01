local function same(a, b)
	return string.lower(string.gsub(a, " ", "")) == string.lower(b) -- false: argument-count, checked-call*
end
print(same("Left Arm", "leftarm"))
local text = "abc"
print(string.upper(text:gsub("b", ""))) -- false: argument-count, checked-call*
print(math.floor(text:find("b"))) -- false: argument-count, checked-call*, type-mismatch
print(math.atan2(1, 0, 5)) -- false: argument-count, checked-call*
assert(text:find("b")) -- false: argument-count, type-mismatch
assert(string.match(text, "b"))
assert(text:gsub("b", "")) -- false: type-mismatch

local score = 1234
print(string.len(score), string.reverse(score)) -- false: checked-call*, type-mismatch
for _, digit in string.split(score, "") do -- false: checked-call*, type-mismatch
	print(digit)
end
print(string.find("a.b", ".", 1, 1)) -- false: checked-call*, type-mismatch
print(string.rep("=", "3"), string.char("65"), math.max("3", 2)) -- false: checked-call*, type-mismatch
local number = ("x=12.5"):match("[%d.]+")
print(math.floor(number), number * 2) -- false: checked-call*, invalid-operation, type-mismatch
local function round(value: string)
	return math.floor(value) -- false: checked-call*, type-mismatch
end
print(round("1.5"))

local next = coroutine.wrap(function()
	for i = 1, 3 do
		coroutine.yield(i)
	end
end)
print(next() + next()) -- false: invalid-operation
print((("a b"):gsub("%w", function(c)
	if c == "a" then
		return 1 -- false: type-mismatch
	end
end))) -- false: missing-return
