local Connection = {}
Connection.__index = Connection

function Connection.new(signal, fn)
	return setmetatable({
		connected = true,
		_signal = signal,
		_fn = fn,
		_next = false,
	}, Connection)
end

function Connection:Disconnect()
	self.connected = false
	if self._signal._head == self then
		self._signal._head = self._next
	else
		local prev = self._signal._head
		while prev and prev._next ~= self do
			prev = prev._next
		end
		if prev then
			prev._next = self._next
		end
	end
end

local Signal = {}
Signal.__index = Signal

function Signal.new()
	return setmetatable({ _head = false }, Signal)
end

function Signal:Connect(fn)
	local connection = Connection.new(self, fn)
	if self._head then
		connection._next = self._head
		self._head = connection
	else
		self._head = connection
	end
	return connection
end

function Signal:Fire(...)
	local item = self._head
	while item do
		if item.connected then
			item._fn(...)
		end
		item = item._next
	end
end

function Signal:Once(fn)
	local cn
	cn = self:Connect(function(...)
		if cn.connected then
			cn:Disconnect()
		end
		fn(...)
	end)
	return cn
end

function Signal:DisconnectAll()
	self._head = false
end

local sig = Signal.new()
local c1 = sig:Connect(function(a, b)
	print("one", a, b)
end)
local c2 = sig:Connect(function(...)
	print("two", select("#", ...))
end)
sig:Once(function(v)
	print("once", v)
end)
sig:Fire(1, 2)
sig:Fire(3)
c1:Disconnect()
sig:Fire()
c2:Disconnect()
print(sig._head)
sig:Connect(print)
sig:Fire("x")
print(sig._head.connected) -- false: unknown-property
sig:DisconnectAll()
sig:Fire("y")
