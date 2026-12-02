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

static func local_visible_rect(view:Rect2,transform:Transform2D) -> Rect2:
	if not view.has_area() or absf(transform.determinant())<0.000001:
		return Rect2(Vector2.ZERO,WORLD_SIZE)
	var inv:=transform.affine_inverse()
	var result:=Rect2(inv*view.position,Vector2.ZERO)
	for corner in [Vector2(view.end.x,view.position.y),view.end,Vector2(view.position.x,view.end.y)]:
		result=result.expand(inv*corner)
	return result

## One shared geometry for drawing and hit testing; no world mutations.
static func safe_canvas(output:Vector2,orientation:int=0) -> Rect2:
	var oriented:=output if orientation==0 else Vector2(output.y,output.x)
	var ratio:=fit_rect(oriented).size.x/WORLD_SIZE.x
	var inset:=clampf(8.0/maxf(0.1,ratio),12.0,64.0)
	return Rect2(Vector2(inset,inset),WORLD_SIZE-Vector2.ONE*inset*2.0)

static func hud_rects(output:Vector2,orientation:int=0) -> Dictionary:
	var oriented:=output if orientation==0 else Vector2(output.y,output.x)
	var fitted:=fit_rect(oriented)
	var ratio:=fitted.size.x/WORLD_SIZE.x
	var small:=ratio>0.0 and ratio<0.75
	var safe:=safe_canvas(output,orientation)
	var pair_size:=Vector2(438,112) if small else Vector2(340,76)
	var reset_size:=Vector2(288,96) if small else Vector2(180,64)
	var modal_size:=Vector2(minf(1120,safe.size.x),470) if small else Vector2(760,360)
	var modal:=Rect2(safe.get_center()-modal_size*0.5,modal_size)
	var confirm_size:=Vector2(modal.size.x-60,120 if small else 70)
	var debug_width:=minf(650.0,safe.size.x-pair_size.x-16.0)
	var debug_rect:=Rect2(safe.position,Vector2(debug_width,180.0 if small else 132.0))
	return {"debug":debug_rect,"pair":Rect2(Vector2(safe.end.x-pair_size.x,safe.position.y),pair_size),"reset":Rect2(Vector2(safe.end.x-reset_size.x,safe.position.y+pair_size.y+8),reset_size),"confirm":Rect2(Vector2(modal.get_center().x-confirm_size.x*0.5,modal.end.y-confirm_size.y-16),confirm_size),"modal":modal}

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


## The same rectangles drive painting and mouse/touch-emulated input.
## Four controls use the available width; physical height >=44px where the
## fitted viewport permits it. No intersection with top pairing HUD.
static func observe_controls(output:Vector2,orientation:int=0) -> Dictionary:
	var oriented:=output if orientation==0 else Vector2(output.y,output.x)
	var ratio:=fit_rect(oriented).size.x/WORLD_SIZE.x
	if ratio<=0.0:
		return {}
	var safe:=safe_canvas(output,orientation)
	# Integer inward rounding prevents float32 edge overflow of the
	# last rectangle. Never shrink a hit target below the pixel budget.
	var keys:Array[String]=["manual","auto","follow","zoom","map","child","album"]
	var left:int=ceili(safe.position.x)+1
	var right:int=floori(safe.end.x)-1
	var bottom:int=floori(safe.end.y)-1
	var gap:int=ceili(maxf(12.0,4.0/ratio))
	var width:int=floori(float(right-left-(keys.size()-1)*gap)/float(keys.size()))
	var height:int=ceili(maxf(64.0,44.0/ratio))
	while float(width)*ratio<44.0 and keys.size()>5:
		keys.pop_back() # Narrow displays retain the original controls and keyboard shortcuts.
		width=floori(float(right-left-(keys.size()-1)*gap)/float(keys.size()))
	if float(width)*ratio<44.0 or float(height)>safe.size.y*0.42:
		return {}
	var result:Dictionary={}
	var hud:Dictionary=hud_rects(output,orientation)
	for i in range(keys.size()):
		var rect:=Rect2(Vector2(left+i*(width+gap),bottom-height),Vector2(width,height))
		if not safe.encloses(rect) or rect.intersects(hud.pair) or rect.intersects(hud.reset):
			return {}
		result[keys[i]]=rect
	return result

static func observe_map(output:Vector2,orientation:int=0) -> Rect2:
	var controls:Dictionary=observe_controls(output,orientation)
	if controls.is_empty():
		return Rect2()
	var safe:Rect2=safe_canvas(output,orientation)
	var hud:Dictionary=hud_rects(output,orientation)
	var top:float=ceilf(maxf(hud.pair.end.y,hud.reset.end.y))+12.0
	var bottom:float=floorf(controls.map.position.y)-12.0
	var room:float=bottom-top
	if room<100.0:
		return Rect2()
	var width:float=minf(safe.size.x-32.0,room*WORLD_SIZE.x/WORLD_SIZE.y)
	var height:float=width*WORLD_SIZE.y/WORLD_SIZE.x
	return Rect2(Vector2(safe.get_center().x-width*0.5,top+(room-height)*0.5),Vector2(width,height))
