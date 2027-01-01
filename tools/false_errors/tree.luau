local function insert(node, key, value)
	if node == nil then
		return { key = key, value = value, left = nil, right = nil }
	end
	if key < node.key then
		node.left = insert(node.left, key, value)
	elseif key > node.key then
		node.right = insert(node.right, key, value)
	else
		node.value = value
	end
	return node
end
local function find(node, key)
	while node do
		if key == node.key then
			return node.value
		elseif key < node.key then
			node = node.left
		else
			node = node.right
		end
	end
	return nil
end
local function depth(node)
	if not node then
		return 0
	end
	return 1 + math.max(depth(node.left), depth(node.right))
end
local function walk(node, visit)
	if node then
		walk(node.left, visit)
		visit(node.key, node.value)
		walk(node.right, visit)
	end
end
local root
for i, k in { 5, 2, 8, 1, 9 } do
	root = insert(root, k, "v" .. i)
end
print(root.key, root.left.key, root.right.right.key) -- false: optional-value, unknown-property
print(find(root, 8), find(root, 7), depth(root))
local out = {}
walk(root, function(k, v)
	out[#out + 1] = k .. v
end)
print(table.concat(out, " "))

local BST = {}
BST.__index = BST
function BST.new()
	return setmetatable({ root = nil, count = 0 }, BST)
end
function BST:insert(key)
	self.count += 1
	if not self.root then
		self.root = { key = key }
		return
	end
	local node = self.root
	while true do
		if key < node.key then
			if not node.left then
				node.left = { key = key, parent = node }
				return
			end
			node = node.left
		else
			if not node.right then
				node.right = { key = key, parent = node }
				return
			end
			node = node.right
		end
	end
end
function BST:min()
	local node = self.root
	while node and node.left do
		node = node.left
	end
	return node and node.key
end
function BST:inorder()
	local res = {}
	local function go(n)
		if n.left then
			go(n.left)
		end
		res[#res + 1] = n.key
		if n.right then
			go(n.right)
		end
	end
	if self.root then
		go(self.root)
	end
	return res
end
local t = BST.new()
print(t:min())
for _, k in { 4, 2, 6, 1 } do
	t:insert(k)
end
print(t:min(), t.count, table.concat(t:inorder(), ","))
print(t.root.key, t.root.left.parent == t.root, t.root.left.left.key) -- false: unknown-property

local Trie = {}
Trie.__index = Trie
function Trie.new()
	return setmetatable({ root = { children = {} } }, Trie)
end
function Trie:add(word)
	local node = self.root
	for i = 1, #word do -- false: table-operations*
		local c = word:sub(i, i)
		local next = node.children[c]
		if not next then
			next = { children = {} }
			node.children[c] = next
		end
		node = next
	end
	node.isWord = true
	node.word = word
end
function Trie:has(word)
	local node = self.root
	for c in word:gmatch(".") do
		node = node.children[c]
		if not node then
			return false
		end
	end
	return node.isWord == true
end
local trie = Trie.new()
trie:add("cat") -- false: type-mismatch
trie:add("car") -- false: type-mismatch
print(trie:has("cat"), trie:has("ca"), trie:has("dog")) -- false: type-mismatch
print(trie.root.children.c.children.a.children.t.word) -- false: unknown-property
