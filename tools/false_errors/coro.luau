local function producer(n)
	return coroutine.create(function()
		for i = 1, n do
			coroutine.yield(i, i * i)
		end
		return "done"
	end)
end
local co = producer(2)
print(coroutine.resume(co))
local ok, a, b = coroutine.resume(co)
print(ok, a + b)
print(coroutine.resume(co))
print(coroutine.status(co), coroutine.resume(co))

local function range(a, b, step)
	step = step or 1
	return coroutine.wrap(function()
		for i = a, b, step do
			coroutine.yield(i)
		end
	end)
end
local sum = 0
for v in range(1, 5) do
	sum += v
end
for v in range(1, 5, 2) do
	sum += v
end
print(sum)
local gen = range(1, 2)
print(gen() + gen()) -- false: invalid-operation

local echo = coroutine.wrap(function(first)
	local v = first
	while v do
		v = coroutine.yield("echo " .. v)
	end
	return nil
end)
print(echo("a"), echo("b"), echo(nil))

local tasks = {}
local now = 0
local function spawn(fn, ...)
	local thread = coroutine.create(fn)
	local ok, delay = coroutine.resume(thread, ...)
	if ok and coroutine.status(thread) ~= "dead" then
		table.insert(tasks, { thread = thread, at = now + (delay or 0) })
	end
	return thread
end
local function wait(n)
	return coroutine.yield(n)
end
local function run()
	while #tasks > 0 do
		table.sort(tasks, function(x, y)
			return x.at < y.at
		end)
		local t = table.remove(tasks, 1)
		now = t.at
		local ok, delay = coroutine.resume(t.thread, now)
		if ok and coroutine.status(t.thread) == "suspended" then
			t.at = now + delay
			table.insert(tasks, t)
		end
	end
end
spawn(function(name)
	for i = 1, 2 do
		local t = wait(2)
		print(name, i, t)
	end
end, "slow")
spawn(function()
	local t = wait(1)
	print("fast", t)
end)
run()
local function permute(arr, n)
	n = n or #arr
	if n <= 1 then
		coroutine.yield(arr)
	else
		for i = 1, n do
			arr[n], arr[i] = arr[i], arr[n]
			permute(arr, n - 1)
			arr[n], arr[i] = arr[i], arr[n]
		end
	end
end
for p in coroutine.wrap(function() permute({ 1, 2, 3 }) end) do
	print(table.concat(p, " "))
end
