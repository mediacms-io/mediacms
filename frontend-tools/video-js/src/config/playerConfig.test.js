import assert from 'node:assert/strict';
import { test } from 'node:test';
import PlayerConfig, { playbackSpeedOptions } from './playerConfig.js';

test('playbackRates keeps existing speeds and adds 2.5 and 3', () => {
    assert.deepEqual(PlayerConfig.playbackRates, [0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2, 2.5, 3]);
});

test('playbackSpeedOptions labels 1 as Normal and others as the rate', () => {
    const options = playbackSpeedOptions();
    assert.deepEqual(options.map((option) => option.label), [
        '0.25',
        '0.5',
        '0.75',
        'Normal',
        '1.25',
        '1.5',
        '1.75',
        '2',
        '2.5',
        '3',
    ]);
    assert.deepEqual(
        options.map((option) => option.value),
        PlayerConfig.playbackRates
    );
});
