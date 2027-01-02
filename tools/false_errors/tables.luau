-- Fields that are set after the table was made, and lists that the program knows not to be empty.
local best
for _, v in { 1, 2 } do
	if not best or v > best.v then
		best = { v = v }
	end
end
print(best.v) -- false: optional-value

local state = { left = nil, right = nil }
local function start(side)
	state[side] = { att = 5 }
end
start("left")
print(state.left.att)

type Sound = { volume: number, speed: number }
local function set(t: Sound, k: string, v: number)
	t[k] = v -- false: invalid-index
end
local sound = { volume = 1, speed = 1 }
set(sound, "speed", 2)
print(sound.speed)

type Names = { one: string, other: string }
local names: Names = table.freeze({ one = "a", other = "b" })
print(names.one)

local head = nil
for i = 1, 3 do
	head = { value = i, next = head }
end
print(head.value, head.next.value, head.next.next.value) -- false: optional-value, unknown-property

local function insert(node, key, value)
	if node == nil then
		return { key = key, value = value, left = nil, right = nil }
	end
	if key < node.key then
		node.left = insert(node.left, key, value)
	else
		node.right = insert(node.right, key, value)
	end
	return node
end
local root
for i, k in { 5, 2, 8, 1, 9 } do
	root = insert(root, k, "v" .. i)
end
print(root.key, root.left.key, root.right.right.key) -- false: optional-value

local function steps(from, to)
	local queue = { { at = from, count = 0 } }
	local first = 1
	while queue[first] do
		local current = queue[first]
		first += 1
		if current.at == to then
			return current.count
		end
		table.insert(queue, { at = current.at + 1, count = current.count + 1 })
	end
end
print(steps(1, 3) + 0) -- false: optional-value
