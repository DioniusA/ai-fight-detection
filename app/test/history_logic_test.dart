import 'package:fight_cam/api.dart';
import 'package:flutter_test/flutter_test.dart';

Incident inc(String id, DateTime t, String status) => Incident(
    id: id, cameraId: 'phone', createdAt: t, fightProb: 0.9, status: status);

void main() {
  final now = DateTime(2026, 12, 14, 13, 5);

  test('day label: today, yesterday, then date', () {
    expect(dayLabel(DateTime(2026, 12, 14, 0, 1), now), 'Today');
    expect(dayLabel(DateTime(2026, 12, 13, 23, 59), now), 'Yesterday');
    expect(dayLabel(DateTime(2026, 12, 5, 6, 42), now), '5 Dec 2026');
  });

  test('day label uses local time of utc timestamps', () {
    final utc = DateTime(2026, 12, 14, 0, 30).toUtc();
    expect(dayLabel(utc, now), 'Today');
  });

  test('clock time is HH:mm:ss in local time', () {
    expect(formatClock(DateTime(2026, 12, 5, 6, 4, 9)), '06:04:09');
  });

  test('group by day keeps order and splits on day change', () {
    final list = [
      inc('a', DateTime(2026, 12, 14, 12), 'new'),
      inc('b', DateTime(2026, 12, 14, 9), 'confirmed'),
      inc('c', DateTime(2026, 12, 13, 22), 'false_alarm'),
    ];
    final groups = groupByDay(list, now);
    expect(groups.map((g) => g.label), ['Today', 'Yesterday']);
    expect(groups[0].incidents.map((i) => i.id), ['a', 'b']);
    expect(groups[1].incidents.map((i) => i.id), ['c']);
  });

  test('filter by status, null means all', () {
    final list = [
      inc('a', now, 'new'),
      inc('b', now, 'confirmed'),
      inc('c', now, 'false_alarm'),
    ];
    expect(filterByStatus(list, null).length, 3);
    expect(filterByStatus(list, 'confirmed').map((i) => i.id), ['b']);
    expect(filterByStatus(list, 'false_alarm').map((i) => i.id), ['c']);
  });

  test('recent probs keep only the last n values', () {
    final probs = <double>[];
    for (var i = 0; i < 12; i++) {
      pushRecent(probs, i / 10, 10);
    }
    expect(probs.length, 10);
    expect(probs.first, closeTo(0.2, 1e-9));
    expect(probs.last, closeTo(1.1, 1e-9));
  });

  test('elapsed time formats as mm:ss', () {
    expect(formatElapsed(const Duration(seconds: 65)), '01:05');
    expect(formatElapsed(const Duration(minutes: 12, seconds: 3)), '12:03');
  });
}
