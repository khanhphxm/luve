local Base = {}
Base.__index = Base
function Base.new(obj)
	return setmetatable({ obj = obj }, Base)
end
function Base:getObject()
	return self.obj
end
return Base
