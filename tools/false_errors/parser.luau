local Parser = {}
Parser.__index = Parser

function Parser.new(text)
	local self = setmetatable({}, Parser)
	self.text = text
	self.pos = 1
	self.token = nil
	self.value = nil
	self:advance()
	return self
end

function Parser:advance()
	self.pos = self.text:find("%S", self.pos) or #self.text + 1 -- false: table-operations*
	local c = self.text:sub(self.pos, self.pos)
	if c == "" then
		self.token = "end"
		self.value = nil
		return
	end
	local num = self.text:match("^%d+%.?%d*", self.pos)
	if num then
		self.token = "number"
		self.value = tonumber(num)
		self.pos += #num
		return
	end
	self.token = c
	self.value = nil
	self.pos += 1
end

function Parser:accept(token)
	if self.token == token then
		local value = self.value
		self:advance()
		return true, value
	end
	return false -- false: return-count
end

function Parser:factor()
	local ok, value = self:accept("number")
	if ok then
		return value
	end
	if self:accept("-") then
		return -self:factor()
	end
	if self:accept("(") then
		local inner = self:expr()
		if not self:accept(")") then
			error("expected )")
		end
		return inner
	end
	error("unexpected " .. tostring(self.token))
end

function Parser:term()
	local left = self:factor()
	while self.token == "*" or self.token == "/" do
		local op = self.token
		self:advance()
		local right = self:factor()
		if op == "*" then
			left = left * right
		else
			left = left / right
		end
	end
	return left
end

function Parser:expr()
	local left = self:term()
	while true do
		if self:accept("+") then
			left = left + self:term()
		elseif self:accept("-") then
			left = left - self:term()
		else
			break
		end
	end
	return left
end

local function eval(text)
	local p = Parser.new(text)
	local v = p:expr()
	if p.token ~= "end" then
		error("trailing input")
	end
	return v
end
print(eval("1 + 2 * 3"))
print(eval("(1 + 2) * -3"))
print(pcall(eval, "1 +"))
print(pcall(eval, "1 2"))

local ops = {
	["+"] = { prec = 1, fn = function(a, b) return a + b end },
	["*"] = { prec = 2, fn = function(a, b) return a * b end },
	["^"] = { prec = 3, right = true, fn = function(a, b) return a ^ b end },
}
local function climb(tokens, min)
	local lhs = table.remove(tokens, 1)
	while tokens[1] and ops[tokens[1]] and ops[tokens[1]].prec >= min do
		local op = ops[table.remove(tokens, 1)]
		local rhs = climb(tokens, op.right and op.prec or op.prec + 1)
		lhs = op.fn(lhs, rhs)
	end
	return lhs
end
print(climb({ 2, "+", 3, "*", 2, "^", 2 }, 0))
