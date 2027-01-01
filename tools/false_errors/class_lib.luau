local function class(name, parent)
	local cls = { className = name }
	cls.__index = cls
	cls.__tostring = function(self)
		return name .. "<" .. tostring(self.id) .. ">"
	end
	if parent then
		cls.parent = parent
		setmetatable(cls, {
			__index = parent,
			__call = function(c, ...)
				return c.new(...)
			end,
		})
	else
		setmetatable(cls, {
			__call = function(c, ...)
				return c.new(...)
			end,
		})
	end
	function cls.new(...)
		local obj = setmetatable({}, cls)
		if obj.init then -- false: unknown-property
			obj:init(...) -- false: unknown-property
		end
		return obj
	end
	function cls:is(other)
		local mt = getmetatable(self)
		while mt do
			if mt == other then
				return true
			end
			mt = mt.parent
		end
		return false
	end
	return cls
end

local Shape = class("Shape")
local nextId = 0
function Shape:init() -- false: unknown-property
	nextId += 1
	self.id = nextId
end
function Shape:area() -- false: unknown-property
	return 0
end

local Square = class("Square", Shape)
function Square:init(size) -- false: unknown-property
	Square.parent.init(self)
	self.size = size
end
function Square:area() -- false: unknown-property
	return self.size * self.size
end

local Circle = class("Circle", Shape)
function Circle:init(r) -- false: unknown-property
	self.parent.init(self)
	self.r = r
end
function Circle:area() -- false: unknown-property
	return math.floor(math.pi * self.r ^ 2)
end

local s = Square(3)
local c = Circle.new(2)
print(tostring(s), s:area(), s.size, s:is(Shape), s:is(Circle)) -- false: unknown-property
print(tostring(c), c:area(), c.r) -- false: unknown-property
for _, shape in { s, c, Shape() } do
	print(shape.className, shape:area(), shape.id) -- false: unknown-property
end
