local Base = require("./base")
local Derived = setmetatable({}, Base)
Derived.__index = Derived
function Derived.new(name)
	local self = setmetatable(Base.new(), Derived) -- false: argument-count
	self.name = name -- false: unknown-property
	return self
end
function Derived:hello()
	return "hello " .. self.name
end
return Derived
