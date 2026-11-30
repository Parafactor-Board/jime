// Terep: az eredeti lapkép textúraként; a geometria nem animálódik.
// detail_bump > 0 (hybrid stílus): finom részletnormál a festmény világosságából (a világos kiemelkedik).
// foliage_sway > 0 (relief stílus): a festett lombok képe 1-2 képpontnyit ring a szélben (sway_tex * sway_channel
// a lombterület); a széllökés a wind_pattern mintával vonul végig. Az idő az anim_time (P = szünet).
// sway_min_px: a kilengés legalább ennyi képernyőpixel, így a teljes térképnyi, kicsi lapokon is látszik.
// torch_flicker > 0 (relief stílus): a sway_tex kék csatornája a fáklyák fénye; ott a festmény fényereje lobog.
shader_type spatial;
render_mode cull_disabled;

global uniform float anim_time;
uniform sampler2D albedo_tex : source_color, filter_linear_mipmap, repeat_disable;
uniform sampler2D sway_tex : hint_default_black, filter_linear_mipmap, repeat_disable;
uniform sampler2D wind_pattern : hint_default_white, repeat_enable, filter_linear;
uniform vec4 sway_channel = vec4(0.0, 1.0, 0.0, 0.0);
uniform float foliage_sway = 0.0;
uniform float sway_min_px = 1.5;
uniform float torch_flicker = 0.0;
uniform float sepia = 0.0;
uniform float detail_bump = 0.0;

float lum(vec2 uv) {
	return dot(texture(albedo_tex, uv).rgb, vec3(0.3, 0.59, 0.11));
}

void fragment() {
	vec2 uv = UV;
	if (foliage_sway > 0.0) {
		float leaf = smoothstep(0.3, 0.7, dot(textureLod(sway_tex, UV, 2.0), sway_channel));
		float gust = texture(wind_pattern, UV * 1.2 - vec2(0.9, 0.45) * anim_time * 0.025).r;
		vec2 w = vec2(sin(anim_time * 1.9 + UV.y * 70.0 + gust * 5.0) + 0.5 * sin(anim_time * 4.3 + UV.x * 160.0),
		              cos(anim_time * 1.5 + UV.x * 60.0 + gust * 4.0) * 0.6);
		vec2 px = fwidth(UV);
		float amp = max(0.0011, sway_min_px * max(px.x, px.y) / 1.5);
		uv += w * leaf * (0.25 + gust) * foliage_sway * amp;
	}
	vec3 col = texture(albedo_tex, uv).rgb;
	if (sepia > 0.0) {
		float g = dot(col, vec3(0.3, 0.59, 0.11));
		vec3 s = mix(vec3(0.17, 0.13, 0.09), vec3(0.85, 0.78, 0.63), g) * 0.8;
		col = mix(col, s, sepia);
	}
	if (torch_flicker > 0.0) {
		float glow = textureLod(sway_tex, UV, 0.0).b;
		if (glow > 0.002) {
			// fáklyánként más fázis (sima zajból), több frekvencia: szabálytalan lobogás
			float ph = texture(wind_pattern, UV * 0.7).r * 40.0;
			float f = 0.5 * sin(anim_time * 9.0 + ph) + 0.3 * sin(anim_time * 17.3 + ph * 1.7)
					+ 0.2 * sin(anim_time * 31.7 + ph * 0.6);
			float k = glow * torch_flicker;
			col *= 1.0 + k * (0.18 + 0.22 * f);
			EMISSION = col * vec3(1.0, 0.75, 0.45) * k * (0.25 + 0.2 * f);
		}
	}
	ALBEDO = col;
	ROUGHNESS = 0.95;
	SPECULAR = 0.1;
	if (detail_bump > 0.0) {
		vec2 e = 1.0 / vec2(textureSize(albedo_tex, 0));
		float dx = lum(UV + vec2(e.x, 0.0)) - lum(UV - vec2(e.x, 0.0));
		float dy = lum(UV + vec2(0.0, e.y)) - lum(UV - vec2(0.0, e.y));
		NORMAL_MAP = normalize(vec3(-dx * detail_bump * 4.0, dy * detail_bump * 4.0, 1.0)) * 0.5 + 0.5;
		NORMAL_MAP_DEPTH = 1.0;
	}
}
