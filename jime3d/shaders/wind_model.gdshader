// Modell (fa, bokor, szikla) MultiMesh-példányokon, rétegzett széllel.
// - lökéshullám: a világkoordinátában csúszó wind_pattern, így a széllökés végigvonul a térképen;
// - hajlás: a magasság négyzetével nő, a talppont (y = 0) mozdulatlan;
// - levélrezgés (leaf > 0): gyors, kis kitérés a normál mentén, a lökés erejével.
// Az idő az anim_time (P = szünet). A terepet és a mezőket nem érinti.
shader_type spatial;
render_mode cull_disabled;

global uniform float anim_time;
uniform sampler2D wind_pattern : repeat_enable, filter_linear;
uniform vec3 surface_color : source_color = vec3(0.5);
uniform bool instance_tint = false;
uniform float leaf = 0.0;
uniform float model_height = 1.3;
uniform float bend = 0.0;
uniform float flutter = 0.0;
uniform vec2 wind_dir = vec2(0.9, 0.45);
uniform float gust_scale = 0.15;
uniform float gust_speed = 0.06;
uniform float shade_low = 1.0;

varying vec3 tint;
varying float hk;

void vertex() {
	tint = COLOR.rgb;
	vec3 origin = MODEL_MATRIX[3].xyz;
	float h = clamp(VERTEX.y / model_height, 0.0, 1.5);
	hk = h;
	if (bend > 0.0 || flutter > 0.0) {
		float gust = texture(wind_pattern, origin.xz * gust_scale - wind_dir * anim_time * gust_speed).r;
		float phase = origin.x * 3.1 + origin.z * 2.3;
		float sway = gust * 1.2 + 0.25 * sin(anim_time * 1.6 + phase) + 0.1 * sin(anim_time * 3.7 + phase * 1.7);
		vec3 off = vec3(wind_dir.x, 0.0, wind_dir.y) * bend * h * h * sway;
		vec3 local = inverse(mat3(MODEL_MATRIX)) * off;
		VERTEX += local;
		if (leaf > 0.0) {
			float f = sin(anim_time * 9.0 + dot(VERTEX, vec3(17.0, 11.0, 23.0)) + phase * 5.0);
			VERTEX += NORMAL * f * flutter * leaf * (0.35 + gust) * h;
		}
	}
}

void fragment() {
	vec3 col = instance_tint ? tint : surface_color;
	ALBEDO = col * mix(shade_low, 1.0, smoothstep(0.15, 0.75, hk));
	ROUGHNESS = 0.85;
	SPECULAR = 0.08;
}
