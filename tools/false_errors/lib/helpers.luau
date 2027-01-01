local M = {}
function M.stored(n)
	return { n = n }
end
function M.default(n)
	return { n = n or 1 }
end
function M.assigned(n)
	if n == nil then
		n = 1
	end
	return { n = n }
end
function M.try(fn)
	local ok, err = pcall(fn)
	if not ok then
		print("failed", type(err))
	end
	return ok
end
M.colors = { red = 1, blue = 2 }
M.list = {}
M.byId = {}
function M.make()
	return {}
end
return M
