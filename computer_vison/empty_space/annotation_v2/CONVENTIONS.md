# Empty-space annotation — v2 rule, working conventions

Source of truth: `empty_space_annotation_rule (1).pdf` (règle d'annotation finale v2).
This file only records how the ambiguous cases were decided, so every image is judged the same way.

## Per-image decision
- `pos`   — at least one zone meets all 5 conditions; one tight polygon per contiguous void.
- `neg`   — reviewable shelf image with no qualifying void (exported as an empty label file = Roboflow "Null").
- `exclude` — removed from the dataset (reason recorded): depth not verifiable, blur, occlusion
  (customer / cart), illegible void shape, stock-photo watermark, or out-of-domain scene.

## Clarifications of the 5 conditions
1. **Back visible** — the back panel / wall must be visible over the whole drawn depth. A dark area that
   could be either back panel or deep shadow between products is *not* enough → do not annotate (or exclude
   the image if that area decides the image).
2. **Deep stocking** — any product of the same column visible deeper in the slot = full. Headroom *above*
   products standing in that column is not a missing product (the column is occupied) → not annotated.
3. **Width** — the void must be at least as wide as one neighbouring product of that row. Gaps between two
   facings narrower than a product, and the front strip of shelf floor/lip in front of products, are never
   annotated.
4. **No product inside** — polygon edges stop at product edges; fallen / lying / partially visible products
   split the void into separate polygons or shrink it.
5. **No structure** — the polygon excludes price rails / labels, shelf lips, uprights, dividers, wire
   baskets' front, floor, aisle, and promotional cardboard.

## Geometry
- Polygons are produced by SAM2.1 (box + point prompts) clipped to the reviewer's box, then checked
  visually on the overlay. A box rectangle is used only when SAM fails and the void itself is rectangular.
- Total rupture of a level: whole visible level annotated, price rail and uprights excluded.

## Out-of-domain
- Shopping carts, warehouse pallets, boxes on the floor, serve-over deli / cheese counters (no back panel,
  products laid flat), fridges seen closed with heavy glare → `exclude`.
- Refrigerated / wire-basket / peg-hook displays are in-domain; the same 5 conditions apply.

## Split hygiene
- Near-duplicate images (same source photo, different Roboflow export hash) are kept in one split only;
  the duplicate copy is dropped from val/test to avoid train↔eval leakage.
- Applied: 52 val/test images (32 valid, 20 test) were flipped / rotated / colour-shifted copies of a train
  photo (same Roboflow base name, checked visually) or an identical adjacent frame. They are flagged
  `drop: true` in `decisions.jsonl`. `test/001` and `test/089` share a train filename but are different
  photos, so they are kept.

## Void extent
- Horizontally: from product edge to product edge (or upright / side wall).
- Vertically: from the shelf floor (behind the price rail) up to the top of the neighbouring products of
  that row; headroom above that line is not part of the void (it is never a placement slot on its own).
