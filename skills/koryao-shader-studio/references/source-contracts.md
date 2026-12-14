# Pinned source and rendering contracts

Source: `gokayfem/glsl-studies`, commit `fbd8580b87b6b29578f3a4a0f9249128a7de64c9`, tree `c5659d514e4fe6a58d08ec1116bc4d35821884b5`.

The catalogue contains 653 numbered studies plus 347 showcase works. There are 1123 GLSL files in the full original repository because helpers and supporting passes are also files. Do not count the JFA Buffer A support file as another main work.

## Source access

Every source read is limited to the pinned file manifest and checked against its original Git blob SHA and byte length. An explicit local checkout must contain that snapshot; mismatches fail without silently downloading a substitute. Online cache misses fetch only public source files from the user's backup at the pinned commit.

The original [tools/studies.py](https://github.com/gokayfem/glsl-studies/blob/fbd8580b87b6b29578f3a4a0f9249128a7de64c9/tools/studies.py) supplies the numbered collection's reference assembly semantics. Its catalogue covers the 653 numbered entries, not all 347 showcases, and expects the complete repository. Do not call it against a sparse source cache.

## Numbered studies

556 standalone entries use their original `collection/lib/NN_*.glsl`; 97 hosted entries use original `collection/animated/NN_*.glsl` for direct playback. All 653 playable files already contain GLSL ES 3.00, `main` and no unresolved includes. Do not prepend common or wind helpers to a playable file.

Hosted library exports follow explicit audited recipes: literal wrapper text, original module reads and deterministic joins. The assembled bytes have a recorded SHA-256. Recipes preserve sculpt facet helpers, fibre layering, clay flags, TOOL_STUDY selections, volume variants and interface transport. Some library outputs are modules without `main`; use the playable `main.frag` for a default preview.

The actual uniform types vary: float, integer, unsigned integer, boolean, vectors and samplers. Reflect the active GPU uniforms rather than guessing from names. Fibre camera/light defaults come from the collection README. Negative `uBgColor` values may be a sentinel, not a malformed color. Mechanical/02 lacks the camera/light mode controls used by some other studies.

### Interface materials

`interfaces/01` through `/10` support camera-only rendering with `uHasReceiver=false`. A complete sampler is still bound. This is useful for inspecting the material but does not reproduce the accumulated receiver caustics.

The receiver path needs a 256×256 RGBA16F target, `EXT_color_buffer_float`, linear filtering with clamp, additive ONE/ONE blending, grid 384, map size 256, and 384² point primitives before the camera pass. Implement and test that path explicitly if required; do not simply enable `uHasReceiver` with an empty texture.

## Showcases

Most showcase wrappers expose Shadertoy-like inputs (`iResolution` is vec3; `iTime`, `iMouse`, channel samplers and channel resolutions may be present). Bind complete textures for active samplers and report their actual dimensions. The default viewer binds 1×1 zero RGBA8 inputs. Original paths with procedural fallbacks can run that way; a modified shader may need real textures.

331 showcase files contain `@render time=` hints. The catalogue records these as initial hero times. They are not a claim of a universal three-second loop. Showcase animation time advances continuously.

The 13 files under `showcases/multipass` are upstream flattened/analytic single-pass adaptations. The folder name does not make them multi-pass executables, and their single-pass versions must not be described as their original historical simulations.

### Explicit exceptions

| Entry | Required handling |
|---|---|
| `showcases/sdf2d/fn-121-jfaStep2D` | True ping-pong input. Export also includes `fn-121-jfaStep2D-buffer-a.glsl`. Use two 256×256 nearest RGBA32F buffers: frame 0 seeds, frames 1–7 propagate; preserve alpha. The Image pass performs the final jump 1. Default viewer refuses it. |
| `showcases/foliage/fn-226-foliageSampleContact` | Original procedural `texelFetch` override is undefined before the actual reads. Needs an unprovided 64×64 signed RGB contact field, origin (-32,-32), cell size .065. Default viewer refuses to fabricate this input. |
| Salt-marsh example | Small channel resolution selects the supplied analytic fallback. A 1×1 input must not be advertised as canvas-sized. |
| fn100 atlas | Uses baked atlas only at 1024×1536; other sizes follow its original fallback. |
| fn265 | Uses texture data only at 16×13; other sizes use embedded data. |
| fn263 / fn264 | Original procedural `texelFetch` overrides remain active at the real call sites. Preserve their scopes. |
| Lensed disk | `DISK_PASS=0` is the default standalone path. Changing a define does not build a complete cached-transfer pipeline. |

Read the exact candidate with `inspect --include-source` before adapting one of these cases. All upstream notices and attribution remain part of the export.
