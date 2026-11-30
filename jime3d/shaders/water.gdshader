// Vízfelület: csak a felület színe/fénye mozog. A partvonal (alfa) a torzítatlan maszkból jön
// (textureLod 0), így időben nem változik.
// procedural: saját szín a mélységből (a maszk elmosott mipmapje ~ távolság a parttól), a part mentén
// lüktető hab, a meder irányában (a mélység gradiensére merőlegesen) áramló minta és hullámgyűrűk.
shader_type spatial;
render_mode blend_mix, depth_draw_never, cull_disabled;

global uniform float anim_time;
uniform sampler2D albedo_tex : source_color, filter_linear_mipmap, repeat_disable;
uniform sampler2D mask_tex : filter_linear_mipmap, repeat_disable;
uniform float strength = 1.0;
uniform bool procedural = false;
uniform vec3 shallow : source_color = vec3(0.36, 0.55, 0.55);
uniform vec3 deep : source_color = vec3(0.07, 0.20, 0.32);
uniform vec3 foam_color : source_color = vec3(0.92, 0.95, 0.93);
uniform float foam_amount = 1.0;
uniform float flow_speed = 0.02;
uniform float ripples = 1.0;
uniform float realism = 0.0;   // hybrid: a lapkép színe marad, rá mélység, parti hab, áramlás

float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 p) {
	vec2 i = floor(p), f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}
float fbm(vec2 p) {
	float a = 0.5, s = 0.0;
	for (int i = 0; i < 5; i++) { s += a * noise(p); p *= 2.03; a *= 0.5; }
	return s;
}
// Két, félfázissal eltolt réteg: a minta folyamatosan áramlik, de nem nyúlik el.
float flowing(vec2 uv, vec2 dir, float scale) {
	float t = anim_time * flow_speed;
	float p0 = fract(t), p1 = fract(t + 0.5);
	float w = abs(p0 - 0.5) * 2.0;
	float a = fbm(uv * scale - dir * p0 * 3.0);
	float b = fbm(uv * scale - dir * p1 * 3.0 + 4.7);
	return mix(a, b, w);
}

void fragment() {
	float a = smoothstep(0.3, 0.7, textureLod(mask_tex, UV, 0.0).r);
	if (a < 0.01) discard;
	float t = anim_time;
	vec2 flow = vec2(fbm(UV * 40.0 + vec2(t * 0.25, t * 0.10)),
	                 fbm(UV * 40.0 + vec2(-t * 0.20, t * 0.27) + 7.3)) - 0.5;
	vec3 col;
	if (!procedural && realism > 0.0) {
		float d = smoothstep(0.55, 0.98, textureLod(mask_tex, UV, 4.0).r);
		float e = 0.004;
		vec2 g = vec2(textureLod(mask_tex, UV + vec2(e, 0.0), 4.0).r - textureLod(mask_tex, UV - vec2(e, 0.0), 4.0).r,
		              textureLod(mask_tex, UV + vec2(0.0, e), 4.0).r - textureLod(mask_tex, UV - vec2(0.0, e), 4.0).r);
		vec2 along = length(g) > 1e-4 ? normalize(vec2(-g.y, g.x)) : vec2(0.7, 0.7);
		float f1 = flowing(UV, along, 70.0);
		float f2 = flowing(UV + 3.1, along, 160.0);
		col = texture(albedo_tex, UV + (vec2(f1, f2) - 0.5) * 0.003).rgb;
		col *= mix(1.0, 0.68, d) * (0.92 + 0.16 * f1);
		float shore = 1.0 - smoothstep(0.0, 0.3, d);
		float pulse = 0.5 + 0.5 * sin(t * 1.1 - d * 18.0 + f1 * 4.0);
		float foam = shore * smoothstep(0.55, 0.8, f2 * 0.7 + pulse * 0.45) * foam_amount * realism;
		col = mix(col, foam_color, clamp(foam, 0.0, 1.0) * 0.45);
		NORMAL_MAP = vec3((vec2(f1, f2) - 0.5) * 0.9 + 0.5, 1.0);
	} else if (procedural) {
		float d = smoothstep(0.55, 0.98, textureLod(mask_tex, UV, 4.0).r);
		float e = 0.004;
		vec2 g = vec2(textureLod(mask_tex, UV + vec2(e, 0.0), 4.0).r - textureLod(mask_tex, UV - vec2(e, 0.0), 4.0).r,
		              textureLod(mask_tex, UV + vec2(0.0, e), 4.0).r - textureLod(mask_tex, UV - vec2(0.0, e), 4.0).r);
		vec2 along = length(g) > 1e-4 ? normalize(vec2(-g.y, g.x)) : vec2(0.7, 0.7);
		float f1 = flowing(UV, along, 70.0);
		float f2 = flowing(UV + 3.1, along, 160.0);
		col = mix(shallow, deep, d) * (0.82 + 0.35 * f1);
		float streak = smoothstep(0.62, 0.8, f2) * (1.0 - d * 0.6);
		col += streak * 0.12 * foam_color;
		float shore = 1.0 - smoothstep(0.0, 0.35, d);
		float pulse = 0.5 + 0.5 * sin(t * 1.3 - d * 18.0 + f1 * 4.0);
		float foam = shore * smoothstep(0.45, 0.75, f2 * 0.7 + pulse * 0.5) * foam_amount;
		col = mix(col, foam_color, clamp(foam, 0.0, 1.0) * 0.85);
		vec2 cell = floor(UV * 55.0);
		vec2 cf = fract(UV * 55.0) - 0.5;
		float rnd = hash(cell);
		float life = fract(t * 0.25 + rnd);
		float ring = smoothstep(0.05, 0.0, abs(length(cf) - life * 0.45)) * (1.0 - life) * step(0.82, rnd);
		col += ring * 0.25 * ripples * d * foam_color;
		NORMAL_MAP = vec3((vec2(f1, f2) - 0.5) * 0.6 + 0.5, 1.0);
	} else {
		col = texture(albedo_tex, UV + flow * 0.004 * strength).rgb;
		NORMAL_MAP = vec3(flow * 0.5 * strength + 0.5, 1.0);
	}
	float sh = pow(max(0.0, fbm(UV * 90.0 + vec2(t * 0.6, -t * 0.4)) - 0.55) * 2.4, 3.0);
	col += sh * vec3(0.55, 0.65, 0.75) * strength;
	ALBEDO = col;
	ALPHA = a * 0.92;
	ROUGHNESS = realism > 0.0 ? 0.06 : 0.15;
	SPECULAR = 0.6;
}
