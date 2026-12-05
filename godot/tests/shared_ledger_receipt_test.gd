extends SceneTree
const Balance=preload("res://core/ecobalance.gd")

func receipt(balance) -> Dictionary:
	var state:Dictionary=balance.state()
	state.bodyShadowCurrent=0.0
	state.sixPoolGate=balance.six_pool_gate([],12.0,0.0)
	return state

func boundary_json_roundtrip() -> bool:
	var Water=preload("res://core/water_column.gd")
	var column=Water.new()
	column.configure([{"id":"surface","minDepth":0.0,"maxDepth":100.0}],12.0)
	for value in [{"version":1,"direction":-1,"rows":[]},{"version":1,"direction":0,"rows":[{"id":"surface","minDepth":0.0,"maxDepth":100.0,"amount":3.25}]}]:
		var raw:Variant=JSON.parse_string(JSON.stringify(value))
		if not column.restore_shared_boundary(raw) or column.shared_boundary_budget!=raw:
			return false
	for direction in [true,"0",0.5,2.0]:
		if column.restore_shared_boundary({"version":1,"direction":direction,"rows":[]}):
			return false
	return not column.restore_shared_boundary({"version":true,"direction":-1,"rows":[]})

func _initialize() -> void:
	if not boundary_json_roundtrip():
		push_error("shared boundary JSON restore parity")
		quit(1)
		return
	var balance=Balance.new()
	balance.reset()
	var initial:Dictionary=receipt(balance)
	# Actual engine stock operations, with external flux accounted once.
	balance.grow("krill",4.0)
	balance.take("krill",2.0)
	var changed:Dictionary=receipt(balance)
	# Deliberate mismatch: bypass the inventory writer, without changing
	# any authoritative world or persisted save.
	balance.stocks["krill"]+=10.0
	var invalid:Dictionary=receipt(balance)
	if not initial.sixPoolGate.passed or not changed.sixPoolGate.passed or invalid.sixPoolGate.passed:
		push_error("shared ledger fixture conservation mismatch")
		quit(1)
		return
	print("SHARED_LEDGER_RECEIPTS="+JSON.stringify([initial,changed,invalid],"",true,true))
	quit(0)
