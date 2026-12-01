extends RefCounted
## Display-only geometry. The logical ocean and saved coordinates never depend
## on the screen or internal render target. Fit preserves creature proportions.
const WORLD_SIZE:=Vector2(1280.0,720.0)

static func fit_rect(output:Vector2) -> Rect2:
	if not output.is_finite() or output.x<=0.0 or output.y<=0.0:
		return Rect2()
	var factor:=minf(output.x/WORLD_SIZE.x,output.y/WORLD_SIZE.y)
	var extent:=WORLD_SIZE*factor
	return Rect2((output-extent)*0.5,extent)

static func output_to_canvas(point:Vector2,output:Vector2) -> Vector2:
	var fitted:=fit_rect(output)
	if not point.is_finite() or not fitted.has_point(point):
		return Vector2(-1.0,-1.0)
	return (point-fitted.position)*WORLD_SIZE/fitted.size

static func canvas_to_output(point:Vector2,output:Vector2) -> Vector2:
	var fitted:=fit_rect(output)
	if not point.is_finite() or not Rect2(Vector2.ZERO,WORLD_SIZE).has_point(point) or not fitted.has_area():
		return Vector2(-1.0,-1.0)
	return fitted.position+point*fitted.size/WORLD_SIZE

## One shared geometry for drawing and hit testing; no world mutations.
static func hud_rects(output:Vector2) -> Dictionary:
	var fitted:=fit_rect(output)
	var ratio:=fitted.size.x/WORLD_SIZE.x
	var small:=ratio>0.0 and ratio<0.75
	if small:
		return {"pair":Rect2(830,12,438,112),"reset":Rect2(980,132,288,96),"confirm":Rect2(120,435,1040,120),"modal":Rect2(80,130,1120,470)}
	return {"pair":Rect2(940,0,340,76),"reset":Rect2(1100,76,180,64),"confirm":Rect2(290,350,700,70),"modal":Rect2(260,165,760,360)}

static func snapshot(window:Window) -> Dictionary:
	var backend:=DisplayServer.get_name()
	var result:Dictionary={"version":1,"backend":backend,"session":OS.get_environment("XDG_SESSION_TYPE"),"world":[1280,720],"aspectPolicy":"fit","headless":backend=="headless","render":[window.content_scale_size.x,window.content_scale_size.y]}
	if backend=="headless":
		return result
	if DisplayServer.get_screen_count()<=0:
		return result
	var screen:=clampi(window.current_screen,0,DisplayServer.get_screen_count()-1)
	var output:=DisplayServer.screen_get_size(screen)
	var window_size:=window.size
	var fitted:=fit_rect(Vector2(window_size))
	result["reportedScreen"]=[output.x,output.y]
	result["window"]=[window_size.x,window_size.y]
	result["dpi"]=DisplayServer.screen_get_dpi(screen)
	result["fit"]=[fitted.position.x,fitted.position.y,fitted.size.x,fitted.size.y]
	return result
