/**
 * Rosh Colors Module - Shared color mappings and utilities
 *
 * Provides consistent color handling across all Rosh targets.
 *
 * Usage:
 *   const hex = RoshColors.parse('red');        // 0xff0000
 *   const name = RoshColors.getName(0xff0000); // 'red'
 *   const isColor = RoshColors.isColorName('blue'); // true
 *
 * Version: 0.1.0
 */

const RoshColors = (function() {
  'use strict';

  // Name -> Hex mapping
  const COLOR_MAP = {
    red: 0xff0000,
    green: 0x00ff00,
    blue: 0x0000ff,
    yellow: 0xffff00,
    cyan: 0x00ffff,
    magenta: 0xff00ff,
    white: 0xffffff,
    black: 0x111111,  // Not pure black for visibility
    orange: 0xff8800,
    purple: 0x8800ff,
    pink: 0xff88ff,
    gray: 0x888888,
    grey: 0x888888,   // British spelling alias
    gold: 0xffd700,
    silver: 0xc0c0c0,
    brown: 0x8b4513,
    navy: 0x000080,
    teal: 0x008080,
    lime: 0x32cd32,
    coral: 0xff7f50,
    crimson: 0xdc143c,
    violet: 0xee82ee,
    indigo: 0x4b0082,
    maroon: 0x800000,
    olive: 0x808000,
    aqua: 0x00ffff,
    sapphire: 0x0f52ba,
    lavender: 0xb57edc,
    turquoise: 0x40e0d0,
    mustard: 0xffdb58,
    emerald: 0x50c878,
    // Unity and Unreal knew amber; every view now shares this one table (15-16 Nov).
    amber: 0xffbf00,
    fuchsia: 0xff00ff
  };

  // Hex -> Name mapping (for reverse lookup)
  const HEX_TO_COLOR = {
    0xff0000: 'red',
    0x00ff00: 'green',
    0x0000ff: 'blue',
    0xffff00: 'yellow',
    0x00ffff: 'cyan',
    0xff00ff: 'magenta',
    0xffffff: 'white',
    0x000000: 'black',
    0x111111: 'black',
    0xff8800: 'orange',
    0x8800ff: 'purple',
    0xff88ff: 'pink',
    0x888888: 'gray',
    0xffd700: 'gold',
    0xc0c0c0: 'silver',
    0x8b4513: 'brown',
    0x000080: 'navy',
    0x008080: 'teal',
    0x32cd32: 'lime',
    0xff7f50: 'coral',
    0xdc143c: 'crimson',
    0xee82ee: 'violet',
    0x4b0082: 'indigo',
    0x800000: 'maroon',
    0x808000: 'olive',
    0x0f52ba: 'sapphire',
    0xb57edc: 'lavender',
    0x40e0d0: 'turquoise',
    0xffdb58: 'mustard',
    0x50c878: 'emerald'
  };

  // Two-word colours. "Dark blue" is what people actually say — far more
  // often than "navy" — and until now the first word was read as part of the
  // object's name: "make the pond dark blue" became
  // `set pond_dark.color to blue`, which matched nothing and left the pond
  // cyan. Generated from the base colours rather than listed by hand so the
  // two never drift apart.
  //
  // Deliberately NOT added to HEX_TO_COLOR: getName() should still answer
  // "blue" for 0x0000ff rather than whichever qualified variant happens to
  // collide with it.
  const SHADE_QUALIFIERS = {
    dark: (hex) => mixHex(hex, 0x000000, 0.45),
    deep: (hex) => mixHex(hex, 0x000000, 0.45),
    light: (hex) => mixHex(hex, 0xffffff, 0.45),
    pale: (hex) => mixHex(hex, 0xffffff, 0.65),
    // "bright red" is red. Accepting the word and rendering the base colour
    // is honest; refusing the sentence over an intensifier is not.
    bright: (hex) => hex,
    vivid: (hex) => hex,
  };

  function mixHex(hex, target, t) {
    const r = (hex >> 16) & 0xff, g = (hex >> 8) & 0xff, b = hex & 0xff;
    const tr = (target >> 16) & 0xff, tg = (target >> 8) & 0xff, tb = target & 0xff;
    const mix = (a, c) => Math.max(0, Math.min(255, Math.round(a + (c - a) * t)));
    return (mix(r, tr) << 16) | (mix(g, tg) << 8) | mix(b, tb);
  }

  const BASE_COLOR_NAMES = Object.keys(COLOR_MAP);
  Object.keys(SHADE_QUALIFIERS).forEach(function(qualifier) {
    BASE_COLOR_NAMES.forEach(function(base) {
      const name = qualifier + base;
      if (COLOR_MAP[name] === undefined) {
        COLOR_MAP[name] = SHADE_QUALIFIERS[qualifier](COLOR_MAP[base]);
      }
    });
  });

  // All color names (for validation)
  const COLOR_NAMES = Object.keys(COLOR_MAP);

  /**
   * Parse a color string or number to hex
   * @param {string|number} str - Color name, hex string (#ff0000), or number
   * @returns {number|null} Hex color value or null if invalid
   */
  function parse(str) {
    if (typeof str === 'number') return str;
    if (!str) return null;
    const lower = str.toLowerCase().trim();
    if (COLOR_MAP[lower] !== undefined) return COLOR_MAP[lower];
    // `#zzzzzz` used to reach parseInt, come back NaN, and be handed on as a
    // colour — accepted, stored, and rendered as nothing in particular. A hex
    // literal is three, four, six or eight hex digits or it is not one.
    if (lower.startsWith('#')) {
      return /^#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})$/.test(lower)
        ? parseInt(lower.slice(1), 16) : null;
    }
    if (lower.startsWith('0x')) {
      return /^0x(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})$/.test(lower)
        ? parseInt(lower, 16) : null;
    }
    return null;
  }

  /**
   * Get color name from hex value
   * @param {number} hex - Hex color value
   * @returns {string|null} Color name or null if not a named color
   */
  function getName(hex) {
    return HEX_TO_COLOR[hex] || null;
  }

  /**
   * Check if a string is a valid color name
   * @param {string} str - String to check
   * @returns {boolean} True if valid color name
   */
  function isColorName(str) {
    if (!str) return false;
    return COLOR_MAP[str.toLowerCase()] !== undefined;
  }

  /**
   * Get hex string representation (#rrggbb)
   * @param {number} hex - Hex color value
   * @returns {string} Hex string with # prefix
   */
  function toHexString(hex) {
    return '#' + hex.toString(16).padStart(6, '0');
  }

  /**
   * Get all available color names
   * @returns {string[]} Array of color names
   */
  function getNames() {
    return COLOR_NAMES.slice();
  }

  /**
   * Are two values the same value? Numbers compare as numbers, colours
   * compare as colours, everything else compares case-insensitively.
   *
   * This lives here because three separate places had to learn it
   * independently — the press toggle, the `rule` property and `if` — and each
   * learned it only after the same bug was reported against it. A world stores
   * the rendered hex ("#ffdb58") while a person writes the name ("mustard"),
   * so a straight string compare says a mustard cube is not mustard: a
   * three-state light sits on red for ever, a conditional never fires, and
   * nothing reports an error, because as far as the code is concerned the
   * answer was simply no.
   *
   * @param {*} a
   * @param {*} b
   * @returns {boolean}
   */
  function sameValue(a, b) {
    const na = parseFloat(a);
    const nb = parseFloat(b);
    if (!isNaN(na) && !isNaN(nb)) return Math.abs(na - nb) < 1e-6;
    if (String(a).toLowerCase() === String(b).toLowerCase()) return true;
    const ca = parse(String(a));
    const cb = parse(String(b));
    return ca !== null && cb !== null && ca === cb;
  }

  // Public API
  return {
    parse: parse,
    sameValue: sameValue,
    getName: getName,
    isColorName: isColorName,
    toHexString: toHexString,
    getNames: getNames,
    // Direct access to maps (for adapters that need them)
    COLOR_MAP: COLOR_MAP,
    HEX_TO_COLOR: HEX_TO_COLOR
  };
})();

// Export for module systems
if (typeof module !== 'undefined' && module.exports) {
  module.exports = RoshColors;
}
