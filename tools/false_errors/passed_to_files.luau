local options = require("./lib/options")
print(options.get(), options.get({ x = 2 })) -- false: argument-count
print(#options.take({ 1, 2, 3 }), #options.take({ 1, 2, 3 }, 2)) -- false: argument-count
print(options.capture(function() -- false: type-mismatch
	print("no result")
end).ok)
print(options.sum(vector.create(1, 2, 3)), options.sum({ x = 1, y = 1, z = 1 })) -- false: type-mismatch
print(options.area({ kind = "circle", r = 2 }), options.area({ kind = "rect", size = { w = 1 } })) -- false: missing-field
print(options.code({ slot = 4 }), options.code({ name = "A" }))
