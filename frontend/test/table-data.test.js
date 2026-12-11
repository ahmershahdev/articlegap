import assert from 'node:assert/strict';
import test from 'node:test';
import { sortRows } from '../src/table-data.js';

test('numeric sorting preserves the saved order for ties and can restore it', () => {
  const rows = [10, 10, 3, 2, null].map((value, rank) => ({ rank, score: { value } }));
  assert.deepEqual(sortRows(rows, { score: 'asc' }).map((row) => row.rank), [3, 2, 0, 1, 4]);
  assert.deepEqual(sortRows(rows, { score: 'desc' }).map((row) => row.rank), [0, 1, 2, 3, 4]);
  assert.equal(sortRows(rows, { score: 'none' }), rows);
  assert.deepEqual(rows.map((row) => row.rank), [0, 1, 2, 3, 4]);
});
