#version 450
/* I colori di Cairo sono gia' moltiplicati per l'alfa. Se la scheda mescola in luce lineare
 * (formati sRGB) si corregge anche l'alfa, o il vetro del pannello risulterebbe troppo chiaro. */
layout(push_constant) uniform Push { vec4 place; vec2 part; float opacity; uint linear; } push;
layout(set = 0, binding = 0) uniform sampler2D hud;
layout(location = 0) in vec2 point;
layout(location = 0) out vec4 color;
vec3 light(vec3 value) {
    return mix(value / 12.92, pow((value + 0.055) / 1.055, vec3(2.4)), step(0.04045, value));
}
void main() {
    color = texture(hud, point) * push.opacity;
    if (push.linear != 0u)
        color = vec4(light(color.rgb), 1.0 - light(vec3(1.0 - color.a)).r);
}
