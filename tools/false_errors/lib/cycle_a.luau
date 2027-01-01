local b = require("./cycle_b") -- false: cyclic-require*
local a = {}
function a.name()
	return "a"
end
function a.go()
	return b.nameOfA()
end
return a
