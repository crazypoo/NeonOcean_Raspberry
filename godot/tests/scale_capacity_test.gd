extends SceneTree
const Capacity=preload("res://core/capacity_contract.gd")
const Grid=preload("res://core/spatial_grid.gd")
const Visitors=preload("res://core/visitor_capacity.gd")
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
	var counts:Dictionary=Capacity.population_counts([{"spec":{"id":"neon_fish"}},{"spec":{"id":"krill"}},{"spec":{"id":"krill"}}],{"krill":"krill"})
	ok=ok and counts.individualCount==1 and counts.proxyCount==2 and counts.residentSlots==3 and counts.proxyGroups.krill==2
	var pool=Visitors.new()
	var remote:Array=[]
	for i in range(32):
		remote.append({"uuid":"00000000-0000-4000-8000-%012d"%i,"species":"neon_fish","position":Vector2.ZERO,"mass":999})
	ok=ok and not pool.admit_frame("peerA","s1",1,remote,1)
	pool.configure(true)
	ok=ok and pool.admit_frame("peerA","s1",1,remote,1) and pool.count()==32
	ok=ok and not pool.admit_frame("peerB","s2",1,[remote[0]],2)
	ok=ok and pool.count()==32 and not pool.projections()[0].has("mass")
	ok=ok and not pool.admit_frame("peerA","s1",1,remote,3)
	pool.expire(15002)
	ok=ok and pool.count()==0 and pool.admit_frame("peerB","s2",1,[remote[0]],15003)
	pool.disconnect_peer("peerB")
	ok=ok and pool.count()==0
	ok=ok and pool.configure_scoped("legacy",3)
	ok=ok and not pool.admit_frame("peerA","s3",1,[remote[0]],1)
	ok=ok and not pool.admit_scoped("legacy",2,"peerA","s3",1,[remote[0]],1)
	ok=ok and pool.admit_scoped("legacy",3,"peerA","s3",1,[remote[0]],1)
	pool.disconnect_peer("peerA")
	ok=ok and not pool.admit_scoped("legacy",3,"peerA","s3",2,[remote[0]],2)
	ok=ok and pool.admit_scoped("legacy",3,"peerA","s4",1,[remote[0]],2)
	ok=ok and pool.configure_scoped("another",4) and pool.count()==0
	ok=ok and not pool.admit_scoped("legacy",3,"peerA","s4",2,[remote[0]],3)
	print("SCALE capacity and observation fixture: ",ok)
	quit(0 if ok else 1)
