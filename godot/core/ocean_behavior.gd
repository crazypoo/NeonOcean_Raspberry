extends RefCounted
## Arcade behavior profiles, not a biological simulation.
const MIGRATORY := ["shark", "orca", "whale", "dolphin", "seal", "turtle", "humpback", "pilot", "sperm"]
const ANCHORED := ["coral", "anemone", "seaweed"]
const BENTHIC := ["crab", "hermit", "starfish", "snail", "shrimp", "octopus"]
const BREATHERS := ["orca", "whale", "dolphin", "seal", "turtle", "humpback", "pilot", "sperm"]
const PREDATORS := ["shark", "orca"]
const WORLD_MIN := -640.0
const WORLD_MAX := 1920.0

static func visible(p: Vector2, margin: float = 0.0) -> bool:
	return p.x >= -margin and p.x <= 1280.0 + margin

static func bounds(shape: String) -> Vector2:
	return Vector2(WORLD_MIN, WORLD_MAX) if MIGRATORY.has(shape) else Vector2(12, 1268)

static func desired(c: Dictionary, now: float) -> Vector2:
	var spec: Dictionary = c.spec
	var shape: String = spec.shape
	var speed: float = float(spec.speed)
	var phase: float = now + float(c.phase) * 4.0
	var dir: float = float(c.dir)
	if ANCHORED.has(shape):
		return Vector2.ZERO
	if BENTHIC.has(shape):
		var bounce := maxf(0.0, sin(phase * 2.8)) if shape == "shrimp" else 0.0
		var pace := 0.35 + 0.65 * absf(sin(phase * 0.7))
		return Vector2(dir * speed * pace, -speed * bounce * 0.8)
	match shape:
		"jelly":
			return Vector2(dir * speed * 0.45, -speed * (0.15 + 0.55 * maxf(0.0, sin(phase * 2.5))))
		"squid":
			return Vector2(dir * speed * (0.35 + 1.15 * maxf(0.0, sin(phase * 3.0))), sin(phase * 1.6) * speed * 0.45)
		"seahorse":
			return Vector2(dir * speed * 0.5, sin(phase * 1.2) * speed * 0.65)
		"phyto", "zoo":
			return Vector2(dir * speed * 0.6, sin(phase * 0.7) * speed * 0.7)
		"whale", "humpback", "sperm":
			return Vector2(dir * speed, sin(phase * 0.28) * speed * 0.2)
		"dolphin", "pilot":
			return Vector2(dir * speed * (0.7 + 0.3 * absf(sin(phase))), sin(phase * 1.4) * speed * 0.55)
		"turtle", "seal":
			return Vector2(dir * speed, sin(phase * 0.65) * speed * 0.42)
		_:
			return Vector2(dir * speed, sin(phase * 0.8) * speed * 0.28)
