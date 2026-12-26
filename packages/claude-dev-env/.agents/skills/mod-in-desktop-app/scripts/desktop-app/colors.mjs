/** What the desktop app's light theme draws for each color name, read from swatches in releases 6.28899.6, 18.19841.1 and 19.56994.1. */
const THEME = {
    text: '#161616', inactive: '#616161', subtle: '#616161', promptBorder: '#c4c4c4', userMessageBackground: '#f3f3f3',
    success: '#006c10', planMode: '#006c10', error: '#a42528', warning: '#895902', claude: '#ba5b3c', suggestion: '#1757ac', permission: '#1757ac', remember: '#1757ac',
    autoAccept: '#5437b8', merged: '#8e6bd9', diffAdded: '#1e9e3c', diffRemoved: '#cd2054', rate_limit_fill: '#257de0', claudeShimmer: '#d97757',
};
const COUNTED_PROPS = { Box: ['backgroundColor'], Text: ['color', 'dimColor'], Button: ['dimColor'], engine: [] };
const LOOK_PROPS = /color$|^(borderStyle|inverse|italic|strikethrough|underline|variant)$/i;
const EMOJI = /\p{Emoji_Presentation}|\p{Extended_Pictographic}\uFE0F/u;
const UNCOUNTED_WORD = /^[:;]$|^(?=.*[\p{L}\p{N}]).*(?:\p{Emoji_Presentation}|\uFE0F)/u;
const EMOJI_MARK = 'emoji';
const UNNAMED = 'a color of no name';
const BAND = 243;
const SAME_COLOR = 12;
const SAME_EDGE = 20;
const SAME_BLEND = 4;
const LEAST_EMOJI_SHARE = 0.05;
const HUED = 12;
const LEAST_HUED_INK = 40;
const LEAST_GRAY_INK = 70;
const SMALLEST_MARK = 8;
const SMALLEST_BAR = 8;
const LETTER_GAP = 7;
const DARK_TEXT_MIN_INK = 180;

const isWritten = node => typeof node === 'string' || typeof node === 'number';
const inkOf = rgb => BAND - Math.min(...rgb);
const chromaOf = rgb => Math.max(...rgb) - Math.min(...rgb);
const isNear = (one, other, most = SAME_COLOR) => one.every((channel, offset) => Math.abs(channel - other[offset]) <= most);

function rgbOf(color) {
    const digits = (color.startsWith('#') ? color : THEME[color] ?? '').slice(1);
    const wide = digits.length < 6 ? [...digits].map(digit => digit + digit).join('') : digits;
    const [red, green, blue, alpha = 255] = (wide.match(/../g) ?? []).map(pair => Number.parseInt(pair, 16));
    return blue === undefined ? undefined : [red, green, blue].map(channel => Math.round(BAND + ((channel - BAND) * alpha) / 255));
}

const PALETTE = Object.keys(THEME).map(name => ({ name, rgb: rgbOf(name) })).filter(({ rgb }) => inkOf(rgb) > SAME_COLOR);
const nameOf = rgb => PALETTE.find(known => isNear(known.rgb, rgb))?.name;

export function wordsIn(node) {
    if (isWritten(node)) return String(node).split(/\s+/).filter(Boolean);
    if (node?.props?.display === 'none') return [];
    if (node?.type === 'Button' && [node.children ?? []].flat().length === 0) return wordsIn(node.props?.label ?? '');
    return [node?.children ?? (Array.isArray(node) ? node : [])].flat().flatMap(wordsIn);
}

/**
 * Counts the words, marks and bars a tree asks for in each color.
 *
 * @returns `asked`, the counts by color, and `problems`, each part of the tree whose loss a count would miss.
 */
export function countAsked(tree) {
    const asked = new Map();
    const problems = new Set();
    const add = (color, prefix = '') => {
        const rgb = rgbOf(color);
        if (rgb && inkOf(rgb) <= SAME_COLOR) return problems.add(`${color} cannot be seen on the band`);
        if (rgb && !prefix && chromaOf(rgb) < HUED && inkOf(rgb) < LEAST_GRAY_INK) return problems.add(`words in ${color} are too pale to count`);
        if (!rgb || !nameOf(rgb)) return problems.add(`the color ${color} is not measured yet`);
        return asked.set(prefix + nameOf(rgb), (asked.get(prefix + nameOf(rgb)) ?? 0) + 1);
    };
    const addWords = runs => {
        const joined = runs.reduce((kept, run) => (kept.at(-1)?.color === run.color ? [...kept.slice(0, -1), { ...run, text: kept.at(-1).text + run.text }] : [...kept, run]), []);
        for (const { color, text } of joined) for (const word of wordsIn(text)) {
            if (UNCOUNTED_WORD.test(word)) problems.add(`the word "${word}" is not counted yet`);
            if (EMOJI.test(word)) asked.set(EMOJI_MARK, (asked.get(EMOJI_MARK) ?? 0) + 1);
            else add(color);
        }
    };
    const runsIn = (node, color) => {
        if (isWritten(node)) return [{ color, text: String(node) }];
        if (Array.isArray(node)) return node.flatMap(each => runsIn(each, color));
        if (!node || node.props?.display === 'none') return [];
        const { type, props = {}, children = [] } = node;
        if (!COUNTED_PROPS[type]) problems.add(`${type} is not counted yet`);
        for (const prop of Object.keys(props)) if (props[prop] && LOOK_PROPS.test(prop) && !COUNTED_PROPS[type]?.includes(prop)) problems.add(`${type} ${prop} is not counted yet`);
        if (type === 'Text' && props.color && props.dimColor) problems.add('a Text with both color and dimColor is not counted yet');
        const own = type === 'Text' && props.color ? props.color : props.dimColor ? 'inactive' : color;
        const inner = [children].flat();
        if (type === 'Text') return inner.flatMap(each => runsIn(each, own));
        if (type === 'Box' && props.backgroundColor) {
            add(props.backgroundColor, 'bar ');
            if (wordsIn(inner).length > 0) problems.add('words on a Box with a backgroundColor are not counted yet');
        }
        if (type === 'Button' && inner.length > 0 && wordsIn(props.label).some((word, _, all) => all.filter(each => each === word).length > wordsIn(inner).filter(each => each === word).length)) problems.add(`the Button label "${props.label}" has a word its children do not, and an older app shows the label in their place`);
        for (const each of type === 'Button' && inner.length === 0 ? [props.label] : inner) addWords(runsIn(each, own));
        return [];
    };
    addWords(runsIn(tree, 'text'));
    return { asked, problems: [...problems] };
}

/** Finds the picture rows between the two edge lines the observer draws around the band, or nothing when either line is missing. */
export function bandRows({ pixels, width, height }, edgeColor) {
    const edge = rgbOf(edgeColor);
    const isEdge = row => {
        let run = 0;
        for (let at = row * width * 3; at < (row + 1) * width * 3; at += 3) if (isNear([pixels[at], pixels[at + 1], pixels[at + 2]], edge, SAME_EDGE)) run += 1;
        return run > width / 4;
    };
    const lines = Array.from({ length: height }, (_, row) => row).filter(isEdge);
    const top = lines.findIndex((row, index) => lines[index + 1] !== row + 1);
    return top >= 0 && top < lines.length - 1 ? { first: lines[top] + 1, last: lines[top + 1] - 1 } : undefined;
}

function colorRowBands({ pixels, width }, band, colorName, tolerance = 24) {
    const target = rgbOf(colorName);
    if (!target) return [];
    const verticalBands = [];
    for (let y = band.first; y <= band.last; y += 1) {
        let minX = -1;
        const rowXs = [];
        for (let x = 0; x < width; x += 1) {
            const at = (y * width + x) * 3;
            if (isNear([pixels[at], pixels[at + 1], pixels[at + 2]], target, tolerance)) {
                if (minX === -1) minX = x;
                rowXs.push(x);
            }
        }
        if (rowXs.length === 0) continue;
        const current = verticalBands.at(-1);
        if (!current || y > current.maxY + 2) verticalBands.push({ minY: y, maxY: y, cols: new Uint8Array(width) });
        const active = verticalBands.at(-1);
        active.maxY = y;
        for (const x of rowXs) active.cols[x] = 1;
    }
    return verticalBands.map(({ minY, maxY, cols }) => {
        const segments = [];
        for (let x = 0; x < width; x += 1) {
            if (!cols[x]) continue;
            const segment = segments.at(-1);
            if (!segment || x > segment.maxX + 4) segments.push({ minX: x, maxX: x, minY, maxY });
            else segment.maxX = x;
        }
        const cy = Math.round((minY + maxY) / 2);
        return {
            minY,
            maxY,
            cy,
            segments: segments.map(seg => ({ ...seg, cx: Math.round((seg.minX + seg.maxX) / 2), cy })),
        };
    });
}

function findLowestSuggestionPoint(image, edgeColor, offsetX) {
    const band = bandRows(image, edgeColor);
    if (!band) return null;
    const bands = colorRowBands(image, band, 'suggestion');
    if (bands.length === 0) return null;
    const glyph = bands.at(-1).segments[0];
    return { x: Math.min(image.width - 10, glyph.maxX + offsetX), y: glyph.cy };
}

/** Finds a click point on the active move button beside the lowest suggestion mark inside the band. */
export const findActiveMovePoint = (image, edgeColor) => findLowestSuggestionPoint(image, edgeColor, 40);

/** Finds a click point on the active step title beside the lowest suggestion mark in the opened drawer. */
export const findStepTitlePoint = (image, edgeColor) => findLowestSuggestionPoint(image, edgeColor, 50);

/** Finds a click point on the first green action dot button in the opened move drawer. */
export function findActionDotPoint(image, edgeColor) {
    const band = bandRows(image, edgeColor);
    if (!band) return null;
    const bands = colorRowBands(image, band, 'success');
    if (bands.length === 0) return null;
    const bar = bands.at(-1).segments[0];
    const { pixels, width } = image;
    const x0 = Math.max(0, bar.minX - 4);
    const x1 = Math.min(width - 1, bar.maxX + 4);
    const topLimit = Math.max(band.first, bar.minY - 40);
    let glyphMinY = -1;
    let glyphMaxY = -1;
    let gap = 0;
    for (let y = bar.minY - 1; y >= topLimit; y -= 1) {
        let hasInk = false;
        for (let x = x0; x <= x1 && !hasInk; x += 1) {
            const at = (y * width + x) * 3;
            hasInk = inkOf([pixels[at], pixels[at + 1], pixels[at + 2]]) > SAME_COLOR;
        }
        if (hasInk) {
            if (glyphMaxY === -1) glyphMaxY = y;
            glyphMinY = y;
            gap = 0;
        } else if (++gap > (glyphMaxY === -1 ? 12 : 2)) break;
    }
    return { x: bar.cx, y: glyphMaxY >= 0 ? Math.round((glyphMinY + glyphMaxY) / 2) : bar.cy };
}

function findBottomNeutralRow(image, edgeColor, matchesBand) {
    const band = bandRows(image, edgeColor);
    if (!band) return null;
    const { pixels, width } = image;
    let minY = -1;
    let maxY = -1;
    let minX = width;
    let maxInk = 0;
    let gap = 0;
    const takeBand = () => (maxY >= 0 && matchesBand(maxInk) ? { x: Math.min(width - 10, minX + 30), y: Math.round((minY + maxY) / 2) } : null);
    for (let y = band.last; y >= band.first; y -= 1) {
        let rowMinX = -1;
        let rowMaxInk = 0;
        for (let x = 0; x < width; x += 1) {
            const at = (y * width + x) * 3;
            const rgb = [pixels[at], pixels[at + 1], pixels[at + 2]];
            const ink = inkOf(rgb);
            if (chromaOf(rgb) < HUED && ink >= LEAST_GRAY_INK) {
                if (rowMinX < 0) rowMinX = x;
                if (ink > rowMaxInk) rowMaxInk = ink;
            }
        }
        if (rowMinX >= 0) {
            if (maxY === -1) maxY = y;
            minY = y;
            minX = Math.min(minX, rowMinX);
            if (rowMaxInk > maxInk) maxInk = rowMaxInk;
            gap = 0;
        } else if (maxY >= 0 && ++gap > 2) {
            const hit = takeBand();
            if (hit) return hit;
            minY = -1;
            maxY = -1;
            minX = width;
            maxInk = 0;
            gap = 0;
        }
    }
    return takeBand();
}

/** Finds a click point on the bottom-most inactive gray text row (Close button) inside the band. */
export const findClosePoint = (image, edgeColor) => findBottomNeutralRow(image, edgeColor, maxInk => maxInk < DARK_TEXT_MIN_INK);

/** Finds a click point on the bottom-most dark text row (bottom action button) inside the band. */
export const findBottomActionPoint = (image, edgeColor) => findBottomNeutralRow(image, edgeColor, maxInk => maxInk >= DARK_TEXT_MIN_INK);

/** Finds a click point on the completed move button beside its green checkmark on the moves row. */
export function findDoneMovePoint(image, edgeColor) {
    const band = bandRows(image, edgeColor);
    if (!band) return null;
    const bands = colorRowBands(image, band, 'success');
    if (bands.length === 0) return null;
    const glyph = (bands.length >= 2 ? bands[1] : bands[0]).segments[0];
    return { x: Math.min(image.width - 10, glyph.maxX + 30), y: glyph.cy };
}

/** Finds a click point on the planned move button to the right of the active move using the move column pitch. */
export function findPlannedMovePoint(image, edgeColor) {
    const band = bandRows(image, edgeColor);
    if (!band) return null;
    const activeBands = colorRowBands(image, band, 'suggestion');
    const doneBands = colorRowBands(image, band, 'success');
    if (activeBands.length === 0 || doneBands.length === 0) return null;
    const activeRow = activeBands.length >= 2 ? activeBands[1] : activeBands[0];
    const doneRow = doneBands.reduce((best, each) => (Math.abs(each.cy - activeRow.cy) < Math.abs(best.cy - activeRow.cy) ? each : best));
    const pitch = activeRow.segments[0].minX - doneRow.segments[0].minX;
    if (pitch <= 0) return null;
    return { x: Math.min(image.width - 10, activeRow.segments[0].minX + pitch + 40), y: activeRow.cy };
}

const CLICK_FINDERS = {
    'active-move': findActiveMovePoint,
    'action-dot': findActionDotPoint,
    'step-title': findStepTitlePoint,
    close: findClosePoint,
    'bottom-action': findBottomActionPoint,
    'done-move': findDoneMovePoint,
    'planned-move': findPlannedMovePoint,
};

/** Counts pixels whose RGB channels differ by at least 40 between two equal-sized screenshots. */
export function countChangedPixels(beforeImage, afterImage) {
    if (beforeImage.width !== afterImage.width || beforeImage.height !== afterImage.height) return 0;
    let changed = 0;
    const { pixels: a } = beforeImage;
    const { pixels: b } = afterImage;
    for (let i = 0; i < a.length; i += 3) {
        if (Math.abs(a[i] - b[i]) + Math.abs(a[i + 1] - b[i + 1]) + Math.abs(a[i + 2] - b[i + 2]) >= 40) changed += 1;
    }
    return changed;
}

/** Dispatches a named click target to its coordinate finder inside the band. */
export function findClickPoint(target, image, edgeColor) {
    const finder = CLICK_FINDERS[target];
    if (!finder) throw new Error(`unknown click target "${target}"`);
    return finder(image, edgeColor);
}

function dominantBackground({ pixels, width }, { first, last }) {
    const buckets = new Map();
    for (let y = first; y <= last; y += 1) {
        for (let x = 0; x < width; x += 2) {
            const at = (y * width + x) * 3;
            const rgb = [pixels[at], pixels[at + 1], pixels[at + 2]];
            const key = ((rgb[0] >> 3) << 10) | ((rgb[1] >> 3) << 5) | (rgb[2] >> 3);
            const entry = buckets.get(key) ?? { count: 0, sum: [0, 0, 0] };
            entry.count += 1;
            entry.sum[0] += rgb[0];
            entry.sum[1] += rgb[1];
            entry.sum[2] += rgb[2];
            buckets.set(key, entry);
        }
    }
    let best = { count: 0, sum: [0, 0, 0] };
    for (const entry of buckets.values()) if (entry.count > best.count) best = entry;
    return best.count > 0 ? best.sum.map(total => Math.round(total / best.count)) : [0, 0, 0];
}

function asksForHue(asked) {
    for (const key of asked.keys()) {
        if (key === EMOJI_MARK) return true;
        const name = key.startsWith('bar ') ? key.slice(4) : key;
        const rgb = rgbOf(name);
        if (rgb && chromaOf(rgb) >= HUED) return true;
    }
    return false;
}

function asksForNeutralText(asked) {
    for (const key of asked.keys()) {
        if (key === 'text' || key === 'inactive' || key === 'subtle') return true;
    }
    return false;
}

/** Checks that a dark-mode capture renders visible neutral text and hued pixels when asked between the observer borders. */
export function judgeDarkBand(tree, image, edgeColor) {
    const band = bandRows(image, edgeColor);
    if (!band) return ['dark: the app drew no band above the message box in dark mode'];
    const { asked, problems } = countAsked(tree);
    if (asked.size === 0) return [...problems.map(each => `dark: ${each}`), 'dark: the mod asked for nothing this check can count'];
    const background = dominantBackground(image, band);
    const backgroundLuminance = Math.max(...background);
    const { pixels, width } = image;
    let foregroundPixels = 0;
    let huedPixels = 0;
    let neutralTextPixels = 0;
    for (let y = band.first; y <= band.last; y += 1) {
        for (let x = 0; x < width; x += 1) {
            const at = (y * width + x) * 3;
            const rgb = [pixels[at], pixels[at + 1], pixels[at + 2]];
            const contrast = Math.max(Math.abs(rgb[0] - background[0]), Math.abs(rgb[1] - background[1]), Math.abs(rgb[2] - background[2]));
            if (contrast < 28) continue;
            foregroundPixels += 1;
            if (chromaOf(rgb) >= HUED) huedPixels += 1;
            else if (Math.max(...rgb) >= backgroundLuminance + 28) neutralTextPixels += 1;
        }
    }
    const issues = [];
    if (foregroundPixels < SMALLEST_MARK * 2) issues.push('dark: the band between the observer borders is blank');
    if (asksForHue(asked) && huedPixels < SMALLEST_MARK) issues.push('dark: the band shows no colored marks or bars in dark mode');
    if (asksForNeutralText(asked) && neutralTextPixels < SMALLEST_MARK) issues.push('dark: the band shows no neutral text in dark mode');
    return issues;
}

/** Groups the marked pixels that sit within `reach` of each other. `isJoined` can keep two neighbors apart. */
function groups(marked, width, reach, isJoined = () => true) {
    const span = Array.from({ length: 2 * reach + 1 }, (_, index) => index - reach);
    const steps = span.flatMap(down => span.map(across => down * width + across));
    const left = Uint8Array.from(marked);
    const found = [];
    for (let at = 0; at < left.length; at += 1) {
        if (!left[at]) continue;
        const group = [at];
        left[at] = 0;
        for (let next = 0; next < group.length; next += 1) for (const step of steps) {
            const there = group[next] + step;
            if (!left[there] || !isJoined(at, there)) continue;
            left[there] = 0;
            group.push(there);
        }
        found.push(group);
    }
    return found;
}

/** Tells a filled box from a letter or mark: its color runs along all four sides and through at least half of it. */
function isBar(group, width) {
    const rows = group.map(at => Math.floor(at / width));
    const columns = group.map(at => at % width);
    const sides = [rows, columns].map(held => held.reduce(([low, high], each) => [Math.min(low, each), Math.max(high, each)], [Infinity, 0]));
    const [tall, wide] = sides.map(([low, high]) => high - low + 1);
    const along = (held, side) => held.filter(each => each === side).length;
    return Math.min(tall, wide) >= SMALLEST_BAR && group.length >= (tall * wide) / 2
        && sides[0].every(side => along(rows, side) >= wide * 0.9) && sides[1].every(side => along(columns, side) >= tall * 0.9);
}

const strongest = (colors, strengthOf) => colors.reduce((best, each) => (strengthOf(each) > strengthOf(best) ? each : best));

/** Tells an emoji from a word or mark. The app draws those in one color and blends of it with the band, and an emoji in other shades too. */
function isEmoji(colors, most) {
    const full = most.map(channel => channel - BAND);
    const along = rgb => full.reduce((sum, channel, offset) => sum + channel * (rgb[offset] - BAND), 0);
    const isBlend = rgb => isNear(full.map(channel => BAND + (channel * along(rgb)) / along(most)), rgb, SAME_BLEND);
    return colors.filter(rgb => !isBlend(rgb)).length > colors.length * LEAST_EMOJI_SHARE;
}

/** Counts the words, marks and bars the picture shows in each color between two rows. */
export function countShown({ pixels, width }, { first, last }) {
    const colorAt = at => [0, 1, 2].map(offset => pixels[(first * width + at) * 3 + offset]);
    const places = Array.from({ length: (last - first + 1) * width }, (_, at) => at);
    const shown = new Map();
    const add = name => shown.set(name, (shown.get(name) ?? 0) + 1);
    const inked = places.map(at => inkOf(colorAt(at)) > SAME_COLOR);
    for (const bar of groups(inked, width, 1, (one, other) => isNear(colorAt(one), colorAt(other)))) {
        const name = nameOf(colorAt(bar[0]));
        if (!name || !isBar(bar, width)) continue;
        add(`bar ${name}`);
        for (const at of bar) inked[at] = false;
    }
    for (const mark of groups(inked.map((isInked, at) => isInked && inkOf(colorAt(at)) >= LEAST_HUED_INK), width, LETTER_GAP)) {
        const colors = mark.map(colorAt);
        const most = strongest(colors, chromaOf);
        if (mark.length < SMALLEST_MARK || chromaOf(most) < HUED || nameOf(most)) continue;
        add(isEmoji(colors, most) ? EMOJI_MARK : UNNAMED);
        for (const at of mark) inked[at] = false;
    }
    const isHued = places.map(at => inked[at] && chromaOf(colorAt(at)) >= HUED && inkOf(colorAt(at)) >= LEAST_HUED_INK);
    const isGray = places.map(at => inked[at] && chromaOf(colorAt(at)) < HUED && inkOf(colorAt(at)) >= LEAST_GRAY_INK);
    for (const [marked, strengthOf] of [[isHued, chromaOf], [isGray, inkOf]]) for (const mark of groups(marked, width, LETTER_GAP)) {
        if (mark.length < SMALLEST_MARK) continue;
        add(nameOf(strongest(mark.map(colorAt), strengthOf)) ?? UNNAMED);
    }
    return shown;
}
