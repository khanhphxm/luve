local b = {}
function b.nameOfA()
	local a = require("./cycle_a") -- false: cyclic-require*
	return a.name()
end
return b
