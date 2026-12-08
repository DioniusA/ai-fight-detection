// Клиент backend'а: POST /clips (клип с камеры), GET /incidents (история), кадр инцидента.
import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:http_parser/http_parser.dart';

const cameraId = 'phone';

class Incident {
  Incident({
    required this.id,
    required this.cameraId,
    required this.createdAt,
    required this.fightProb,
    required this.status,
  });

  final String id;
  final String cameraId;
  final DateTime createdAt;
  final double fightProb;
  final String status;

  factory Incident.fromJson(Map<String, dynamic> json) => Incident(
        id: json['id'] as String,
        cameraId: json['camera_id'] as String,
        createdAt: DateTime.parse(json['created_at'] as String),
        fightProb: (json['fight_prob'] as num).toDouble(),
        status: json['status'] as String,
      );
}

/// Ответ POST /clips: вероятность драки в клипе и инцидент, если он подтверждён.
class ClipResult {
  ClipResult({required this.fightProb, required this.streak, this.incident});

  final double fightProb;
  final int streak;
  final Incident? incident;

  factory ClipResult.fromJson(Map<String, dynamic> json) => ClipResult(
        fightProb: (json['fight_prob'] as num).toDouble(),
        streak: json['streak'] as int,
        incident: json['incident'] == null
            ? null
            : Incident.fromJson(json['incident'] as Map<String, dynamic>),
      );
}

String _two(int v) => v.toString().padLeft(2, '0');

/// "14:30:15" в местном времени телефона.
String formatClock(DateTime time) {
  final t = time.toLocal();
  return '${_two(t.hour)}:${_two(t.minute)}:${_two(t.second)}';
}

/// Длительность записи "mm:ss".
String formatElapsed(Duration d) =>
    '${_two(d.inMinutes)}:${_two(d.inSeconds % 60)}';

const _months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
  'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/// Заголовок дня в истории: Today / Yesterday / "5 Dec 2026" (местное время).
String dayLabel(DateTime time, DateTime now) {
  final t = time.toLocal();
  final day = DateTime(t.year, t.month, t.day);
  final today = DateTime(now.year, now.month, now.day);
  final diff = today.difference(day).inHours;
  if (diff == 0) return 'Today';
  if (diff > 0 && diff <= 25) return 'Yesterday'; // 23–25 ч при переводе часов
  return '${t.day} ${_months[t.month - 1]} ${t.year}';
}

class DayGroup {
  DayGroup(this.label, this.incidents);

  final String label;
  final List<Incident> incidents;
}

/// Инциденты (уже отсортированы backend'ом от новых к старым) группами по дням.
List<DayGroup> groupByDay(List<Incident> incidents, DateTime now) {
  final groups = <DayGroup>[];
  for (final i in incidents) {
    final label = dayLabel(i.createdAt, now);
    if (groups.isEmpty || groups.last.label != label) {
      groups.add(DayGroup(label, []));
    }
    groups.last.incidents.add(i);
  }
  return groups;
}

/// status == null — все инциденты.
List<Incident> filterByStatus(List<Incident> incidents, String? status) =>
    status == null ? incidents : incidents.where((i) => i.status == status).toList();

/// Добавляет значение и оставляет только последние [n].
void pushRecent(List<double> values, double v, int n) {
  values.add(v);
  if (values.length > n) values.removeRange(0, values.length - n);
}

class FightApi {
  FightApi(this.baseUrl);

  final String baseUrl;
  static const timeout = Duration(seconds: 15);

  Uri _uri(String path) => Uri.parse('$baseUrl$path');

  Future<ClipResult> postClip(String path) async {
    final request = http.MultipartRequest('POST', _uri('/clips'))
      ..fields['camera_id'] = cameraId
      ..files.add(await http.MultipartFile.fromPath('file', path,
          filename: 'clip.mp4', contentType: MediaType('video', 'mp4')));
    final response =
        await http.Response.fromStream(await request.send().timeout(timeout));
    if (response.statusCode != 200) {
      throw Exception('POST /clips: ${response.statusCode} ${response.body}');
    }
    return ClipResult.fromJson(jsonDecode(response.body) as Map<String, dynamic>);
  }

  Future<List<Incident>> incidents({int limit = 50}) async {
    final response =
        await http.get(_uri('/incidents?limit=$limit')).timeout(timeout);
    if (response.statusCode != 200) {
      throw Exception('GET /incidents: ${response.statusCode}');
    }
    return (jsonDecode(response.body) as List)
        .map((e) => Incident.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  String frameUrl(String incidentId) => '$baseUrl/incidents/$incidentId/frame';
}
