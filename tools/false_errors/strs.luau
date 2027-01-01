local s = "Hello World"
print(s:upper(), s:len(), #s, s:sub(1, 5), s:byte(), s:rep(2, "-")) -- false: argument-count, checked-call*
print(("x"):rep(3), ("%d"):format(5))
local first, last = s:find("World")
print(first, last, s:sub(first, last)) -- false: type-mismatch
local parts = s:split(" ")
print(parts[1]:lower(), parts[2]:lower())
for word in s:gmatch("%a+") do
	print(word:sub(1, 1))
end
for k, v in ("a=1,b=2"):gmatch("(%w+)=(%w+)") do
	print(k:upper(), v + 1, tonumber(v) * 2) -- false: invalid-operation, optional-value
end
local r, n = s:gsub("o", "0")
print(r, n)
print((s:gsub("%w+", { Hello = "Bye" })))
print((s:gsub("%w+", function(w)
	if w == "Hello" then
		return "Yo"
	end
	return nil -- false: type-mismatch
end)))
local function trim(str)
	return (str:gsub("^%s+", ""):gsub("%s+$", ""))
end
print("[" .. trim("  a b ") .. "]")
local function startsWith(str, prefix)
	return str:sub(1, #prefix) == prefix
end
print(startsWith(s, "He"))
local y, m, d = ("2024-01-02"):match("(%d+)-(%d+)-(%d+)")
print(y + 0, m * 1, d / 1) -- false: invalid-operation
print(tonumber(y) + tonumber(m)) -- false: optional-value
print("10" + 5, "3" * "4", 10 .. 20) -- false: invalid-operation
local chars = {}
for i = 1, #s do
	chars[#chars + 1] = s:sub(i, i)
end
print(#chars, table.concat(chars, "", 1, 3))
local lines = {}
for line in ("a\nb\n\nc"):gmatch("([^\n]*)\n?") do
	lines[#lines + 1] = line
end
print(#lines)
local hex = string.format("%02x%02x", 255, 1)
print(hex, tonumber(hex, 16))
print(string.char(72, 105), string.byte("AB", 1, 2))
local function pad(v, width)
	local text = tostring(v)
	while #text < width do
		text = " " .. text
	end
	return text
end
print(pad(5, 3))
local pos = 1
local tokens = {}
local src = "12 + ab"
while pos <= #src do
	local c = src:sub(pos, pos)
	if c:match("%d") then
		local num = src:match("^%d+", pos)
		tokens[#tokens + 1] = { type = "number", value = tonumber(num) }
		pos += #num -- false: optional-value
	elseif c:match("%a") then
		local name = src:match("^%a+", pos)
		tokens[#tokens + 1] = { type = "name", value = name }
		pos += #name -- false: optional-value
	elseif c == " " then
		pos += 1
	else
		tokens[#tokens + 1] = { type = c }
		pos += 1
	end
end
for _, t in tokens do
	print(t.type, t.value)
end
print(tokens[1].value + 1, tokens[3].value:upper()) -- false: optional-value, unknown-property
print(`{s} has {#s} chars, {1 + 1}`)
print(utf8.char(8364), utf8.len("aé"))
for p, c in utf8.codes("aé") do
	print(p, c)
end
