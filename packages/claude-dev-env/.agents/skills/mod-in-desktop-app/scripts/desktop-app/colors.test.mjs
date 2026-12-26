import assert from 'node:assert/strict';
import { describe, test } from 'node:test';

import { findActiveMovePoint, judgeDarkBand, wordsIn } from './colors.mjs';

const EDGE = '#ff00aa';

function makeImage(width, height, fillRgb) {
    const pixels = Buffer.alloc(width * height * 3);
    for (let at = 0; at < pixels.length; at += 3) {
        pixels[at] = fillRgb[0];
        pixels[at + 1] = fillRgb[1];
        pixels[at + 2] = fillRgb[2];
    }
    const paint = (x0, y0, x1, y1, rgb) => {
        for (let y = y0; y < y1; y += 1) {
            for (let x = x0; x < x1; x += 1) {
                const at = (y * width + x) * 3;
                pixels[at] = rgb[0];
                pixels[at + 1] = rgb[1];
                pixels[at + 2] = rgb[2];
            }
        }
    };
    paint(0, 2, width, 3, [255, 0, 170]);
    paint(0, height - 5, width, height - 4, [255, 0, 170]);
    return { image: { pixels, width, height }, paint };
}

const SAMPLE_TREE = {
    type: 'Box',
    props: {},
    children: [
        { type: 'Text', props: { color: 'suggestion' }, children: ['▶'] },
        { type: 'Button', props: { label: 'Build page' }, children: [] },
    ],
};

describe('desktop-app colors helpers', () => {
    test('judgeDarkBand rejects a dark capture showing only observer borders', () => {
        const { image } = makeImage(100, 40, [28, 28, 30]);
        const problems = judgeDarkBand(SAMPLE_TREE, image, EDGE);
        assert.ok(problems.some(each => each.includes('blank')), problems.join('; '));
    });

    test('judgeDarkBand rejects a dark capture with monochrome text alone when hued marks are asked', () => {
        const { image, paint } = makeImage(100, 40, [28, 28, 30]);
        paint(10, 12, 30, 18, [225, 225, 225]);
        const problems = judgeDarkBand(SAMPLE_TREE, image, EDGE);
        assert.ok(problems.some(each => each.includes('no colored marks or bars')), problems.join('; '));
    });

    test('judgeDarkBand accepts a dark capture with foreground text and hued marks', () => {
        const { image, paint } = makeImage(100, 40, [28, 28, 30]);
        paint(10, 12, 26, 18, [225, 225, 225]);
        paint(30, 12, 38, 18, [96, 165, 250]);
        assert.deepEqual(judgeDarkBand(SAMPLE_TREE, image, EDGE), []);
    });

    test('findActiveMovePoint targets the lowest suggestion mark below a bar', () => {
        const { image, paint } = makeImage(100, 40, [243, 243, 243]);
        paint(20, 10, 40, 14, [23, 87, 172]);
        paint(20, 24, 26, 30, [23, 87, 172]);
        assert.deepEqual(findActiveMovePoint(image, EDGE), { x: 65, y: 27 });
    });

    test('wordsIn reads empty-children Button labels', () => {
        assert.deepEqual(wordsIn({ type: 'Button', props: { label: 'Build page' }, children: [] }), ['Build', 'page']);
    });
});
