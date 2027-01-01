local config = {
	debug = false,
	name = nil,
	limits = { max = 10 },
	handlers = {},
}
function config.set(key, value)
	config[key] = value
end
function config.get(key, default)
	local v = config[key]
	if v == nil then
		return default
	end
	return v
end
function config.on(name, fn)
	config.handlers[name] = fn
end
function config.emit(name, ...)
	local h = config.handlers[name]
	if h then
		return h(...)
	end
end
return config
