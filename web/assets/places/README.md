# Place illustrations

Stand-in "photos" for the demo places. One file per place: `web/assets/places/<place_id>.svg`,
referenced from the seed as `photo_url = "/assets/places/<place_id>.svg"`. The API returns
`photo_url = null` for locked hidden gems, so the UI never assumes an image exists.

Add new ones in the same style so the set looks like one series.

## Style

- **Flat, layered "travel poster".** One sky/background gradient, then 2-4 depth layers
  (far hills or walls, mid-ground, foreground), and **one clear motif** that says which place
  it is: turtle stones in a misty river, a torii tunnel thinning into bamboo, a lantern-lit
  stone lane, a soup-curry bowl seen from above.
- **Vary the composition.** Mix wide landscapes, one-point perspective lanes, close-ups
  (food from above or from the side) and interiors looking out. Don't reuse a layout
  from the same area.
- **Mood through time of day and season.** Misty dawn, midday, golden afternoon, dusk,
  night. Pick what the place's description recommends ("come before 7 a.m.", "at dusk",
  "after the rain").
- **Never:** text, letters, numbers, logos, brand look-alikes, or faces. Silhouettes of
  people and animals are fine; stone statues and fox masks may get two-dash closed eyes at
  most. Signs, posters, noren and menu boards get abstract squiggles, blank tags or
  pictograms only (e.g. a bath bowl with steam lines instead of a character).
- Depth comes from overlapping shapes and lighter, hazier far layers. Use translucent
  shapes (`opacity` .2-.6) for mist, light shafts, glows and reflections. No outlines
  around big shapes. Thin strokes are only for details (ribs, lattice, ripples, wires).

## Palette

Warm, slightly desaturated and paper-like, to sit next to `web/css/tokens.css`
(`--bg #fbf8f3`, `--surface-2 #f6f1e9`). Avoid pure white, pure black and saturated primaries.

| Use | Colors |
| --- | --- |
| Paper / light ground | `#f5e6d3` `#efe2ca` `#e6ddcc` `#e3d7c1` |
| Dawn and day skies | `#e2d0c7` `#d5dfe1` `#c9dbe0` `#cfe0e3` |
| Dusk skies | `#a996b0` `#8f7aa0` `#e79e7d` `#f6d6a6` `#f7d09a` |
| Night skies | `#202b44` `#262c45` `#3f4a6c` `#46507a` |
| Water | `#d3d9d0` `#8aa39e` `#a9c3c4` `#86a8ae` (night: `#2f3b5c`) |
| Foliage | `#9fb487` `#8fa47a` `#7d8c79` `#6f8a5a` `#5e7454` `#4f5d47` |
| Wood | `#c99a6b` `#a07c5c` `#8a6446` `#6b4a35` `#4a3a33` |
| Stone / tiles | `#b8ae9f` `#a39e95` `#8a877f` `#6f7a86` `#4e4846` |
| Vermilion (torii, lanterns) | `#c8664a` `#c8553a` `#c9553b` |
| Accents | ochre `#d4a253`, teal `#6f9a91`, indigo `#4f6380` / `#3f5670`, plum `#a3445a`, sakura `#f2c4c0` `#e8a6ab` |
| Lamp light / glows | `#f6cf8a` `#f6c27a` `#f3dcb0` `#fbe5c2` |
| Silhouettes | `#2d2431` `#3e444a` `#4a413a` (pick one that suits the scene's light) |

## Technical rules

- `viewBox="0 0 640 400"` (16:10), `xmlns="http://www.w3.org/2000/svg"`, no `width`/`height`.
- Plain SVG only: no `<script>`, `<text>`, fonts, `<image>`, external references or filters.
  Gradients (`linearGradient` / `radialGradient`) and `<use href="#id">` for repeated motifs are fine.
- Keep each file under about 8 KB. Round coordinates to at most one decimal, and merge
  many same-colored shapes into one `<path>`.
- UTF-8, LF line endings, and the file must parse as XML.
- The UI crops these with `object-fit: cover` to 16:10 heroes and 64 px square thumbnails,
  so keep the motif inside the central square area (about x 120-520).
