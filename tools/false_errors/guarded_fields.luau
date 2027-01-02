do
	local function name(o): string return o.owner or "nobody" end
	local o: { owner: string? } = {}
	print(name(o), name({ owner = "x" })) -- false: type-mismatch
end

do
	local function name(o) return string.upper(o.owner or "nobody") end
	local o: { owner: string? } = {}
	print(name(o)) -- false: type-mismatch
end

do
	local function name(o) local n: string = o.owner or "nobody" return n end
	local o: { owner: string? } = {}
	print(name(o)) -- false: type-mismatch
end

do
	local function w(o): number return o.size and o.size.w or 0 end
	local o: { size: { w: number }? } = {}
	print(w(o))
end

do
	local function w(o): number return if o.n then o.n else 0 end
	local o: { n: number? } = {}
	print(w(o)) -- false: type-mismatch
end

do
	local function w(o) return math.max(o.n or 0, 1) end
	local o: { n: number? } = {}
	print(w(o)) -- false: type-mismatch
end

do
	local function area(s) if s.kind == "circle" then return s.r * s.r end return s.w * s.h end
	print(area({ kind = "circle", r = 2 }), area({ kind = "rect", w = 1, h = 2 }))
end

do
	local function area(s)
		local round = s.kind == "circle"
		if round then return s.r end
		return s.size.w
	end
	print(area({ kind = "circle", r = 2 }), area({ kind = "rect", size = { w = 1 } })) -- false: missing-field
end

do
	local function area(s) if not s.size then return 0 end return s.size.w end
	print(area({ kind = "none" }), area({ size = { w = 1 } })) -- false: missing-field
end

do
	local function area(s) local has = s.size ~= nil if not has then return 0 end return s.size.w end
	print(area({ kind = "none" }), area({ size = { w = 1 } })) -- false: missing-field
end

do
	local function part(x)
		if x:is("model") then return x.primary elseif x:is("human") then return x.root end
		return x
	end
	local M = {} M.__index = M
	function M:is(k) return self.kind == k end
	print(part(setmetatable({ kind = "part" }, M)) ~= nil, part(setmetatable({ kind = "model", primary = 5 }, M)))
end

do
	local M = {}
	function M.get(x) if x then return { find = function(self, n) return n end } end return false end
	local r = M.get(true)
	print(r and r:find("a")) -- false: missing-union-property
end

do
	local function get(x) if x == 1 then return true end return { find = function() return 5 end } end
	local r = get(2)
	print(r and r.find()) -- false: missing-union-property
end

do
	local function isAbs(p) return p:sub(1, 1) == "/" end
	local function swap(s, c) return (s:gsub("\\", c)) end
	local function safe(path) -- false: type-mismatch
		if string.find(path, "\0") or isAbs(path) then return false end
		return #string.split(swap(path, "/"), "/")
	end
	print(safe("a/b"))
end

do
	local function f(s)
		if string.find(s, "x") then return 0 end
		return s:upper()
	end
	print(f("ab"))
end

do
	local function ok(a)
		assert(type(a) == "function", "must be")
		local ok, err = pcall(a)
		return ok, err
	end
	print(ok(function() error("x", 0) end))
end

do
	local function expect(a)
		local t = {}
		function t.eq(b) return a == b end
		function t.has(k) return a[k] ~= nil end
		function t.fails() assert(typeof(a) == "function", "x") return not pcall(a) end
		return t
	end
	print(expect(1).eq(1), expect({ x = 1 }).has("x"), expect(function() error("x") end).fails())
end

do
	local m = { Panic = nil, level = 1 }
	m.Panic = function(why) print(why) end
	m.Panic("x")
end

do
	local S = { mode = false }
	function S.stop() S.mode = true end
	local function clean() S.stop = nil end
	S.stop()
	clean()
	print(S.mode, S.stop)
end
