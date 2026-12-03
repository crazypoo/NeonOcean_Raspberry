extends SceneTree
const Balance=preload("res://core/ecobalance.gd")

func receipt(balance) -> Dictionary:
	var state:Dictionary=balance.state()
	state.bodyShadowCurrent=0.0
	state.sixPoolGate=balance.six_pool_gate([],12.0,0.0)
	return state

func _initialize() -> void:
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
