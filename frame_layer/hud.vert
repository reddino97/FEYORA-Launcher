#version 450
/* Un rettangolo, dato in coordinate dello schermo (-1..1) e della texture. */
layout(push_constant) uniform Push { vec4 place; vec2 part; float opacity; uint linear; } push;
layout(location = 0) out vec2 point;
void main() {
    vec2 corner = vec2(gl_VertexIndex & 1, gl_VertexIndex >> 1);
    point = corner * push.part;
    gl_Position = vec4(mix(push.place.xy, push.place.zw, corner), 0.0, 1.0);
}
