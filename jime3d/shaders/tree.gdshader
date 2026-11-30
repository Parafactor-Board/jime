// Fa (MultiMesh): a lomb a magassággal négyzetesen nő kitéréssel ring, a talppont (y = 0) mozdulatlan.
// lumpy > 0: rögös lombkorona (a csúcsok a normál mentén, példányonként eltérő zajjal tolódnak).
shader_type spatial;

global uniform float anim_time;
uniform float sway = 0.05;
uniform float tint = 1.0;
uniform float lumpy = 0.0;
uniform float shade_low = 1.0;
varying vec3 inst_color;
varying float height;

float h3(vec3 p) { return fract(sin(dot(p, vec3(127.1, 311.7, 74.7))) * 43758.5453); }
float n3(vec3 p) {
	vec3 i = floor(p), f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(mix(h3(i), h3(i + vec3(1, 0, 0)), f.x), mix(h3(i + vec3(0, 1, 0)), h3(i + vec3(1, 1, 0)), f.x), f.y),
	           mix(mix(h3(i + vec3(0, 0, 1)), h3(i + vec3(1, 0, 1)), f.x), mix(h3(i + vec3(0, 1, 1)), h3(i + vec3(1, 1, 1)), f.x), f.y), f.z);
}

void vertex() {
	inst_color = COLOR.rgb;
	float phase = INSTANCE_CUSTOM.x * 6.2831;
	if (lumpy > 0.0) {
		VERTEX += NORMAL * (n3(VERTEX * 7.0 + phase) - 0.5) * lumpy;
	}
	height = VERTEX.y;
	float k = clamp(VERTEX.y, 0.0, 1.0);
	k *= k;
	VERTEX.x += sin(anim_time * 1.3 + phase) * sway * k;
	VERTEX.z += cos(anim_time * 1.05 + phase * 1.7) * sway * 0.6 * k;
}

void fragment() {
	float low = mix(shade_low, 1.0, smoothstep(0.3, 1.0, height));
	ALBEDO = inst_color * tint * low;
	ROUGHNESS = 0.9;
	SPECULAR = 0.05;
}
