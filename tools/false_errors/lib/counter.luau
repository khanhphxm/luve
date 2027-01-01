local Counter = {}
Counter.__index = Counter
Counter.instances = 0
local registry = {}
function Counter.new(start)
	local self = setmetatable({ n = start or 0, history = {} }, Counter)
	Counter.instances += 1
	registry[#registry + 1] = self
	return self
end
function Counter:inc(by)
	self.n += by or 1
	table.insert(self.history, self.n)
	return self.n
end
function Counter:last()
	return self.history[#self.history]
end
function Counter.all()
	return registry
end
return Counter
