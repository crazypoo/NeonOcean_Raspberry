extends RefCounted
## Native owner commits private records, then publishes detached read views.
## Reference writes are available only without an active native graph.
static func read_isolated(kernel) -> bool:
	return kernel!=null and kernel.has_method("graph_read") and kernel.graph_active()

static func read(kernel,domain:String,reference:Variant) -> Variant:
	if read_isolated(kernel):
		return kernel.graph_read(domain)
	return reference

static func apply(kernel,domain:String,container:Variant,op:int,key:Variant=null,value:Variant=null) -> void:
	if kernel!=null and kernel.has_method("graph_mutate"):
		if kernel.graph_mutate(domain,container,op,key,value):
			return
		if kernel.has_method("graph_active") and kernel.graph_active():
			push_error("native graph write rejected: "+domain)
			return
		kernel.graph_clear()
	match op:
		0: container[key]=value
		1: container.erase(key)
		2: container.append(value)
		3: container.erase(value)
		4: container.remove_at(int(key))
		5:
			var copy:Array=value.duplicate()
			container.clear()
			container.append_array(copy)
		6: container.merge(value,true)
		7: container.clear()

static func put(kernel,domain:String,container:Dictionary,key:Variant,value:Variant) -> void:
	apply(kernel,domain,container,0,key,value)
static func erase(kernel,domain:String,container:Dictionary,key:Variant) -> void:
	apply(kernel,domain,container,1,key)
static func append(kernel,domain:String,container:Array,value:Variant) -> void:
	apply(kernel,domain,container,2,null,value)
static func remove(kernel,domain:String,container:Array,value:Variant) -> void:
	apply(kernel,domain,container,3,null,value)
static func remove_at(kernel,domain:String,container:Array,index:int) -> void:
	apply(kernel,domain,container,4,index)
static func replace(kernel,domain:String,container:Array,values:Array) -> void:
	apply(kernel,domain,container,5,null,values)
static func merge(kernel,domain:String,container:Dictionary,values:Dictionary) -> void:
	apply(kernel,domain,container,6,null,values)

static func clear(kernel,domain:String,container:Variant) -> void:
	apply(kernel,domain,container,7)
