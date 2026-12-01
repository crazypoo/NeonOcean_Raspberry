extends RefCounted
## Local render-only 16:9 viewport. Hidden migration margins remain world
## coordinates but cannot accidentally become new ecology boundaries.
const SIZE:=Vector2(1280.0,720.0)
var center:=SIZE*0.5
var zoom:=1.0
var revision:=0

func configure(target:Vector2,factor:float) -> bool:
	if not target.is_finite() or not is_finite(factor) or factor<1.0 or factor>4.0:
		return false
	var half:=SIZE/(factor*2.0)
	var next:=target.clamp(half,SIZE-half)
	if next!=center or factor!=zoom:
		center=next
		zoom=factor
		revision+=1
	return true

func bounds() -> Rect2:
	return Rect2(center-SIZE/(2.0*zoom),SIZE/zoom)

func matrix() -> Transform2D:
	return Transform2D(0.0,Vector2.ONE*zoom,0.0,-bounds().position*zoom)

func to_world(p:Vector2) -> Vector2:
	return bounds().position+p/zoom

func visible(p:Vector2,margin:float=0.0) -> bool:
	return p.is_finite() and bounds().grow(maxf(0.0,margin)).has_point(p)

static func interpolated(previous:Vector2,current:Vector2,alpha:float) -> Vector2:
	# Wrapped/teleported coordinates snap; never draw a line across the ocean.
	return current if previous.distance_squared_to(current)>10000.0 else previous.lerp(current,clampf(alpha,0.0,1.0))
