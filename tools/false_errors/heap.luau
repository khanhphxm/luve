local Heap = {}
Heap.__index = Heap
function Heap.new(compare)
	return setmetatable({ data = {}, compare = compare or function(a, b) return a < b end }, Heap)
end
function Heap:push(v)
	local data = self.data
	data[#data + 1] = v
	local i = #data
	while i > 1 do
		local parent = i // 2
		if not self.compare(data[i], data[parent]) then
			break
		end
		data[i], data[parent] = data[parent], data[i]
		i = parent
	end
end
function Heap:pop()
	local data = self.data
	local top = data[1]
	if top == nil then
		return nil
	end
	local last = table.remove(data)
	if #data == 0 then
		return top
	end
	data[1] = last
	local i = 1
	while true do
		local l, r, m = i * 2, i * 2 + 1, i
		if data[l] ~= nil and self.compare(data[l], data[m]) then
			m = l
		end
		if data[r] ~= nil and self.compare(data[r], data[m]) then
			m = r
		end
		if m == i then
			break
		end
		data[i], data[m] = data[m], data[i]
		i = m
	end
	return top
end
function Heap:empty()
	return #self.data == 0
end

local graph = {
	a = { b = 1, c = 4 },
	b = { c = 2, d = 6 },
	c = { d = 3 },
	d = {},
}
local function dijkstra(from, to)
	local dist = { [from] = 0 }
	local prev = {}
	local heap = Heap.new(function(x, y)
		return x.cost < y.cost
	end)
	heap:push({ node = from, cost = 0 })
	while not heap:empty() do
		local current = heap:pop()
		if current.node == to then -- false: optional-value, unknown-property
			break
		end
		for nb, w in graph[current.node] do -- false: optional-value, unknown-property
			local cost = current.cost + w -- false: optional-value, unknown-property
			if dist[nb] == nil or cost < dist[nb] then
				dist[nb] = cost
				prev[nb] = current.node -- false: optional-value, unknown-property
				heap:push({ node = nb, cost = cost })
			end
		end
	end
	local path = {}
	local at = to
	while at do
		table.insert(path, 1, at)
		at = prev[at]
	end
	return dist[to], path
end
local cost, path = dijkstra("a", "d")
print(cost, table.concat(path, ">"))
local h = Heap.new()
for _, v in { 5, 3, 8, 1 } do
	h:push(v)
end
print(h:pop(), h:pop(), h:pop() + 1, h:pop(), h:pop())

local function bfs(grid, sx, sy, tx, ty)
	local seen = {}
	local queue = { { x = sx, y = sy, d = 0 } }
	local head = 1
	while queue[head] do
		local cur = queue[head]
		head += 1
		if cur.x == tx and cur.y == ty then
			return cur.d
		end
		local key = cur.x .. "," .. cur.y
		if not seen[key] then
			seen[key] = true
			for _, d in { { 1, 0 }, { -1, 0 }, { 0, 1 }, { 0, -1 } } do
				local nx, ny = cur.x + d[1], cur.y + d[2]
				if grid[ny] and grid[ny][nx] == 0 then
					table.insert(queue, { x = nx, y = ny, d = cur.d + 1 })
				end
			end
		end
	end
	return nil
end
local grid = { { 0, 0, 1 }, { 1, 0, 1 }, { 1, 0, 0 } }
print(bfs(grid, 1, 1, 3, 3) + 0) -- false: optional-value
print(bfs(grid, 1, 1, 3, 1))
