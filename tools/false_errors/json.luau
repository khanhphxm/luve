local encode

local escapes = { ['"'] = '\\"', ["\\"] = "\\\\", ["\n"] = "\\n" }

local function encodeString(s)
	return '"' .. s:gsub('["\\\n]', escapes) .. '"'
end

local function encodeTable(t, stack)
	stack = stack or {}
	if stack[t] then
		error("circular")
	end
	stack[t] = true
	local out = {}
	if rawget(t, 1) ~= nil or next(t) == nil then
		for _, v in ipairs(t) do
			table.insert(out, encode(v, stack))
		end
		stack[t] = nil
		return "[" .. table.concat(out, ",") .. "]"
	end
	local keys = {}
	for k in pairs(t) do
		if type(k) ~= "string" then
			error("bad key")
		end
		keys[#keys + 1] = k
	end
	table.sort(keys)
	for _, k in ipairs(keys) do
		table.insert(out, encodeString(k) .. ":" .. encode(t[k], stack))
	end
	stack[t] = nil
	return "{" .. table.concat(out, ",") .. "}"
end

local encoders = {
	["nil"] = function() return "null" end,
	["table"] = encodeTable,
	["string"] = encodeString,
	["number"] = function(n)
		if n ~= n then
			error("nan")
		end
		return string.format("%g", n)
	end,
	["boolean"] = tostring,
}

encode = function(v, stack)
	local t = type(v)
	local f = encoders[t]
	if f then
		return f(v, stack)
	end
	error("unexpected type '" .. t .. "'")
end

print(encode({ 1, "a", true, { b = {}, a = "x\ny" } }))
print(encode(nil))
print(pcall(encode, print))

local decodeValue
local function skip(s, i)
	return s:find("%S", i) or #s + 1
end
local function decodeArray(s, i)
	local res = {}
	i = skip(s, i + 1)
	if s:sub(i, i) == "]" then
		return res, i + 1
	end
	while true do
		local v
		v, i = decodeValue(s, i)
		res[#res + 1] = v
		i = skip(s, i)
		local c = s:sub(i, i)
		i = skip(s, i + 1)
		if c == "]" then
			return res, i
		end
		if c ~= "," then
			error("expected , or ]")
		end
	end
end
local function decodeObject(s, i)
	local res = {}
	i = skip(s, i + 1)
	while s:sub(i, i) ~= "}" do
		local key, val
		key, i = decodeValue(s, i)
		i = skip(s, i)
		assert(s:sub(i, i) == ":", "expected :")
		i = skip(s, i + 1)
		val, i = decodeValue(s, i)
		res[key] = val
		i = skip(s, i)
		if s:sub(i, i) == "," then
			i = skip(s, i + 1)
		end
	end
	return res, i + 1
end
local constants = { ["true"] = true, ["false"] = false }
decodeValue = function(s, i)
	local c = s:sub(i, i)
	if c == "[" then
		return decodeArray(s, i)
	elseif c == "{" then
		return decodeObject(s, i)
	elseif c == '"' then
		local j = s:find('"', i + 1, true)
		return s:sub(i + 1, j - 1), j + 1
	elseif c:find("[%d%-]") then
		local n = s:match("^-?%d+%.?%d*", i)
		return tonumber(n), i + #n
	end
	local word = s:match("^%a+", i)
	if word == "null" then
		return nil, i + 4
	end
	if constants[word] == nil then
		error("bad literal " .. tostring(word))
	end
	return constants[word], i + #word
end
local function decode(s)
	local v, i = decodeValue(s, skip(s, 1))
	return v
end
local doc = decode('{"a": [1, 2, {"b": "c"}], "n": -5, "t": true}')
print(doc.a[3].b, doc.n + 1, doc.t, doc.zzz)
print(#doc.a, doc.a[1] + doc.a[2])
