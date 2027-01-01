local Promise = {}
Promise.__index = Promise
Promise.Status = { Started = "Started", Resolved = "Resolved", Rejected = "Rejected" }

local function isPromise(v)
	return type(v) == "table" and getmetatable(v) == Promise
end

function Promise.new(executor)
	local self = setmetatable({
		_status = Promise.Status.Started,
		_values = nil,
		_length = 0,
		_queue = {},
		_parent = nil,
	}, Promise)
	local function resolve(...)
		self:_resolve(...)
	end
	local function reject(...)
		self:_settle(Promise.Status.Rejected, ...)
	end
	local ok, err = pcall(executor, resolve, reject)
	if not ok then
		reject(err)
	end
	return self
end
function Promise.resolve(...)
	local values = table.pack(...)
	return Promise.new(function(resolve) -- false: type-mismatch
		resolve(table.unpack(values, 1, values.n))
	end)
end
function Promise.reject(...)
	local values = table.pack(...)
	return Promise.new(function(_, reject) -- false: type-mismatch
		reject(table.unpack(values, 1, values.n))
	end)
end
function Promise:_resolve(...)
	if self._status ~= Promise.Status.Started then
		return
	end
	local first = ...
	if isPromise(first) then
		first:andThen(function(...)
			self:_resolve(...)
		end, function(...)
			self:_settle(Promise.Status.Rejected, ...)
		end)
		return
	end
	self:_settle(Promise.Status.Resolved, ...)
end
function Promise:_settle(status, ...)
	if self._status ~= Promise.Status.Started then
		return
	end
	self._status = status
	self._length = select("#", ...)
	self._values = { ... }
	for _, callback in ipairs(self._queue) do
		callback()
	end
	self._queue = nil
end
function Promise:andThen(onOk, onErr)
	return Promise.new(function(resolve, reject) -- false: type-mismatch
		local function run()
			local handler = if self._status == Promise.Status.Resolved then onOk else onErr
			if not handler then
				if self._status == Promise.Status.Resolved then
					resolve(unpack(self._values, 1, self._length))
				else
					reject(unpack(self._values, 1, self._length))
				end
				return
			end
			local result = table.pack(pcall(handler, unpack(self._values, 1, self._length)))
			if result[1] then
				resolve(unpack(result, 2, result.n))
			else
				reject(result[2])
			end
		end
		if self._status == Promise.Status.Started then
			table.insert(self._queue, run)
		else
			run()
		end
	end)
end
function Promise:catch(fn)
	return self:andThen(nil, fn)
end
function Promise:finally(fn)
	return self:andThen(function(...)
		fn()
		return ...
	end, function(...)
		fn()
		error(..., 0)
	end)
end
function Promise:getStatus()
	return self._status
end
function Promise.all(list)
	return Promise.new(function(resolve, reject) -- false: type-mismatch
		local results = {}
		local left = #list
		if left == 0 then
			resolve(results)
			return
		end
		for i, p in ipairs(list) do
			p:andThen(function(v)
				results[i] = v
				left -= 1
				if left == 0 then
					resolve(results)
				end
			end, reject)
		end
	end)
end

local later
local p = Promise.new(function(resolve) -- false: type-mismatch
	later = resolve
end)
p:andThen(function(v)
	print("got", v)
	return v * 2
end):andThen(function(v)
	print("then", v)
	error("oops", 0)
end):catch(function(e)
	print("caught", e)
	return Promise.resolve("nested")
end):andThen(print)
later(21)
print(p:getStatus())
Promise.reject("bad"):finally(function()
	print("fin")
end):catch(function(e)
	print(e)
end)
Promise.all({ Promise.resolve(1), Promise.resolve(2) }):andThen(function(r)
	print(r[1] + r[2])
end)
Promise.all({}):andThen(function(r)
	print(#r)
end)
