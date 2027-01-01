local Animal = {}
Animal.__index = Animal

function Animal.new(name, sound)
	local self = setmetatable({}, Animal)
	self.name = name
	self.sound = sound
	return self
end

function Animal:speak()
	return self.name .. " says " .. self.sound
end

function Animal:describe()
	local text = self:speak()
	if self.legs then
		text = text .. " on " .. self.legs .. " legs"
	end
	return text
end

local Dog = setmetatable({}, { __index = Animal })
Dog.__index = Dog
Dog.super = Animal

function Dog.new(name)
	local self = setmetatable(Animal.new(name, "woof"), Dog)
	self.legs = 4 -- false: unknown-property
	self.tricks = {} -- false: unknown-property
	return self
end

function Dog:learn(trick)
	table.insert(self.tricks, trick)
	return self
end

function Dog:describe()
	local base = Animal.describe(self)
	return base .. " and knows " .. table.concat(self.tricks, ", ")
end

local Puppy = setmetatable({}, Dog)
Puppy.__index = Puppy

function Puppy.new(name)
	local self = Dog.new(name)
	setmetatable(self, Puppy)
	self.age = 1 -- false: unknown-property
	return self
end

function Puppy:grow()
	self.age += 1
	if self.age > 2 then
		setmetatable(self, Dog)
	end
	return self.age
end

local d = Dog.new("Rex"):learn("sit"):learn("roll")
print(d:describe())
print(Dog.super.speak(d))
local p = Puppy.new("Bit")
p:learn("nap")
print(p:describe(), p:grow(), p:grow()) -- false: type-mismatch
print(getmetatable(p) == Dog)
local zoo = { d, p, Animal.new("Cat", "meow") }
for i, animal in zoo do
	print(i, animal:speak(), animal.legs)
end
for i, animal in ipairs(zoo) do
	print(i, animal:describe())
end
