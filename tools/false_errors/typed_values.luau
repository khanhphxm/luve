do
	type Names = { one: string, other: string }
	local A: Names = table.freeze({ one = "a", other = "b" }) -- false: type-mismatch
	print(A.one)
end

do
	type Config = { url: string, org: string? }
	local function new(c: Config) return c.url end
	local CONFIG = { url = "a" }
	print(new(CONFIG)) -- false: type-mismatch
end

do
	local function check(x: any): (boolean, string?)
		if x then return true end -- false: return-count
		return false, "missing"
	end
	print(check(1))
end

do
	type Circle = { kind: "circle", r: number }
	type Rect = { kind: "rect", w: number, h: number }
	type Shape = Circle | Rect
	local function area(s: Shape): number
		if s.kind == "circle" then return s.r * s.r end
		return s.w * s.h
	end
	print(area({ kind = "circle", r = 2 }), area({ kind = "rect", w = 2, h = 3 }))
	local shapes: { Shape } = { { kind = "circle", r = 1 }, { kind = "rect", w = 1, h = 1 } }
	for _, s in shapes do print(area(s)) end
	local one = { kind = "circle", r = 3 }
	print(area(one :: Circle))
end

do
	type Shape = { kind: "circle", r: number } | { kind: "rect", w: number }
	local function r(s: Shape) return if s.kind == "circle" then s.r else s.w end
	local function make(k: number): Shape
		if k == 1 then return { kind = "circle", r = 1 } end
		return { kind = "rect", w = 2 }
	end
	local s = make(1)
	if s.kind ~= "circle" then print(s.w) return end
	print(s.r, r(s))
end

do
	type Op = "add" | "sub"
	local function run(op: Op, a: number, b: number): number
		if op == "add" then return a + b elseif op == "sub" then return a - b end
		error("bad op " .. op)
	end
	print(run("add", 1, 2))
end

do
	type Op = "add" | "sub"
	local ops: { Op } = { "add", "sub" }
	local fns: { [Op]: (number, number) -> number } = {
		add = function(a, b) return a + b end,
		sub = function(a, b) return a - b end,
	}
	for _, op in ops do print(fns[op](3, 1)) end
end

do
	type Opts = { title: string?, size: { w: number, h: number }?, onClose: (() -> ())? }
	local function open(opts: Opts?)
		local o = opts or {} :: Opts
		local title = o.title or "untitled"
		local w = if o.size then o.size.w else 10
		if o.onClose then o.onClose() end
		return title:upper() .. w
	end
	print(open(), open({ title = "a" }), open({ size = { w = 1, h = 2 }, onClose = function() end }))
end

do
	type Opts = { title: string?, n: number? }
	local function open(opts: Opts?)
		local o = opts or {}
		return (o.title or "none") .. (o.n or 0)
	end
	print(open(), open({ n = 1 }))
end

do
	local raw: any = { a = { b = 1 } }
	local t = raw :: { a: { b: number } }
	print(t.a.b + 1)
	local u = ({} :: any) :: { [string]: number }
	u.x = 1
	print(u.x)
end

do
	local counts: { [string]: number } = {}
	for w in ("a b a"):gmatch("%a") do counts[w] = (counts[w] or 0) + 1 end
	print(counts.a + counts.b)
	local nested: { [string]: { [number]: string } } = {}
	nested.x = nested.x or {}
	nested.x[1] = "a"
	print(nested.x[1]:upper())
end

do
	type Result<T> = { ok: true, value: T } | { ok: false, err: string }
	local function parse(s: string): Result<number>
		local n = tonumber(s)
		if n then return { ok = true, value = n } end
		return { ok = false, err = "bad " .. s }
	end
	local r = parse("5")
	if r.ok then print(r.value + 1) else print(r.err) end
	local r2 = parse("x")
	if not r2.ok then print(r2.err:upper()) end
end

do
	type T = { read id: number, name: string }
	local function make(): T return { id = 1, name = "a" } end
	local t = make()
	t.name = "b"
	print(t.id, t.name)
end

do
	type Named = { name: string }
	type Aged = { age: number }
	local function show(x: Named & Aged) return x.name .. x.age end
	print(show({ name = "a", age = 1 }))
end

do
	type Keys = keyof<{ a: number, b: string }>
	local function pick(k: Keys) return k end
	print(pick("a"), pick("b"))
end

do
	local DEFAULT = { speed = 1, name = "x" }
	type Settings = typeof(DEFAULT)
	local function with(s: Settings): Settings local c = table.clone(s) c.speed = 5 return c end
	print(with(DEFAULT).speed)
end

do
	local current: { name: string }? = nil
	local function set(n: string?) current = if n then { name = n } else nil end
	set("a")
	if current then print(current.name) end
	set(nil)
	print(current)
end

do
	local function find(list: { { id: number, v: string } }, id: number): string?
		for _, x in list do if x.id == id then return x.v end end
		return nil
	end
	local v = assert(find({ { id = 1, v = "a" } }, 1), "missing")
	print(v:upper())
end

do
	local function fmt(v: number | string | boolean): string
		if type(v) == "number" then return string.format("%d", v) elseif type(v) == "boolean" then return if v then "y" else "n" end
		return v:upper()
	end
	print(fmt(1), fmt("a"), fmt(true))
end

do
	type Handlers = { [string]: (player: string, ...any) -> () }
	local h: Handlers = {
		join = function(p) print("join", p) end,
		chat = function(p, text: string) print(p, text) end,
	}
	h.join("a")
	h.chat("a", "hi")
end

do
	type Msg = { type: "info" | "warn", text: string }
	local function log(m: Msg) print(m.type, m.text) end
	local level = "info"
	log({ type = level, text = "a" })
	local m = { type = "warn" :: "warn", text = "b" }
	log(m) -- false: type-mismatch
end

do
	local function num(v: string | number): number
		if type(v) == "number" then return v end
		local n = tonumber(v)
		if not n then error("no number") end
		return n
	end
	print(num("3") + num(1))
end

do
	type Tree = { value: number, kids: { Tree }? }
	local function sum(t: Tree): number
		local n = t.value
		for _, k in t.kids or {} do n += sum(k) end
		return n
	end
	print(sum({ value = 1, kids = { { value = 2 }, { value = 3, kids = {} } } }))
end

do
	local Base = {}
	Base.__index = Base
	type Base = { id: number }
	local function show(b: Base) return b.id end
	type Derived = Base & { extra: string }
	local d: Derived = { id = 1, extra = "x" }
	print(show(d))
	local wide = { id = 2, extra = "y", more = true }
	print(show(wide))
end

do
	type Config = { url: string, org: string? }
	local function new(c: Config) return c.url end
	local function make() return { url = "a" } end
	print(new(make())) -- false: type-mismatch
end

do
	type Config = { url: string, org: string? }
	local base = { url = "a" }
	local c: Config = base -- false: type-mismatch
	print(c.url, c.org)
end

do
	type Item = { id: number, note: string? }
	local items: { Item } = {}
	local a = { id = 1 }
	table.insert(items, a) -- false: type-mismatch
	items[2] = { id = 2 }
	print(#items)
end

do
	type N = { n: number? }
	local function f(x: N) return x.n end
	local x = { n = 1 }
	print(f(x)) -- false: type-mismatch
end

do
	local function f(x: { number? }) return #x end
	local x = { 1, 2 }
	print(f(x)) -- false: type-mismatch
end

do
	local function f(x: { string | number }) return #x end
	local x = { "a", "b" }
	print(f(x)) -- false: type-mismatch
end

do
	local function a(x: number): (string?, number?) if x > 0 then return end return "a", 1 end -- false: return-count
	print(a(1))
end

do
	local function a(x: number): string? if x > 0 then return end return "a" end -- false: return-count
	print(a(1))
end

do
	type Check = (v: any) -> (boolean, string?)
	local isNum: Check = function(v) if type(v) == "number" then return true end return false, "no" end -- false: return-count
	print(isNum(1), isNum("a"))
end

do
	local function a(x: number): string? if x > 0 then return "a" end end -- false: missing-return
	print(a(0))
end

do
	type Conf = { a: { b: number } }
	local C: Conf = table.freeze({ a = table.freeze({ b = 1 }) }) -- false: type-mismatch
	print(C.a.b)
end

do
	type Opt = { digits: number? }
	local function f(o: Opt?) return o and o.digits end
	print(f(table.freeze({ digits = 4 }))) -- false: type-mismatch
end

do
	type Opt = { read digits: number }
	local O: Opt = table.freeze({ digits = 4 })
	print(O.digits)
end

do
	type Embed = { title: string?, setTitle: (self: Embed, t: string) -> Embed }
	type Message = string | { content: string?, embeds: { Embed }?, files: { { name: string, data: string } }? }
	local function embed(): Embed return { setTitle = function(self, t) self.title = t return self end } end
	local function reply(m: Message) return if type(m) == "string" then m else #(m.embeds or {}) end
	print(reply("a"), reply({ content = "x" }), reply({ embeds = { embed():setTitle("a") } }))
end

do
	type Player = { name: string }
	local function has(list: { unknown }, v: unknown): boolean return table.find(list, v) ~= nil end
	local ps: { Player } = { { name = "a" } }
	print(has(ps, ps[1])) -- false: type-mismatch
end

do
	type Info = { n: number }
	local function make(): { [string]: { Info }? }
		local out: { [string]: { Info } } = {}
		out.a = { { n = 1 } }
		return out -- false: type-mismatch
	end
	print(#(make().a or {}))
end

do
	type Point = { kind: "point", x: number }
	type Dir = { kind: "dir", d: number }
	type Light = Point | Dir
	local function point(x: number): Point return { kind = "point", x = x } end
	local lights: { Light } = { point(1), { kind = "dir", d = 2 } }
	local list: { Light } = {}
	table.insert(list, point(2))
	print(#lights, #list)
end

do
	type S = { volume: number, speed: number }
	local s: S = { volume = 1, speed = 2 }
	for _, k in { "volume", "speed" } do print(s[k]) end -- false: invalid-index
	local function set(t: S, k: string, v: number) t[k] = v end -- false: invalid-index
	set(s, "speed", 5)
	print(s.speed)
end

do
	type O = { a: number, b: number? }
	local d: O = { a = 1 }
	local c = table.clone(d)
	c.b = 2
	print(c.b, d.b)
end

do
	local function f(x: number?, y: number?): number
		local a = if x then x else 1
		local b = y or a
		return a + b
	end
	print(f(), f(1), f(1, 2))
end

do
	type T = { a: { b: { c: number }? }? }
	local t: T = {}
	local c = t.a and t.a.b and t.a.b.c or 0
	print(c)
end

do
	type N = { v: number, next: N? }
	local n: N? = { v = 1, next = { v = 2 } }
	local s = 0
	while n do s += n.v n = n.next end
	print(s)
end
