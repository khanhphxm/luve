do
	local Node = {}
	Node.__index = Node
	Node.__lt = function(a, b) return a.v < b.v end
	export type Node<T> = typeof(setmetatable({} :: { v: T }, Node))
	local function new<T>(v: T): Node<T> return setmetatable({ v = v }, Node) end
	print(new(1) < new(2))
end

do
	local Node = {}
	Node.__index = Node
	type Node = typeof(setmetatable({} :: { v: number }, Node))
	function Node.__lt(a: Node, b: Node): boolean return a.v < b.v end
	local function new(v: number): Node return setmetatable({ v = v }, Node) end
	print(new(1) < new(2), new(1) > new(2))
end

do
	local Account = {}
	Account.__index = Account
	type Data = { balance: number, owner: string?, log: { string } }
	export type Account = typeof(setmetatable({} :: Data, Account))
	function Account.new(owner: string?): Account
		local self: Data = { balance = 0, owner = owner, log = {} }
		return setmetatable(self, Account)
	end
	function Account.deposit(self: Account, n: number): Account
		self.balance += n
		table.insert(self.log, "deposit " .. n)
		return self
	end
	function Account:name(): string return self.owner or "nobody" end
	local a = Account.new()
	print(a:deposit(5):deposit(1).balance, a:name(), #a.log) -- false: type-mismatch
end

do
	type Impl = { __index: Impl, new: (name: string) -> Person, hello: (self: Person) -> string }
	type Person = typeof(setmetatable({} :: { name: string }, {} :: Impl))
	local Person: Impl = {} :: Impl
	Person.__index = Person
	function Person.new(name) return setmetatable({ name = name }, Person) end
	function Person:hello() return "hi " .. self.name end
	print(Person.new("a"):hello())
end

do
	local P = {}
	P.__index = P
	export type P = setmetatable<{ x: number, y: number }, typeof(P)>
	function P.new(x: number?, y: number?): P return setmetatable({ x = x or 0, y = y or 0 }, P) end
	function P.__add(a: P, b: P): P return P.new(a.x + b.x, a.y + b.y) end
	function P.len(self: P) return math.sqrt(self.x * self.x + self.y * self.y) end
	print((P.new(3) + P.new(0, 4)):len())
end

do
	local Animal = {}
	Animal.__index = Animal
	export type Animal = typeof(setmetatable({} :: { name: string }, Animal))
	function Animal.new(name: string): Animal return setmetatable({ name = name }, Animal) end
	function Animal.speak(self: Animal) return self.name end
	local Dog = setmetatable({}, { __index = Animal })
	Dog.__index = Dog
	export type Dog = typeof(setmetatable({} :: { name: string, tricks: { string } }, Dog))
	function Dog.new(name: string): Dog
		local self = setmetatable({ name = name, tricks = {} }, Dog)
		return self
	end
	function Dog.learn(self: Dog, t: string) table.insert(self.tricks, t) return self end
	print(Dog.new("a"):learn("sit"):speak(), Dog.new("b").tricks[1]) -- false: type-mismatch
end

do
	local C = {}
	C.__index = C
	type C = typeof(setmetatable({} :: { owner: string? }, C))
	function C.new(): C return setmetatable({ owner = nil :: string? }, C) end
	function C:name(): string return self.owner or "nobody" end
	print(C.new():name()) -- false: type-mismatch
end

do
	local A = {} A.__index = A
	type A = typeof(setmetatable({} :: { name: string }, A))
	function A.speak(self: A) return self.name end
	local D = setmetatable({}, { __index = A }) D.__index = D
	type D = typeof(setmetatable({} :: { name: string, n: number }, D))
	function D.new(): D return setmetatable({ name = "d", n = 1 }, D) end
	print(D.new():speak(), A.speak(D.new())) -- false: type-mismatch
end

do
	local A = {} A.__index = A
	type A = typeof(setmetatable({} :: { name: string }, A))
	function A.speak(self: A) return self.name end
	local D = setmetatable({}, A) D.__index = D
	type D = typeof(setmetatable({} :: { name: string }, D))
	function D.new(): D return setmetatable({ name = "d" }, D) end
	print(D.new():speak()) -- false: type-mismatch
end

do
	local G = {}
	G.__index = G
	type G = typeof(setmetatable({} :: { parent: G?, children: { [G]: true } }, G))
	function G.new(): G return setmetatable({ parent = nil :: G?, children = {} }, G) end
	function G.add(self: G, c: G) c.parent = self self.children[c] = true end
	local a, b = G.new(), G.new()
	a:add(b)
	print(b.parent == a)
end

do
	type EmbedData = { title: string? }
	type Message = string | { content: string?, embeds: { EmbedData }? }
	local Embed = {}
	Embed.__index = Embed
	type Embed = typeof(setmetatable({} :: EmbedData, Embed))
	function Embed.new(): Embed return setmetatable({} :: EmbedData, Embed) end
	function Embed.setTitle(self: Embed, t: string): Embed self.title = t return self end
	local function reply(m: Message) return if type(m) == "string" then m else #(m.embeds or {}) end
	print(reply({ embeds = { Embed.new():setTitle("a") } }))
end

do
	type Data = { title: string? }
	local C = {}
	C.__index = C
	type C = typeof(setmetatable({} :: Data, C))
	function C.new(): C return setmetatable({} :: Data, C) end
	local function show(d: Data) return d.title end
	print(show(C.new()))
end

do
	type Data = { title: string? }
	local C = {}
	C.__index = C
	type C = typeof(setmetatable({} :: Data, C))
	function C.new(): C return setmetatable({} :: Data, C) end
	local function show(d: { Data }) return #d end
	print(show({ C.new() }))
end
