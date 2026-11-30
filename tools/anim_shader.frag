precision highp float;
uniform sampler2D u_tex, u_mask, u_height;
uniform float u_t, u_water, u_wind, u_cloud, u_showmask, u_relief, u_sun;
varying vec2 v_uv;
float hash(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 p){
  vec2 i = floor(p), f = fract(p); f = f*f*(3.0-2.0*f);
  return mix(mix(hash(i), hash(i+vec2(1,0)), f.x), mix(hash(i+vec2(0,1)), hash(i+vec2(1,1)), f.x), f.y);
}
float fbm(vec2 p){ float a=0.5, s=0.0; for(int i=0;i<5;i++){ s+=a*noise(p); p*=2.03; a*=0.5; } return s; }
void main(){
  vec2 uv = v_uv;
  vec4 m = texture2D(u_mask, uv);
  float w = m.r, f = m.g;
  vec2 wd = vec2(fbm(uv*22.0 + vec2(u_t*0.35, u_t*0.12)),
                 fbm(uv*22.0 + vec2(-u_t*0.25, u_t*0.30) + 7.3)) - 0.5;
  float gust = 0.6 + 0.4*sin(u_t*0.7 + uv.x*3.0);
  vec2 fd = vec2(sin(u_t*1.7 + uv.y*55.0 + fbm(uv*9.0)*6.0),
                 cos(u_t*1.3 + uv.x*48.0)) * 0.0012 * gust;
  vec2 suv = uv + wd*0.007*w*u_water + fd*f*u_wind;
  vec4 c = texture2D(u_tex, suv);
  float a = texture2D(u_tex, uv).a;
  float sh = pow(max(0.0, fbm(uv*48.0 + vec2(u_t*0.8, -u_t*0.5)) - 0.55) * 2.4, 3.0);
  c.rgb += w * u_water * sh * vec3(0.55, 0.65, 0.75);
  c.rgb += w * u_water * 0.04 * sin(u_t*1.5 + fbm(uv*12.0)*8.0);
  // Domborzat: a 0.5-ös (közepes szürke) magasság sík, ott nincs hatása.
  float hc = texture2D(u_height, uv).r, e = 3.0/1024.0;
  float hx = texture2D(u_height, uv+vec2(e,0.0)).r - texture2D(u_height, uv-vec2(e,0.0)).r;
  float hy = texture2D(u_height, uv+vec2(0.0,e)).r - texture2D(u_height, uv-vec2(0.0,e)).r;
  vec3 n = normalize(vec3(-hx*14.0, -hy*14.0, 1.0));
  vec3 L = normalize(vec3(cos(u_sun)*0.75, sin(u_sun)*0.75, 0.66));
  float shade = clamp(dot(n, L) / L.z, 0.4, 1.5);
  c.rgb *= mix(1.0, shade, u_relief) * (1.0 + (hc-0.5)*0.3*u_relief);
  float cl = smoothstep(0.48, 0.78, fbm(uv*2.2 + vec2(u_t*0.025, u_t*0.010)));
  c.rgb *= 1.0 - cl*0.30*u_cloud;
  if (u_showmask > 0.5) c.rgb = mix(c.rgb*0.35, vec3(0.1,0.4,1.0), w) + vec3(0.0,0.8,0.1)*f;
  vec3 bg = vec3(22.0, 21.0, 15.0)/255.0;
  gl_FragColor = vec4(mix(bg, c.rgb, a), 1.0);
}
