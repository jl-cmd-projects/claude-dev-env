import assert from 'node:assert/strict';
import { describe, test } from 'node:test';

import {
    countChangedPixels,
    findActionDotPoint,
    findActiveMovePoint,
    findBottomActionPoint,
    findClickPoint,
    findClosePoint,
    findDoneMovePoint,
    findPlannedMovePoint,
    findStepTitlePoint,
    judgeDarkBand,
    wordsIn,
} from './colors.mjs';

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

    test('judgeDarkBand rejects a dark capture with only a blue mark and zero neutral text', () => {
        const { image, paint } = makeImage(100, 40, [28, 28, 30]);
        paint(30, 12, 42, 20, [96, 165, 250]);
        const problems = judgeDarkBand(SAMPLE_TREE, image, EDGE);
        assert.ok(problems.some(each => each.includes('no neutral text')), problems.join('; '));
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

    test('findActionDotPoint targets the first action dot glyph above the lowest green bar', () => {
        const { image, paint } = makeImage(220, 90, [243, 243, 243]);
        paint(10, 10, 60, 14, [0, 108, 16]);
        paint(10, 22, 16, 28, [0, 108, 16]);
        paint(126, 48, 136, 56, [22, 22, 22]);
        paint(120, 60, 144, 64, [0, 108, 16]);
        paint(160, 60, 184, 64, [0, 108, 16]);
        assert.deepEqual(findActionDotPoint(image, EDGE), { x: 132, y: 52 });
    });

    test('findActionDotPoint falls back to the green bar center when no glyph sits above it', () => {
        const { image, paint } = makeImage(200, 80, [243, 243, 243]);
        paint(10, 10, 60, 14, [0, 108, 16]);
        paint(120, 56, 144, 60, [0, 108, 16]);
        assert.deepEqual(findActionDotPoint(image, EDGE), { x: 132, y: 58 });
    });

    test('findStepTitlePoint targets the lowest suggestion mark inside the open drawer', () => {
        const { image, paint } = makeImage(200, 80, [243, 243, 243]);
        paint(80, 10, 130, 14, [23, 87, 172]);
        paint(80, 24, 86, 30, [23, 87, 172]);
        paint(24, 50, 30, 56, [23, 87, 172]);
        assert.deepEqual(findStepTitlePoint(image, EDGE), { x: 79, y: 53 });
    });

    test('findClosePoint targets the bottom-most inked text row in the band', () => {
        const { image, paint } = makeImage(200, 80, [243, 243, 243]);
        paint(20, 20, 80, 28, [22, 22, 22]);
        paint(24, 60, 74, 68, [97, 97, 97]);
        assert.deepEqual(findClosePoint(image, EDGE), { x: 54, y: 64 });
    });

    test('findClosePoint skips a dark-text bottom action below Close and findBottomActionPoint targets it', () => {
        const { image, paint } = makeImage(200, 90, [243, 243, 243]);
        paint(20, 16, 80, 24, [22, 22, 22]);
        paint(24, 48, 74, 56, [97, 97, 97]);
        paint(16, 66, 96, 74, [22, 22, 22]);
        assert.deepEqual(findClosePoint(image, EDGE), { x: 54, y: 52 });
        assert.deepEqual(findBottomActionPoint(image, EDGE), { x: 46, y: 70 });
        assert.deepEqual(findClickPoint('bottom-action', image, EDGE), { x: 46, y: 70 });
    });

    test('findDoneMovePoint targets the green checkmark on the moves row below the progress bar', () => {
        const { image, paint } = makeImage(200, 80, [243, 243, 243]);
        paint(10, 10, 60, 14, [0, 108, 16]);
        paint(10, 24, 16, 30, [0, 108, 16]);
        paint(120, 56, 144, 60, [0, 108, 16]);
        assert.deepEqual(findDoneMovePoint(image, EDGE), { x: 45, y: 27 });
    });

    test('findPlannedMovePoint uses the column pitch from done to active move', () => {
        const { image, paint } = makeImage(300, 60, [243, 243, 243]);
        paint(10, 10, 70, 14, [0, 108, 16]);
        paint(90, 10, 150, 14, [23, 87, 172]);
        paint(10, 24, 16, 30, [0, 108, 16]);
        paint(90, 24, 96, 30, [23, 87, 172]);
        assert.deepEqual(findPlannedMovePoint(image, EDGE), { x: 210, y: 27 });
    });

    test('findClickPoint dispatches named targets and rejects unknown ones', () => {
        const { image, paint } = makeImage(100, 40, [243, 243, 243]);
        paint(20, 24, 26, 30, [23, 87, 172]);
        assert.deepEqual(findClickPoint('active-move', image, EDGE), { x: 65, y: 27 });
        assert.throws(() => findClickPoint('mystery-button', image, EDGE), /unknown click target/);
    });

    test('wordsIn reads empty-children Button labels', () => {
        assert.deepEqual(wordsIn({ type: 'Button', props: { label: 'Build page' }, children: [] }), ['Build', 'page']);
    });

    test('countChangedPixels counts visibly changed popover pixels and returns zero on identical images', () => {
        const before = makeImage(40, 20, [243, 243, 243]);
        const after = makeImage(40, 20, [243, 243, 243]);
        assert.equal(countChangedPixels(before.image, after.image), 0);
        after.paint(5, 5, 14, 14, [30, 30, 30]);
        assert.equal(countChangedPixels(before.image, after.image), 81);
    });
});
