// Procedurális terep: a lapkép helyett az anyagtérkép (R fű, G föld, B szikla, A út) és a víz/lomb maszk
// alapján saját, zajjal rajzolt anyagok. A geometria nem animálódik.
shader_type spatial;
render_mode cull_disabled;

uniform sampler2D mat_tex : filter_linear, repeat_disable;
uniform sampler2D mask_tex : filter_linear, repeat_disable;
uniform float sepia = 0.0;
uniform float detail = 1.0;
uniform vec3 meadow = vec3(0.20, 0.27, 0.08);
uniform vec3 grass = vec3(0.40, 0.52, 0.13);
uniform vec3 dirt = vec3(0.36, 0.27, 0.15);
uniform vec3 forest = vec3(0.13, 0.15, 0.06);
uniform vec3 rock = vec3(0.56, 0.54, 0.50);
uniform vec3 path = vec3(0.80, 0.77, 0.68);
uniform vec3 bed = vec3(0.20, 0.19, 0.14);

varying float up;

float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 p) {
	vec2 i = floor(p), f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}
float fbm(vec2 p) {
	float a = 0.5, s = 0.0;
	for (int i = 0; i < 5; i++) { s += a * noise(p); p *= 2.07; a *= 0.5; }
	return s;
}

void vertex() {
	up = normalize((MODEL_MATRIX * vec4(NORMAL, 0.0)).xyz).y;
}

void fragment() {
	vec4 m = texture(mat_tex, UV);
	vec2 wf = texture(mask_tex, UV).rg;
	float n1 = fbm(UV * 60.0);
	float n2 = fbm(UV * 260.0 + 3.1);
	float n3 = noise(UV * 900.0);

	vec3 g = mix(meadow, grass, smoothstep(0.35, 0.75, n1)) * (0.85 + 0.3 * n2);
	vec3 col = g;
	col = mix(col, mix(grass * 1.15, grass * 0.8, n2), m.r * 0.8);
	col = mix(col, mix(dirt, dirt * 1.25, n2) * (0.85 + 0.25 * n3), m.g * 0.85);
	col = mix(col, forest * (0.8 + 0.4 * n2), smoothstep(0.3, 0.8, wf.g));
	float steep = 1.0 - smoothstep(0.80, 0.93, up);
	float rk = max(m.b, steep * 0.9);
	vec3 rc = rock * (0.7 + 0.45 * fbm(UV * 300.0 + 9.7)) * (0.9 + 0.15 * n3);
	col = mix(col, rc, smoothstep(0.15, 0.6, rk));
	col = mix(col, path * (0.88 + 0.14 * n2 + 0.06 * n3), smoothstep(0.25, 0.6, m.a));
	col = mix(col, bed * (0.8 + 0.4 * n2), smoothstep(0.3, 0.7, wf.r));

	if (sepia > 0.0) {
		float l = dot(col, vec3(0.3, 0.59, 0.11));
		col = mix(col, mix(vec3(0.17, 0.13, 0.09), vec3(0.85, 0.78, 0.63), l) * 0.8, sepia);
	}
	ALBEDO = col;
	vec2 q = UV * 700.0;
	float q0 = noise(q);
	vec2 dn = vec2(q0 - noise(q + vec2(0.3, 0.0)), q0 - noise(q + vec2(0.0, 0.3))) * 0.8 * detail;
	NORMAL_MAP = vec3(dn * (0.4 + rk) + 0.5, 1.0);
	NORMAL_MAP_DEPTH = 0.6;
	ROUGHNESS = mix(0.95, 0.75, rk);
	SPECULAR = 0.15;
}
