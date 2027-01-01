local Stack = {}
Stack.__index = Stack

function Stack.new()
	local self = setmetatable({}, Stack)
	self.items = {}
	self.size = 0
	self.top = nil
	return self
end

function Stack:push(value)
	self.size += 1
	self.items[self.size] = value
	self.top = value
	if self.onPush then
		self.onPush(value)
	end
	return self
end

function Stack:pop()
	if self.size == 0 then
		return nil
	end
	local value = self.items[self.size]
	self.items[self.size] = nil
	self.size -= 1
	self.top = self.items[self.size]
	return value
end

function Stack:peek()
	return self.top
end

local s = Stack.new()
s:push({ name = "a" }):push({ name = "b" })
print(s:peek().name) -- false: unknown-property
print(s.top.name) -- false: unknown-property
local last = s:pop()
print(last.name) -- false: unknown-property
s.onPush = function(v) -- false: unknown-property
	print("pushed", v.name)
end
s:push({ name = "c" })
print(s.size, #s.items)
while s.size > 0 do
	local item = s:pop()
	print(item.name) -- false: unknown-property
end
print(s:pop())
