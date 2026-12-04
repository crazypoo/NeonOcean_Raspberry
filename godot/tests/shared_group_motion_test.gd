extends SceneTree
const Motion=preload("res://core/shared_group_motion.gd")
var failed:=false
func check(ok:bool,label:String) -> void:
	if not ok:
		failed=true
		push_error(label)

func _initialize() -> void:
	var scope:Dictionary={"worldId":"legacy","worldEpoch":2}
	var subject:String="00000000-0000-4000-8000-000000000001"
	var peer:String="00000000-0000-4000-8000-000000000002"
	var row:Dictionary={"owner":"a".repeat(64),"scope":"b".repeat(64),"subject":subject,
		"species":"atlantic_herring","peer":peer,"peerOwner":"c".repeat(64),"peerScope":"d".repeat(64),
		"group":"e".repeat(64),"request":"f".repeat(64),"leader":peer,"leaderOwner":"c".repeat(64),"component":"1".repeat(64)}
	var packet:Dictionary={"version":1,"scope":scope,"publishedAt":100.0,"status":{"controlRevision":3,
		"ecologyWrites":false,"epoch":"2".repeat(64),"localDurableRound":{"digest":"3".repeat(64),"membershipEpoch":"4".repeat(64)},
		"ecologyGroupView":{"complete":true,"consistent":true,"writes":false,
		"decision":{"state":"confirmed","writes":false,"expectedOwners":2,"confirmedOwners":2,"digest":"5".repeat(64),"expiresAt":120.0},
		"steering":{"version":1,"digest":"5".repeat(64),"expiresAt":103.0,"rows":[row]}}}}
	var plan:Dictionary=Motion.parse(packet,scope,3,100.0,1000)
	check(not plan.is_empty() and Motion.active(plan,100.1,1100),"confirmed local motion projection")
	check(not Motion.active(plan,103.0,4000),"wall expiry")
	check(not Motion.active(plan,100.1,4000),"monotonic expiry")
	check(Motion.parse(packet,scope,2,100.0,1000).is_empty(),"control revision mismatch")
	check(Motion.parse(packet,{"worldId":"legacy","worldEpoch":3},3,100.0,1000).is_empty(),"world mismatch")
	var again:Dictionary=Motion.parse(packet,scope,3,100.0,1500,plan)
	check(not again.is_empty() and again.deadline==plan.deadline,"duplicate packet cannot renew")
	var c:Dictionary={"uuid":subject,"spec":{"id":"atlantic_herring"}}
	check(Motion.matches(c,row,row),"exact local signed link")
	var wrong:Dictionary=row.duplicate(true)
	wrong.request="9".repeat(64)
	check(not Motion.matches(c,row,wrong),"stale request cannot steer")
	packet.status.ecologyGroupView.decision.state="unconfirmed"
	check(Motion.parse(packet,scope,3,100.0,1000).is_empty(),"unconfirmed no motion")
	quit(1 if failed else 0)
