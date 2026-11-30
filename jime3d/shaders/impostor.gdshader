// Fa-impostor: kamerára néző lap, a tools/bake_impostors.gd által sütött rácsból (N irány, a kamera
// dőlésszögéből). A képkockát a nézőirány és a példány elforgatása választja ki; a fény a sütött
// nézettérbeli normálból dinamikus. Szél: a lap teteje a magasság négyzetével hajlik (lökéshullám a
// wind_pattern mintából, világkoordinátában), a lomb apró, gyors UV-rezgéssel. Idő: anim_time.
shader_type spatial;
render_mode skip_vertex_transform, cull_disabled, depth_draw_opaque;

global uniform float anim_time;
uniform sampler2D albedo_atlas : source_color, filter_linear_mipmap, repeat_disable;
uniform sampler2D normal_atlas : filter_linear_mipmap, repeat_disable;
uniform sampler2D wind_pattern : repeat_enable, filter_linear;
uniform int frames = 16;
uniform int grid = 4;
uniform vec3 centre = vec3(0.0, 0.5, 0.0);   // a kép közepe a fa talppontjától, famagasság-egységben
uniform float frame_size = 2.0;              // a kép oldala famagasság-egységben
uniform float bend = 0.035;
uniform float flutter = 0.0025;
uniform vec2 wind_dir = vec2(0.9, 0.45);
uniform float gust_scale = 0.15;
uniform float gust_speed = 0.06;
uniform float alpha_cut = 0.3;
uniform bool paint_match = false;
uniform float mean_lum = 0.3;   // a sütött lomb átlagos világossága (lineáris), a .json-ból

varying flat float frame;
varying vec3 tint;
varying float phase;

void vertex() {
	tint = COLOR.rgb;
	vec3 fwd = -INV_VIEW_MATRIX[2].xyz;
	vec3 vd = normalize(inverse(mat3(MODEL_MATRIX)) * fwd);
	float phi = atan(-vd.x, -vd.z);
	float step_a = 6.2831853 / float(frames);
	frame = mod(round(phi / step_a) + float(frames), float(frames));
	float s = length(MODEL_MATRIX[1].xyz);
	vec3 origin = MODEL_MATRIX[3].xyz;
	vec3 c = (MODEL_MATRIX * vec4(centre, 1.0)).xyz;
	vec3 right = INV_VIEW_MATRIX[0].xyz;
	vec3 up = INV_VIEW_MATRIX[1].xyz;
	phase = origin.x * 3.1 + origin.z * 2.3;
	float gust = texture(wind_pattern, origin.xz * gust_scale - wind_dir * anim_time * gust_speed).r;
	float sway = gust * 1.2 + 0.25 * sin(anim_time * 1.3 + phase) + 0.08 * sin(anim_time * 3.1 + phase * 1.7);
	float h = clamp(VERTEX.y + 0.5, 0.0, 1.0);
	vec3 world = c + (right * VERTEX.x + up * VERTEX.y) * frame_size * s;
	world += vec3(wind_dir.x, 0.0, wind_dir.y) * bend * s * h * h * sway;
	VERTEX = (VIEW_MATRIX * vec4(world, 1.0)).xyz;
	NORMAL = vec3(0.0, 0.0, 1.0);
	TANGENT = vec3(1.0, 0.0, 0.0);
	BINORMAL = vec3(0.0, 1.0, 0.0);
}

void fragment() {
	vec2 cell = vec2(mod(frame, float(grid)), floor(frame / float(grid)));
	vec2 uv = UV;
	uv += flutter * vec2(sin(anim_time * 7.0 + phase + UV.y * 40.0), cos(anim_time * 6.3 + phase + UV.x * 40.0));
	uv = clamp(uv, vec2(0.002), vec2(0.998));
	vec2 auv = (cell + uv) / float(grid);
	vec4 a = texture(albedo_atlas, auv);
	// paint_match: a szín a festményé a fa helyén (tint), az impostorból csak a világosság-részlet jön.
	float l = dot(a.rgb, vec3(0.3, 0.59, 0.11));
	ALBEDO = paint_match ? tint * mix(1.0, clamp(l / max(mean_lum, 0.01), 0.0, 1.6), 0.6) : a.rgb * tint;
	ALPHA = a.a;
	ALPHA_SCISSOR_THRESHOLD = alpha_cut;
	ALPHA_ANTIALIASING_EDGE = 0.2;
	NORMAL = normalize(texture(normal_atlas, auv).rgb * 2.0 - 1.0);
	ROUGHNESS = 1.0;
	SPECULAR = 0.0;
}
