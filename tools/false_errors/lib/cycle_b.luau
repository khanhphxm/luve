local b = {}
function b.nameOfA()
	local a = require("./cycle_a")
	return a.name()
end
return b
