#!/usr/bin/env python3
from pathlib import Path
import sys

if len(sys.argv) != 2:
    raise SystemExit('usage: apply-android-gl4es-core-inline.py <openmw-source-dir>')

root = Path(sys.argv[1])
vertex = root / 'files' / 'shaders' / 'lib' / 'core' / 'vertex.h.glsl'
fragment = root / 'files' / 'shaders' / 'lib' / 'core' / 'fragment.h.glsl'
util = root / 'files' / 'shaders' / 'lib' / 'light' / 'util.glsl'
bindings_legacy = root / 'files' / 'shaders' / 'lib' / 'light' / 'bindings-legacy.glsl'
bindings_clustered = root / 'files' / 'shaders' / 'lib' / 'light' / 'bindings.glsl'
struct_light = root / 'files' / 'shaders' / 'lib' / 'light' / 'struct.glsl'
fog = root / 'files' / 'shaders' / 'compatibility' / 'fog.glsl'
MARKER = 'OPENMW_ANDROID_051_GL4ES_CORE_INLINE'

for path in (vertex, fragment, util, bindings_legacy, bindings_clustered, struct_light, fog):
    if not path.is_file():
        raise SystemExit(f'missing expected OpenMW 0.52 shader file: {path}')

# 0.52 added a clustered-lighting path (@lightingMethodClustered) and moved
# lighting into @link'd helper objects. The GL4ES/GLES2 path is always the
# legacy method, so inline the non-multiview core helpers AND the legacy
# lighting implementations, and drop every @link directive (helper-only shader
# objects have no main() and are rejected by the tested Adreno GLES compiler).
#
# IMPORTANT: the consuming shaders (objects.vert/frag, ...) already declare
# screenRes/near and fog.glsl declares sun. The inline must NOT re-declare
# those, or the repeated include of fragment.h.glsl (once directly, once via
# fog.glsl under @skyBlending) trips GLES2's strict redefinition checks.

vertex_pristine = '''@link "lib/core/vertex.glsl" if !@useOVR_multiview
@link "lib/core/vertex_multiview.glsl" if @useOVR_multiview
@link "lib/core/lighting_vertex.glsl" if @lightingMethodClustered
@link "lib/core/lighting_vertex_legacy.glsl" if !@lightingMethodClustered

#include "lib/material/struct.glsl"

vec4 modelToClip(vec4 pos);
vec4 modelToView(vec4 pos);
vec4 viewToClip(vec4 pos);
vec2 clipToScreen(vec4 pos);
void directionalLighting(vec3 viewDir, vec3 viewNormal, float shininess, out vec3 diffuseLight, out vec3 ambientLight, out vec3 specularLight);
void pointLighting(vec2 screenCoord, vec3 viewDir, vec3 viewPos, vec3 viewNormal, float shininess, out vec3 diffuseLight, out vec3 ambientLight, out vec3 specularLight);
Material getMaterial();
'''
vertex_android = '''// OPENMW_ANDROID_051_GL4ES_CORE_INLINE
// GL4ES/GLES2 compatibility: keep helper implementations in the consuming
// shader instead of linking a helper-only shader object without main().

#include "lib/material/struct.glsl"

#ifndef OPENMW_SCREENRES_DECLARED
#define OPENMW_SCREENRES_DECLARED
uniform vec2 screenRes;
#endif
uniform mat4 projectionMatrix;
uniform Material material;

vec4 modelToView(vec4 pos)
{
    return gl_ModelViewMatrix * pos;
}

vec4 modelToClip(vec4 pos)
{
    return projectionMatrix * modelToView(pos);
}

vec4 viewToClip(vec4 pos)
{
    return projectionMatrix * pos;
}

vec2 clipToScreen(vec4 pos)
{
    return ((pos.xy / pos.w) * 0.5 + 0.5) * screenRes;
}

Material getMaterial()
{
    return material;
}

// Legacy lighting (inlined from lighting_vertex_legacy.glsl).
#include "lib/light/bindings-legacy.glsl"
#include "lib/light/util.glsl"

uniform float near;
uniform vec3 gridSize;

void directionalLighting(vec3 viewDir, vec3 viewNormal, float shininess, out vec3 diffuseLight, out vec3 ambientLight, out vec3 specularLight)
{
    diffuseLight = vec3(0.0);
    ambientLight = vec3(0.0);
    specularLight = vec3(0.0);

    calcDirectionalLighting(sun, viewDir, viewNormal, shininess, diffuseLight, ambientLight, specularLight);
}

void pointLighting(vec2 screenCoord, vec3 viewDir, vec3 viewPos, vec3 viewNormal, float shininess, out vec3 diffuseLight, out vec3 ambientLight, out vec3 specularLight)
{
    diffuseLight = vec3(0.0);
    ambientLight = vec3(0.0);
    specularLight = vec3(0.0);

#if @simpleLighting || (@particle && !@particlePointLighting)
    return;
#endif

    for (int i = 0; i < PointLightCount; ++i) {
        PointLight light = PointLight(
            vec4(lcalcPosition(i), 1.0),
            vec4(lcalcDiffuse(i), 0.0),
            vec4(lcalcAmbient(i), 0.0),
            lcalcSpecular(i),
            lcalcConstantAttenuation(i),
            lcalcLinearAttenuation(i),
            lcalcQuadraticAttenuation(i),
            lcalcRadius(i)
        );

        calcPointLighting(light, viewDir, viewPos, viewNormal, shininess, diffuseLight, ambientLight, specularLight);
    }
}
'''

fragment_pristine = '''#ifndef OPENMW_FRAGMENT_H_GLSL
#define OPENMW_FRAGMENT_H_GLSL

@link "lib/core/fragment.glsl" if !@useOVR_multiview
@link "lib/core/fragment_multiview.glsl" if @useOVR_multiview
@link "lib/core/lighting_fragment.glsl" if @lightingMethodClustered
@link "lib/core/lighting_fragment_legacy.glsl" if !@lightingMethodClustered

#include "lib/material/struct.glsl"

vec4 sampleReflectionMap(vec2 uv);
vec4 samplerLastShader(vec2 uv);

#if @skyBlending
vec3 sampleSkyColor(vec2 uv);
#endif

vec4 sampleOpaqueDepthTex(vec2 uv);
vec4 sampleOpaqueColorTex(vec2 uv);

void doLighting(vec2 screenCoord, vec3 viewPos, vec3 viewNormal, float shininess, float shadowing, out vec3 diffuseLight, out vec3 ambientLight, out vec3 specularLight);

vec3 doSpecularLighting(vec2 screenCoord, vec3 viewPos, vec3 viewNormal);

Material getMaterial();

#endif  // OPENMW_FRAGMENT_H_GLSL
'''
fragment_android = '''#ifndef OPENMW_FRAGMENT_H_GLSL
#define OPENMW_FRAGMENT_H_GLSL

// OPENMW_ANDROID_051_GL4ES_CORE_INLINE
// GL4ES/GLES2 compatibility: inline the helper implementations. The stock
// OpenMW 0.52 helper-link path creates helper-only shader objects which the
// tested Adreno GLES compiler rejects because they contain no main().

#include "lib/material/struct.glsl"

uniform sampler2D reflectionMap;

vec4 sampleReflectionMap(vec2 uv)
{
    return texture2D(reflectionMap, uv);
}

uniform sampler2D lastShader;

vec4 samplerLastShader(vec2 uv)
{
    return texture2D(lastShader, uv);
}

#if @skyBlending
uniform sampler2D sky;

vec3 sampleSkyColor(vec2 uv)
{
    return texture2D(sky, uv).xyz;
}
#endif

uniform sampler2D opaqueDepthTex;
uniform sampler2D opaqueColorTex;

vec4 sampleOpaqueDepthTex(vec2 uv)
{
    return texture2D(opaqueDepthTex, uv);
}

vec4 sampleOpaqueColorTex(vec2 uv)
{
    return texture2D(opaqueColorTex, uv);
}

uniform Material material;

Material getMaterial()
{
    return material;
}

// Legacy lighting (inlined from lighting_fragment_legacy.glsl).
#include "lib/light/bindings-legacy.glsl"
#include "lib/light/util.glsl"

uniform vec3 gridSize;

void doLighting(vec2 screenCoord, vec3 viewPos, vec3 viewNormal, float shininess, float shadowing, out vec3 diffuseLight, out vec3 ambientLight, out vec3 specularLight) {
    vec3 viewDir = normalize(viewPos);
    shininess = max(shininess, 1e-4);

    diffuseLight = vec3(0.0);
    ambientLight = vec3(0.0);
    specularLight = vec3(0.0);

    calcDirectionalLighting(sun, viewDir, viewNormal, shininess, diffuseLight, ambientLight, specularLight);

    diffuseLight *= shadowing;
    specularLight *= shadowing;

    for (int i = 0; i < PointLightCount; ++i) {
        PointLight light = PointLight(
            vec4(lcalcPosition(i), 1.0),
            vec4(lcalcDiffuse(i), 0.0),
            vec4(lcalcAmbient(i), 0.0),
            lcalcSpecular(i),
            lcalcConstantAttenuation(i),
            lcalcLinearAttenuation(i),
            lcalcQuadraticAttenuation(i),
            lcalcRadius(i)
        );

        calcPointLighting(light, viewDir, viewPos, viewNormal, shininess, diffuseLight, ambientLight, specularLight);
    }
}

vec3 doSpecularLighting(vec2 screenCoord, vec3 viewPos, vec3 viewNormal) { return vec3(0.0); }

#endif  // OPENMW_FRAGMENT_H_GLSL
'''


def apply_exact(path: Path, pristine: str, android: str) -> None:
    text = path.read_text(encoding='utf-8').replace('\r\n', '\n')
    if MARKER in text:
        if text != android:
            raise SystemExit(f'{path}: Patch-3 marker exists but file differs from expected Android form')
        print(f'{path.relative_to(root)}: GL4ES core inlining already applied')
        return
    if text != pristine:
        raise SystemExit(f'{path}: source does not match exact OpenMW 0.52 core header')
    path.write_text(android, encoding='utf-8', newline='\n')
    print(f'{path.relative_to(root)}: applied GL4ES core helper inlining')


apply_exact(vertex, vertex_pristine, vertex_android)
apply_exact(fragment, fragment_pristine, fragment_android)


# --- Fix a GLES2-incompatible expression in util.glsl. ---
# getClusterTileIndex() computes `log(...) * int(gridSize.z)`; desktop GLSL
# 1.20 tolerates the implicit float*int, GLES2 (via gl4es) rejects it. The
# int() cast is spurious -- gridSize.z is already a float.
util_text = util.read_text(encoding='utf-8').replace('\r\n', '\n')
util_old = 'int zTile = int((log(abs(viewSpaceZ) / near) * int(gridSize.z)) / log(clusterFar / near));'
util_new = 'int zTile = int((log(abs(viewSpaceZ) / near) * gridSize.z) / log(clusterFar / near));'
if util_text.count(util_old) == 1:
    util.write_text(util_text.replace(util_old, util_new, 1), encoding='utf-8', newline='\n')
    print(f'{util.relative_to(root)}: fixed float*int in getClusterTileIndex')
elif util_new in util_text:
    print(f'{util.relative_to(root)}: getClusterTileIndex already fixed')
else:
    raise SystemExit(f'{util}: getClusterTileIndex expression not found')


# --- Declare the DirectionalLight sun uniform once, in struct.glsl (inside the
# LIB_LIGHT_STRUCT include guard, which the Adreno GLES2 compiler handles
# correctly), instead of separately in bindings-legacy.glsl AND
# compatibility/fog.glsl. The inlined lighting and the fog would otherwise both
# declare sun in the same shader object; #ifndef guards around just the sun
# proved unreliable on gl4es, so consolidate it into the shared struct header.
sun_decl = 'uniform DirectionalLight sun;\n'
t = struct_light.read_text(encoding='utf-8').replace('\r\n', '\n')
if sun_decl not in t:
    marker = '};\n\n#endif\n'
    if t.count(marker) != 1:
        raise SystemExit(f'{struct_light}: expected exactly one `}};\\n\\n#endif`')
    t = t.replace(marker, '};\n\n' + sun_decl + '\n#endif\n', 1)
    struct_light.write_text(t, encoding='utf-8', newline='\n')
    print(f'{struct_light.relative_to(root)}: declared sun uniform')
else:
    print(f'{struct_light.relative_to(root)}: sun uniform already declared')

for path in (bindings_legacy, bindings_clustered, fog):
    t = path.read_text(encoding='utf-8').replace('\r\n', '\n')
    if sun_decl in t:
        t = t.replace(sun_decl, '', 1)
        path.write_text(t, encoding='utf-8', newline='\n')
        print(f'{path.relative_to(root)}: removed duplicate sun uniform')


# --- Guard screenRes/near, which the consuming shaders declare *after* the
# vertex/fragment header include. The inlined clipToScreen() (vertex) uses
# screenRes before objects.vert's own declaration, so the inline declares it
# under a shared guard and every consuming declaration is wrapped in the same
# guard to avoid a redefinition. ---
for decl, macro in (('uniform vec2 screenRes;', 'OPENMW_SCREENRES_DECLARED'),
                    ('uniform float near;', 'OPENMW_NEAR_DECLARED')):
    for path in sorted((root / 'files' / 'shaders').rglob('*')):
        if not path.is_file():
            continue
        t = path.read_text(encoding='utf-8').replace('\r\n', '\n')
        if macro in t:
            continue  # already guarded
        old = decl + '\n'
        if old not in t:
            continue
        guard = f'#ifndef {macro}\n#define {macro}\n{decl}\n#endif\n'
        # replace only the first occurrence; a file may declare it once
        t = t.replace(old, guard, 1)
        path.write_text(t, encoding='utf-8', newline='\n')
        print(f'{path.relative_to(root)}: guarded {decl.strip()}')


for path in (vertex, fragment):
    body = path.read_text(encoding='utf-8')
    if MARKER not in body or '@link "lib/core/' in body:
        raise SystemExit(f'{path}: GL4ES core-inline verification failed')

print('OpenMW 0.52 Android GL4ES core shader inlining: READY')
