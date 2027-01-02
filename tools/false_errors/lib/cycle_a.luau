local b = require("./cycle_b")
local a = {}
function a.name()
	return "a"
end
function a.go()
	return b.nameOfA()
end
return a
