-- Classes made by hand, as most of Roblox has them.
local KEY = newproxy()
local function object(value)
	return setmetatable({ [KEY] = { value = value } }, {
		__index = {
			getValue = function(self)
				return self[KEY].value
			end,
		},
	})
end
print(object(1):getValue()) -- false: cannot-call

local Slider = {}
Slider.__index = Slider
function Slider.new(options)
	return setmetatable({ value = 0, data = options.data or {} }, Slider)
end
function Slider:first(word)
	return word:sub(1, 1)
end
function Slider:find(name)
	return rawget(self, name)
end
function Slider:match(other)
	return other:find("e") ~= nil
end
local slider = Slider.new({ data = { coins = 0 } })
print(slider:first("abc"), slider:match("queue")) -- false: type-mismatch
print(slider.data.coins, slider.data.opened) -- false: unknown-property

local function wait(parent, name)
	while not parent:find(name) do
		parent.added:wait()
	end
	return parent[name]
end
local hand = setmetatable({ sound = 5 }, Slider)
print(wait(wait(setmetatable({ hand = hand }, Slider), "hand"), "sound")) -- false: type-mismatch

local Late = {}
local function show()
	return getmetatable(Late).__tostring(Late) -- false: unknown-property
end
setmetatable(Late, {
	__tostring = function()
		return "late"
	end,
})
print(show())

local List = {}
List.__index = List
function List.__len(self)
	return self.length
end
function List.new()
	return setmetatable({ head = nil, tail = nil, length = 0 }, List)
end
function List:add(value)
	local node = { value = value, next = nil }
	if self.tail then
		self.tail.next = node
	else
		self.head = node
	end
	self.tail = node
	self.length += 1
	return node
end
function List:reverse()
	local previous = nil
	local node = self.head
	self.tail = node
	while node do
		local next = node.next
		node.next = previous
		previous = node
		node = next
	end
	self.head = previous
end
local list = List.new()
local a = list:add(1)
local c = list:add(3)
list:reverse()
print(a.value, c.next.value, #list) -- false: unknown-property

local Heap = {}
Heap.__index = Heap
function Heap.new(less)
	return setmetatable({ data = {}, less = less }, Heap)
end
function Heap:push(value)
	table.insert(self.data, value)
	table.sort(self.data, self.less)
end
function Heap:pop()
	return table.remove(self.data, 1)
end
local graph = { a = { b = 1 }, b = {} }
local heap = Heap.new(function(x, y)
	return x.cost < y.cost
end)
heap:push({ node = "a", cost = 0 })
local current = heap:pop()
for neighbor, weight in graph[current.node] do
	print(neighbor, current.cost + weight)
end

local Trie = {}
Trie.__index = Trie
function Trie.new()
	return setmetatable({ root = { children = {} } }, Trie)
end
function Trie:add(word)
	local node = self.root
	for i = 1, #word do
		local char = word:sub(i, i)
		local next = node.children[char]
		if not next then
			next = { children = {} }
			node.children[char] = next
		end
		node = next
	end
	node.word = true
end
local trie = Trie.new()
trie:add("cat") -- false: type-mismatch
print(trie.root.children.c.children.a.children.t.word) -- false: unknown-property
