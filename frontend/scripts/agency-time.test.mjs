// Fixed inputs only; every case must give the same answer under every TZ.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  clock, agencyDay, agencyToday, weekdayDate, toWall, fromWall, wallClock,
  addWallMinutes, agencyParts, shortDate, isInNextSevenDays, isUpcomingThisWeek, addDays, dayDiff,
} from '../src/utils/time.js';

const X = '2026-12-20T08:00:00+08:00';

test('clock', () => {
  assert.equal(clock(X), '8:00 AM');
  assert.equal(clock(new Date(X)), '8:00 AM');
  assert.equal(clock('14:05'), '2:05 PM');
  assert.equal(clock('garbage'), '');
});

test('agency day', () => {
  assert.equal(agencyDay('2026-12-19T16:30:00Z'), '2026-12-20');
  assert.equal(agencyDay('2026-12-20'), '2026-12-20');
  assert.equal(agencyToday(new Date('2026-12-20T17:00:00Z')), '2026-12-21');
});

test('weekdayDate', () => {
  assert.equal(weekdayDate('2026-12-20T00:30:00+08:00'), 'Sun, Dec 20, 2026');
  assert.equal(weekdayDate('2026-11-09'), 'Mon, Nov 9, 2026');
});

test('wall bridge', () => {
  const w = toWall(X);
  assert.equal(w.getHours(), 8);
  assert.equal(w.getDate(), 20);
  assert.equal(fromWall(w), '2026-12-20T08:00:00');
  assert.equal(wallClock(w), '8:00 AM');
});

test('addWallMinutes keeps the hour across a DST change', () => {
  const start = new Date(2027, 2, 14, 8, 0); // wall 8:00 AM on New York's spring-forward day
  assert.equal(wallClock(addWallMinutes(start, 60)), '9:00 AM');
  assert.equal(wallClock(addWallMinutes(new Date(2027, 2, 14, 9, 0), 60)), '10:00 AM');
});

test('next seven days', () => {
  const now = new Date('2026-12-20T10:00:00+08:00');
  assert.equal(isInNextSevenDays('2026-12-26', now), true);
  assert.equal(isInNextSevenDays('2026-12-27', now), false);
  assert.equal(isInNextSevenDays('2026-12-19', now), false);
  assert.equal(isUpcomingThisWeek('2026-12-20T09:59:00+08:00', now), false);
  assert.equal(isUpcomingThisWeek('2026-12-20T10:30:00+08:00', now), true);
});

test('day arithmetic', () => {
  assert.equal(addDays('2026-12-31', 1), '2027-01-01');
  assert.equal(dayDiff('2026-12-31', '2027-01-02'), 2);
  assert.equal(dayDiff('2027-01-02', '2026-12-31'), -2);
});

test('a naive date-time is agency wall time, in any browser zone', () => {
  assert.equal(shortDate('2015-03-02T00:00:00'), shortDate('2015-03-02'));
  const p = agencyParts('2026-12-21T08:30:00');
  assert.equal(p.hour, 8);
  assert.equal(p.minute, 30);
  assert.equal(p.day, 21);
  assert.equal(p.weekday, 1);
  assert.equal(clock('2026-12-21T08:30:00'), '8:30 AM');
  assert.equal(weekdayDate('2026-12-21T23:30:00'), 'Mon, Dec 21, 2026');
  const q = agencyParts('2026-12-20T17:00:00Z');
  assert.equal(q.day, 21);
  assert.equal(q.hour, 1);
  assert.equal(q.minute, 0);
});
