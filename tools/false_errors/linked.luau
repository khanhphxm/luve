local List = {}
List.__index = List

function List.new()
	return setmetatable({ head = nil, tail = nil, length = 0 }, List)
end

function List:add(value)
	local node = { value = value, next = nil, prev = nil }
	if self.tail then
		self.tail.next = node
		node.prev = self.tail
	else
		self.head = node
	end
	self.tail = node
	self.length += 1
	return node
end

function List:remove(node)
	if node.prev then
		node.prev.next = node.next
	else
		self.head = node.next
	end
	if node.next then
		node.next.prev = node.prev
	else
		self.tail = node.prev
	end
	self.length -= 1
end

function List:each()
	local node = self.head
	return function()
		if not node then
			return nil
		end
		local current = node
		node = node.next
		return current.value
	end
end

function List:reverse()
	local prev = nil
	local node = self.head
	self.tail = node
	while node do
		local next = node.next
		node.next = prev
		node.prev = next
		prev = node
		node = next
	end
	self.head = prev
end

local l = List.new()
local a = l:add(1)
local b = l:add(2)
local c = l:add(3)
l:remove(b)
for v in l:each() do
	print(v)
end
l:reverse()
for v in l:each() do
	print(v)
end
print(l.head.value, l.tail.value, l.head.next.value) -- false: unknown-property
print(a.value, c.next.value) -- false: unknown-property

local head = nil
for i = 1, 3 do
	head = { value = i, next = head }
end
print(head.value, head.next.value, head.next.next.value) -- false: optional-value, unknown-property
local count = 0
local cur = head
while cur do
	count += cur.value
	cur = cur.next
end
print(count)
