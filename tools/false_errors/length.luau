local function each(word)
	for i = 1, #word do
		print(word:sub(i, i))
	end
end
each("ab")
local function last(o)
	return o.text:sub(#o.text)
end
print(last({ text = "abc" }))
local function dots(str)
	return #str - #str:gsub("%.", "")
end
print(dots("1.2.3"))
local List = {}
List.__index = List
function List.__len(self)
	return self.n
end
local function size(o)
	return #o + o.n
end
print(size(setmetatable({ n = 2 }, List)))
