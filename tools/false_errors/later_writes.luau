do
	local function with(opts)
		local copy = table.clone(opts)
		copy.strict = false
		return copy
	end
	print(with({ strict = true }).strict)
end

do
	local function with(opts)
		if opts == nil then return { strict = false } end
		if opts.strict == nil then
			local copy = table.clone(opts)
			if copy.strict == nil then copy.strict = false end -- false: property-access
			return copy
		end
		return opts
	end
	print(with({ a = 1 }).strict, with().strict)
end

do
	local function with(opts)
		local copy = table.clone(opts)
		copy.extra = opts.n
		return copy
	end
	print(with({ n = 1 }).extra)
end

do
	local O = table.freeze({ digits = 4 })
	local c = table.clone(O)
	c.digits = 5
	print(c.digits)
end

do
	local C = {}
	C.__index = C
	function C.new() return setmetatable({ n = 1 }, C) end
	function C:render() print(self.n) end
	function C:destroy() self.render = nil self.n = nil end
	function C:update() self:render() end
	C.new():update() -- false: type-mismatch
end

do
	local best
	for _, v in { 1, 2 } do if not best or v > best.v then best = { v = v } end end
	print(best.v) -- false: optional-value
end

do
	local metas = {}
	local function get(o) local m = metas[o] if not m then m = { parents = {} } metas[o] = m end return m end
	local function drop(o) local m = metas[o] if m then m.parents = nil metas[o] = nil end end
	local k = {}
	get(k).parents[1] = 1
	drop(k)
	print(metas[k])
end

do
	local state = { left = nil, right = nil }
	local function start(side) state[side] = { att = 5 } end
	start("left")
	print(state.left.att) -- false: unknown-property
end

do
	local function fire() local args = { pcall(function() return 1, 2 end) } if args[1] then return unpack(args, 2) end end
	print(fire())
end

do
	local function low(id) return id.x end
	local cache = {}
	local function get(k) return cache[k] end
	cache.a = { x = 1 }
	print(low(get("a")))
end

do
	local function wait(p, c) while not p:find(c) do p.added:wait() end return p[c] end
	local Box = {}
	Box.__index = Box
	function Box:find(n) return rawget(self, n) end
	local b = setmetatable({ hand = setmetatable({ sound = 5 }, Box) }, Box)
	print(wait(wait(b, "hand"), "sound")) -- false: type-mismatch
end

do
	local span_expr
	local function merge(a, b) return { x = a.x, y = b.y } end
	local function span_last(list) local l = list[#list] return span_expr(l.node) end
	function span_expr(n)
		if n.kind == "group" then return merge(n.open, span_last(n.list)) end
		return n.span
	end
	print(span_expr({ kind = "group", open = { x = 1 }, list = { { node = { span = { x = 2, y = 3 } } } } }).y)
end

do
	local function child(name, v) if v ~= nil then return string.upper(name) .. string.lower(v) end return name end
	print(child("a", "B"), child("a"))
end

do
	local function spring(initial)
		local p, t = initial, initial
		return function(x) p = p + (t - p) * x return p end
	end
	print(spring(1)(0.5), spring(vector.create(1, 1, 1))(0.5))
end

do
	local function spring(initial)
		local p = initial or 0
		return { add = function(v) p = p + v return p end }
	end
	print(spring(1).add(1), spring(vector.create(1, 1, 1)).add(vector.create(1, 0, 0)))
end

do
	local visit
	local function first(a, b) return { x = a.x, y = b.y } end
	local function leaf(n) return n.span end
	visit = function(n)
		if n.kind == "pair" then return first(visit(n.left), visit(n.right)) end
		return leaf(n)
	end
	print(visit({ kind = "pair", left = { span = { x = 1, y = 2 } }, right = { span = { x = 3, y = 4 } } }).y)
end

do
	local function resolve(config)
		local out = { sep = ",", n = 1 }
		for k, v in config or {} do out[k] = v end
		return out
	end
	local function go(config)
		local r = resolve(config)
		return table.concat({ "a", "b" }, r.sep)
	end
	print(go(), go({ sep = "-" }))
end

do
	local function fmt(p)
		if type(p) == "string" then return p end
		return table.concat(p.parts, "/")
	end
	local function join(a, b)
		if type(b) ~= "string" then return fmt(a) .. fmt(b) end
		return fmt(a) .. b
	end
	print(join("a", { parts = { "b", "c" } }), join("a", "b"))
end

do
	local function fire(list, v)
		for _, cb in list do if cb ~= nil then coroutine.wrap(cb)(v) end end
	end
	fire({ print }, 1)
end

do
	local function md(message)
		local function partial(chunk) if chunk then return partial end return { done = true } end
		if message then return partial(message)() end -- false: cannot-call
		return partial
	end
	print(md("x").done, md()("y")().done)
end

do
	local function signal(v) return function(n) if n ~= nil then v = n return end return v end end
	local s = signal(1)
	s(5)
	print(s() + 1)
end

do
	local function keys(v)
		if v == nil then error("no") end
		local t = type(v)
		local out
		if t == "table" then
			out = {}
			for k in v do table.insert(out, k) end
		elseif t == "string" then
			out = {}
		else
			out = {}
		end
		return out
	end
	print(#keys({ a = 1 }))
end

do
	local function keys(v)
		local out
		if type(v) == "table" then out = { 1 } elseif type(v) == "string" then out = { 2 } end
		return out
	end
	print(#keys({})) -- false: optional-value
end

do
	local pos = 1
	local toks = { "-", 2, "^", 3 }
	local expr
	local function primary()
		local t = toks[pos]
		pos += 1
		if t == "-" then return -primary() end
		if type(t) == "number" then return t end
		error("bad token")
	end
	local function power()
		local base = primary()
		if toks[pos] == "^" then pos += 1 return base ^ power() end
		return base
	end
	print(power())
end

do
	local ESC = { ["<"] = "&lt;", [">"] = "&gt;" }
	print((string.gsub("<a>", "[<>]", ESC))) -- false: type-mismatch
	print((("<a>"):gsub("[<>]", ESC))) -- false: type-mismatch
end

do
	local ESC = { ["<"] = "&lt;", [">"] = "&gt;" }
	local function esc(text: string): string
		return (string.gsub(text, "[<>]", ESC)) -- false: type-mismatch
	end
	print(esc("<"))
end

do
	local ESC = table.freeze({ ["<"] = "&lt;" })
	print((string.gsub("<a>", "<", ESC))) -- false: type-mismatch
end

do
	local function matching(p)
		return { match = function(self, other) return other:find(p) ~= nil end }
	end
	print(matching("e"):match("queue"))
end

do
	local M = {}
	M.__index = M
	function M.new(p) return setmetatable({ p = p }, M) end
	function M:match(other) return other:find(self.p) ~= nil end
	print(M.new("e"):match("queue")) -- false: type-mismatch
end
