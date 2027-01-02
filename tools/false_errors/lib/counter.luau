local Counter = {}
local registry = {}
function Counter.new(start)
	local self = setmetatable({ n = start or 0, history = {} }, Counter)
	registry[#registry + 1] = self
	return self
end
function Counter.all()
	return registry
end
return Counter
