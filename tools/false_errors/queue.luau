local queue = {}
local running = false
local current = nil
local log = {}

local function process()
	running = true
	while #queue > 0 do
		current = table.remove(queue, 1)
		local ok, result = pcall(current.run, current)
		if ok then
			table.insert(log, current.name .. ":" .. tostring(result))
		else
			table.insert(log, current.name .. ":failed")
			if current.retry and current.retry > 0 then
				current.retry -= 1
				table.insert(queue, current)
			end
		end
	end
	current = nil
	running = false
end

local function push(name, run, retry)
	local job = { name = name, run = run, retry = retry }
	queue[#queue + 1] = job
	if not running then
		process()
	end
	return job
end

push("a", function()
	return 1
end)
push("b", function(self)
	if self.retry > 0 then
		error("not yet")
	end
	return "done"
end, 2)
push("c", function()
	push("d", function()
		return current.name
	end)
end)
print(table.concat(log, ","))
print(current, running, #queue)

local buffer = {}
for i = 1, 5 do
	table.insert(buffer, i)
end
while buffer[1] do
	table.remove(buffer)
end
print(#buffer, next(buffer))
buffer[1] = "x"
print(buffer[1]:upper())
table.clear(buffer)
print(buffer[1])

local list = {}
list[#list + 1] = { n = 1 }
list[#list + 1] = { n = 2 }
print(list[1].n + list[#list].n)
local tail = list[#list]
list[#list] = nil
print(tail.n, #list)
