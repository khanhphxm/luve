local M = {}
local base = { x = 1 }
local function read(o)
	return o.x
end
function M.get(o)
	return read(o or base)
end
local function spawn(fn)
	return fn()
end
function M.take(list, limit)
	return spawn(function()
		local out = {}
		for _, v in list do
			table.insert(out, v)
			if limit and #out >= limit then
				return out
			end
		end
		return out
	end)
end
function M.capture(fn)
	local ok, result = pcall(fn)
	if not ok then
		error(result)
	end
	return { ok = ok }
end
function M.sum(v)
	return v.x + v.y + v.z
end
function M.area(shape)
	if shape.kind == "circle" then
		return shape.r * 2
	end
	return shape.size.w
end
function M.code(options)
	local name = options.name
	if name == nil or name == "" then
		name = "none"
	end
	return string.lower(name) .. tostring(options.slot)
end
return M
