/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

/**
 * Shared class strings for this feature's controls.
 *
 * Not a component library -- just the two decisions that were being made per element and
 * getting made differently, or not at all.
 */

/**
 * A visible keyboard focus indicator.
 *
 * The feature shipped with none: no `focus-visible`, `focus:`, `ring-*` or `outline-*`
 * anywhere in it, so every control fell back to the UA ring, which on a 24px saturated
 * wallchart cell is effectively invisible. `propel`'s button sets `focus-visible:outline-none`
 * and leans on a background change, which does not survive a coloured cell either.
 *
 * `ring-accent-strong` is a real token (unlike the `bg-accent-strong` this feature used to
 * name), and the offset keeps the ring legible against a filled bar rather than blending
 * into it.
 */
export const FOCUS_RING =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-strong focus-visible:ring-offset-1";

/**
 * Core hours, drawn so the distinction survives greyscale and colour-blindness.
 *
 * Working and core were two tints of one hue, 20px tall, with no legend -- which is to say
 * the feature's central idea was encoded as *slightly darker*. The stripe is the redundant
 * channel: `repeating-linear-gradient` over the fill, so the meaning is carried by texture
 * as well as by value. Inline rather than a utility because Tailwind has no repeating
 * gradient primitive and inventing a class name is what started all this.
 */
export const CORE_HATCH = {
  backgroundImage:
    "repeating-linear-gradient(45deg, transparent, transparent 3px, rgb(255 255 255 / 0.45) 3px, rgb(255 255 255 / 0.45) 5px)",
} as const;
