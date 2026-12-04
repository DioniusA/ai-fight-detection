import 'package:fight_cam/api.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('clip result without incident', () {
    final r = ClipResult.fromJson(
        {'fight_prob': 0.12, 'window_probs': [0.12], 'streak': 0, 'incident': null});
    expect(r.fightProb, 0.12);
    expect(r.incident, isNull);
  });

  test('incident from backend json keeps utc time and prob', () {
    final r = ClipResult.fromJson({
      'fight_prob': 1,
      'streak': 2,
      'incident': {
        'id': '8918a90c-0000-0000-0000-000000000001',
        'camera_id': 'phone',
        'created_at': '2026-12-05T09:30:15.123456Z',
        'fight_prob': 0.9871,
        'status': 'new',
        'clip_key': 'clips/x.mp4',
        'frame_key': 'frames/x.jpg',
      },
    });
    final i = r.incident!;
    expect(i.fightProb, closeTo(0.9871, 1e-9));
    expect(i.createdAt, DateTime.utc(2026, 12, 5, 9, 30, 15, 123, 456));
    expect(i.status, 'new');
  });

  test('postgres timestamp with +00:00 offset parses', () {
    final i = Incident.fromJson({
      'id': 'a',
      'camera_id': 'phone',
      'created_at': '2026-12-05T09:30:15.5+00:00',
      'fight_prob': 0.5,
      'status': 'confirmed',
    });
    expect(i.createdAt.isUtc, isTrue);
    expect(i.createdAt.hour, 9);
  });
}
