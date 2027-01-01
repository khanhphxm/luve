local LRU = {}
LRU.__index = LRU
function LRU.new(max)
	local self = setmetatable({}, LRU)
	self.max = max
	self.count = 0
	self.map = {}
	self.first = { key = false }
	self.last = { key = false }
	self.first.next = self.last
	self.last.prev = self.first
	return self
end
function LRU:_unlink(node)
	node.prev.next = node.next
	node.next.prev = node.prev
end
function LRU:_front(node)
	node.next = self.first.next
	node.prev = self.first
	self.first.next.prev = node
	self.first.next = node
end
function LRU:get(key)
	local node = self.map[key]
	if not node then
		return nil
	end
	self:_unlink(node)
	self:_front(node)
	return node.value
end
function LRU:set(key, value)
	local node = self.map[key]
	if node then
		node.value = value
		self:_unlink(node)
		self:_front(node)
		return
	end
	node = { key = key, value = value }
	self.map[key] = node
	self:_front(node)
	self.count += 1
	if self.count > self.max then
		local old = self.last.prev
		self:_unlink(old)
		self.map[old.key] = nil
		self.count -= 1
	end
end
local c = LRU.new(2)
c:set("a", 1)
c:set("b", 2)
print(c:get("a") + 1)
c:set("c", 3)
print(c:get("b"), c:get("a"), c:get("c"), c.count)
print(c.first.next.key, c.last.prev.key)
