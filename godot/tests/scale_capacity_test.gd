extends SceneTree
const Capacity=preload("res://core/capacity_contract.gd")
const Grid=preload("res://core/spatial_grid.gd")
func _initialize() -> void:
	var ok:bool=Capacity.available(99,1,99)==0 and Capacity.available(50,5,4090)==1
	ok=ok and not Capacity.admits(99,1,99) and Capacity.admits(99,1,99,1,1)
	ok=ok and not Capacity.admits(100,0,100) and not Capacity.admits(90,0,4096)
	ok=ok and not Capacity.admits(99,1,99,1,2)
	for n in [100,200,300,500,1000]:
		var positions:Array[Vector2]=[]
		for i in range(n):
			positions.append(Vector2(i*17%1280,i*29%720))
		var grid=Grid.new()
		grid.rebuild(positions)
		var window:=Rect2(190,180,350,250)
		for halo in [0.0,192.0]:
			var expected:Array[int]=[]
			for i in range(n):
				if window.grow(halo).has_point(positions[i]):
					expected.append(i)
			ok=ok and grid.observation_indices(positions,window,halo)==expected
		# Moving observation window must not alter the stored positions.
		ok=ok and grid.observation_indices(positions,Rect2(0,0,1280,720)).size()==n
		var wire:Dictionary=JSON.parse_string(JSON.stringify(Capacity.describe(100,0,100,n,75)))
		ok=ok and int(wire.nativeExplorationMax)==n and int(wire.runtimeLimit)==100 and int(wire.visibleCount)==75 and not wire.expandedCapacityEnabled
	print("SCALE capacity and observation fixture: ",ok)
	quit(0 if ok else 1)
