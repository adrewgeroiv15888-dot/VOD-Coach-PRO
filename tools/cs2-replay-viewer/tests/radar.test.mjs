import test from 'node:test';
import assert from 'node:assert/strict';
import {lowerFloor, playerLabel} from '../src/lib/replay/radar.ts';

test('Nuke radar separates decks on the overview boundary', () => {
  assert.deepEqual([-500,-495,-490].map(z=>lowerFloor('de_nuke',z)),[true,false,false]);
  assert.equal(lowerFloor('de_mirage',-500),false);
});
test('selection label separates missing data from death and live HP', () => {
  assert.equal(playerLabel('Nick'), 'Nick · Нет данных');
  assert.equal(playerLabel('Nick',{team:2,isAlive:false,health:0}), 'T · Nick · Погиб');
  assert.equal(playerLabel('Nick',{team:3,isAlive:true,health:82}), 'CT · Nick · 82 HP');
});
