import test from 'node:test';
import assert from 'node:assert/strict';
import { ReplayClock } from '../src/lib/replay/clock.ts';

for (const rate of [64,128]) for (const speed of [0.5,1,1.5,2,4,8]) {
  test(rate+' Hz ×'+speed+' preserves fractional ticks across irregular frames', () => {
    const clock = new ReplayClock();
    clock.reset(0);
    let tick = 4548;
    for (const time of [5, 23, 23, 50, 110, 510, 1000]) {
      tick = clock.advance(time, tick, rate, speed, 9000);
    }
    assert.ok(Math.abs(tick - 4548 - rate*speed) < 1e-8);
  });
}

test('rate change, stale animation frame, seek, pause and clip boundary', () => {
  const clock = new ReplayClock();
  clock.reset(10);
  assert.equal(clock.advance(510, 0, 64, 1, 2000), 32);
  assert.equal(clock.advance(490, 32, 64, 8, 2000), 32);
  assert.equal(clock.advance(1010, 32, 64, 8, 2000), 288);
  clock.reset(1510);
  assert.equal(clock.advance(1525.625, 50, 64, 1, 2000), 51);
  clock.reset();
  assert.equal(clock.advance(2500, 51, 64, 1, 2000), 51);
  clock.reset(2600);
  assert.equal(clock.advance(3600, 51, 64, 4, 100), 100);
});
