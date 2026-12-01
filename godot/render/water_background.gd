extends Node2D
## A single continuous water field, behind weeds and creatures. No simulation data.
var area:=Rect2(0,0,1280,720)
var tint:=Color("#02070c")

func _ready() -> void:
	z_index=-3
	queue_redraw()

func update_water(next:Rect2,color:Color) -> void:
	if next.has_area() and (not area.is_equal_approx(next) or tint!=color):
		area=next
		tint=color
		queue_redraw()

func shade(y:float) -> Color:
	var depth:=clampf(y/720.0,0.0,1.0)
	return tint.lightened(0.055).lerp(tint.darkened(0.26),depth)

func _draw() -> void:
	# Clamp depth, not position: extended margins meet the world without a seam.
	var boundaries:Array[float]=[area.position.y]
	if area.position.y<0.0 and area.end.y>0.0:
		boundaries.append(0.0)
	if area.position.y<720.0 and area.end.y>720.0:
		boundaries.append(720.0)
	boundaries.append(area.end.y)
	for i in range(boundaries.size()-1):
		var y0:=boundaries[i]
		var y1:=boundaries[i+1]
		var top:=shade(y0)
		var bottom:=shade(y1)
		draw_polygon(PackedVector2Array([Vector2(area.position.x,y0),Vector2(area.end.x,y0),Vector2(area.end.x,y1),Vector2(area.position.x,y1)]),PackedColorArray([top,top,bottom,bottom]))
