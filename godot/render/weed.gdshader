shader_type canvas_item;
render_mode unshaded;
uniform float animation_time = 0.0;
void vertex() {
	float f = UV.y;
	VERTEX.x += sin(animation_time * 1.1 + f * 4.5 + UV.x) * 16.0 * f;
}
