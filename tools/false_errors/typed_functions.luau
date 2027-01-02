do
	local function iter(n: number): () -> number?
		return coroutine.wrap(function() -- false: type-mismatch
			for i = 1, n do coroutine.yield(i) end
		end)
	end
	for v in iter(2) do print(v) end
end

do
	local function map<T, U>(list: { T }, f: (T, number) -> U): { U }
		local out: { U } = {}
		for i, v in list do out[i] = f(v, i) end
		return out
	end
	local function filter<T>(list: { T }, f: (T) -> boolean): { T }
		local out = {}
		for _, v in list do if f(v) then table.insert(out, v) end end
		return out
	end
	local function reduce<T, A>(list: { T }, f: (A, T) -> A, init: A): A
		local acc = init
		for _, v in list do acc = f(acc, v) end
		return acc
	end
	local names = map({ 1, 2 }, function(v) return "n" .. v end)
	print(names[1]:upper(), #filter({ 1, 2, 3 }, function(v) return v > 1 end), reduce({ 1, 2 }, function(a, v) return a + v end, 0))
	print(reduce({ "a", "b" }, function(a: { [string]: boolean }, v) a[v] = true return a end, {}).a)
end

do
	export type Queue<T> = { items: { T }, push: (self: Queue<T>, v: T) -> (), pop: (self: Queue<T>) -> T? }
	local function queue<T>(): Queue<T>
		return {
			items = {},
			push = function(self, v) table.insert(self.items, v) end,
			pop = function(self) return table.remove(self.items, 1) end,
		}
	end
	local q: Queue<number> = queue()
	q:push(1)
	print((q:pop() or 0) + 1, q:pop())
end

do
	type Signal<T...> = { connect: (self: Signal<T...>, fn: (T...) -> ()) -> () -> (), fire: (self: Signal<T...>, T...) -> () }
	local function signal<T...>(): Signal<T...>
		local fns: { [(T...) -> ()]: boolean } = {}
		return {
			connect = function(self, fn) fns[fn] = true return function() fns[fn] = nil end end,
			fire = function(self, ...) for fn in fns do fn(...) end end,
		}
	end
	local s: Signal<number, string> = signal()
	local off = s:connect(function(a, b) print(a + 1, b:upper()) end)
	s:fire(1, "x")
	off()
	s:fire(2, "y")
end

do
	local function load(path) return { path = path, items = {} } end
	type Item = { id: number }
	local function add(store: { path: string, items: { Item } }, item: Item) table.insert(store.items, item) end
	local st = load("a")
	add(st, { id = 1 })
	print(#st.items, st.items[1].id)
end

do
	local function first<T>(...: T?): T?
		for i = 1, select("#", ...) do local v = select(i, ...) if v ~= nil then return v end end
		return nil
	end
	print(first(nil, 2, 3))
end

do
	local function on(f: (string, number) -> ...any) f("a", 1) end
	local function run(cb: () -> ()) on(cb) end -- false: type-mismatch
	run(function() print("x") end)
end

do
	local function on(f: (string, number) -> ()) f("a", 1) end
	local g: (string) -> () = function(s) print(s) end
	on(g)
end

do
	local function trim(s: string): string return s:gsub("a", "") end -- false: return-count
	print(trim("abc"))
end

do
	local function trim(s: string): string? return s:match("^%s*(.-)%s*$") end
	print(trim(" b "))
end

do
	local function use<S>(init: S | (() -> S)): S
		if type(init) == "function" then return init() end
		return init
	end
	print(use(1), use(function() return 2 end))
end

do
	local function wrap<A..., R...>(f: (A...) -> R...): (A...) -> R... return function(...) return f(...) end end
	print(wrap(math.max)(1, 2), wrap(function(a: string) return a:upper() end)("x"))
end

do
	local function start(cb: (() -> boolean)?) if cb then return cb() end return false end
	print(start(function() return true end), start())
end

do
	local function sum(...: number): number local t = 0 for _, v in { ... } do t += v end return t end
	print(sum(1, 2), sum(unpack({ 1, 2 })))
end

do
	local function load(s: string): (boolean, number | string) if s == "" then return false, "empty" end return true, #s end
	local ok, v = load("abc")
	if ok then print((v :: number) + 1) end
end

do
	local function it(): () -> number? return coroutine.wrap(function() coroutine.yield(1) end) end -- false: type-mismatch
	print(it()())
end

do
	local nextId: () -> number = coroutine.wrap(function() local i = 0 while true do i += 1 coroutine.yield(i) end end) -- false: type-mismatch
	print(nextId(), nextId())
end

do
	local function run(cb: (any) -> ()) cb(1) end
	run(function(x) if x then return end print(x) end)
	run(function(x) print(x) return end)
end

do
	local function run(cb: (any) -> ()) cb(1) end
	run(function(x) return x end)
	run(tostring) -- false: type-mismatch
end
