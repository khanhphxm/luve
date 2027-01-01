local state = {}
local current
function state.set(v)
	current = v
end
function state.get()
	return current
end
function state.require()
	if not current then
		error("no state")
	end
	return current
end
state.player = nil
state.items = {}
return state
