/* Fűcsomók MultiMesh-példányokon, szélben.
A szélmodell a SimpleGrassTextured grass.gdshaderinc fájljából származik, átírva:
anim_time (szüneteltethető) a TIME helyett, példányonkénti origó (MODEL_MATRIX[3]), a kitérés a csomó
magasságával arányos, felfelé néző normál a saját light() helyett, interaktív mód nélkül.

Original: grass.gdshaderinc, part of SimpleGrassTextured
Copyright (c) 2023 IcterusGames

Permission is hereby granted, free of charge, to any person obtaining
a copy of this software and associated documentation files (the
"Software"), to deal in the Software without restriction, including
without limitation the rights to use, copy, modify, merge, publish,
distribute, sublicense, and/or sell copies of the Software, and to
permit persons to whom the Software is furnished to do so, subject to
the following conditions:

The above copyright notice and this permission notice shall be
included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.
IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY
CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT,
TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE
SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.*/
shader_type spatial;
render_mode blend_mix, depth_draw_opaque, cull_disabled;

global uniform float anim_time;
uniform sampler2D texture_albedo : source_color, filter_linear_mipmap, repeat_disable;
uniform sampler2D wind_pattern : repeat_enable, filter_linear;
uniform float alpha_scissor_threshold = 0.5;
uniform float grass_strength : hint_range(0.0, 1.0) = 0.45;
uniform float wind_strength = 0.3;
uniform float wind_turbulence = 1.0;
uniform vec2 wind_dir = vec2(0.9, 0.45);
uniform float gust_scale = 0.15;
uniform float gust_speed = 0.06;

varying vec3 tint;
void vertex() {
	tint = COLOR.rgb;
	vec3 origin = MODEL_MATRIX[3].xyz;
	float lev = pow(clamp(VERTEX.y, 0.0, 1.0), 1.7 + wind_strength);
	float rand = fract(dot(origin, origin * 10.0)) * 256.0;
	float text_wind = texture(wind_pattern, origin.xz * gust_scale - wind_dir * anim_time * gust_speed).r;
	float soft = 1.0 - grass_strength;
	vec3 off = vec3(0.0);
	off.x += text_wind * lev * wind_strength * wind_dir.x * soft;
	off.z += text_wind * lev * wind_strength * wind_dir.y * soft;
	off.x += sin(rand + anim_time * 0.8) * lev * (soft / 10.0);
	off.z += cos(rand + anim_time * 0.8) * lev * (soft / 10.0);
	float flick = sin(anim_time + rand) * 0.2 * soft * min(1.0, wind_turbulence);
	off.x += wind_dir.x * lev * (wind_strength * 0.3 + flick) * soft;
	off.z += wind_dir.y * lev * (wind_strength * 0.3 + flick) * soft;
	VERTEX += inverse(mat3(MODEL_MATRIX)) * off * length(MODEL_MATRIX[1].xyz);
	NORMAL = vec3(0.0, 1.0, 0.0);
}

void fragment() {
	vec4 t = texture(texture_albedo, UV);
	ALBEDO = tint * mix(0.72, 1.15, 1.0 - UV.y);
	ROUGHNESS = 1.0;
	SPECULAR = 0.0;
	ALPHA = t.a;
	ALPHA_SCISSOR_THRESHOLD = alpha_scissor_threshold;
}
