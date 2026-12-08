// Экран History: инциденты из GET /incidents, по дням, с фильтром по статусу; обновление каждые 5 с.
import 'dart:async';

import 'package:flutter/material.dart';

import 'api.dart';
import 'theme.dart';

const _filters = <(String, String?)>[
  ('All', null),
  ('New', 'new'),
  ('Confirmed', 'confirmed'),
  ('False', 'false_alarm'),
];

class HistoryScreen extends StatefulWidget {
  const HistoryScreen({super.key, required this.apiUrl, required this.visible});

  final ValueNotifier<String> apiUrl;
  final bool visible;

  @override
  State<HistoryScreen> createState() => _HistoryScreenState();
}

class _HistoryScreenState extends State<HistoryScreen> {
  List<Incident> incidents = [];
  bool loaded = false;
  String? error;
  String? status; // фильтр; null — все
  Timer? timer;

  @override
  void initState() {
    super.initState();
    timer = Timer.periodic(const Duration(seconds: 5), (_) {
      if (widget.visible) _load();
    });
  }

  @override
  void didUpdateWidget(HistoryScreen old) {
    super.didUpdateWidget(old);
    if (widget.visible && !old.visible) _load();
  }

  @override
  void dispose() {
    timer?.cancel();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final list = await FightApi(widget.apiUrl.value).incidents();
      if (mounted) {
        setState(() {
          incidents = list;
          loaded = true;
          error = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => error = '$e');
    }
  }

  @override
  Widget build(BuildContext context) {
    final api = FightApi(widget.apiUrl.value);
    final shown = filterByStatus(incidents, status);
    final n = incidents.length;
    return Column(children: [
      ScreenHeader(
        title: 'History',
        subtitle: Text('$n incident${n == 1 ? '' : 's'} · updates every 5 s',
            style: caption.copyWith(fontSize: 13)),
        action: HeaderButton(icon: Icons.refresh_rounded, onTap: _load, tooltip: 'Refresh'),
      ),
      _segments(),
      Expanded(
        child: RefreshIndicator(
          onRefresh: _load,
          child: ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.only(bottom: 16),
            children: [
              if (error != null) _errorBanner(error!),
              if (shown.isEmpty && error == null)
                Padding(
                  padding: const EdgeInsets.only(top: 80),
                  child: Column(children: [
                    const Icon(Icons.shield_outlined, size: 44, color: barColor),
                    const SizedBox(height: 10),
                    Text(!loaded ? 'Loading…' : (n == 0 ? 'No incidents yet' : 'Nothing in this filter'),
                        style: caption.copyWith(fontSize: 14)),
                  ]),
                ),
              for (final g in groupByDay(shown, DateTime.now())) ...[
                Padding(
                  padding: const EdgeInsets.fromLTRB(20, 8, 20, 8),
                  child: Text(g.label.toUpperCase(), style: caption.copyWith(letterSpacing: 0.8)),
                ),
                for (final i in g.incidents) _IncidentTile(incident: i, frameUrl: api.frameUrl(i.id)),
              ],
            ],
          ),
        ),
      ),
    ]);
  }

  Widget _segments() {
    return Container(
      margin: const EdgeInsets.fromLTRB(14, 0, 14, 8),
      padding: const EdgeInsets.all(4),
      decoration: BoxDecoration(color: soft, borderRadius: BorderRadius.circular(14)),
      child: Row(children: [
        for (final (label, value) in _filters)
          Expanded(
            child: GestureDetector(
              onTap: () => setState(() => status = value),
              child: AnimatedContainer(
                duration: const Duration(milliseconds: 200),
                padding: const EdgeInsets.symmetric(vertical: 8),
                decoration: BoxDecoration(
                  color: status == value ? Colors.white : Colors.transparent,
                  borderRadius: BorderRadius.circular(10),
                  boxShadow: status == value ? cardShadow : null,
                ),
                child: Text(label,
                    textAlign: TextAlign.center,
                    style: TextStyle(
                      fontSize: 13,
                      fontWeight: status == value ? FontWeight.w600 : FontWeight.w400,
                      color: status == value ? ink : const Color(0xFF4B5578),
                    )),
              ),
            ),
          ),
      ]),
    );
  }

  Widget _errorBanner(String text) => Container(
        margin: const EdgeInsets.fromLTRB(14, 4, 14, 8),
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(color: dangerSoft, borderRadius: BorderRadius.circular(14)),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Icon(Icons.cloud_off_rounded, size: 18, color: danger),
          const SizedBox(width: 8),
          Expanded(
            child: Text("Can't reach the API: $text",
                maxLines: 3, overflow: TextOverflow.ellipsis,
                style: const TextStyle(fontSize: 12, color: Color(0xFFB91C1C))),
          ),
        ]),
      );
}

class _IncidentTile extends StatelessWidget {
  const _IncidentTile({required this.incident, required this.frameUrl});

  final Incident incident;
  final String frameUrl;

  @override
  Widget build(BuildContext context) {
    final i = incident;
    return Container(
      margin: const EdgeInsets.fromLTRB(14, 0, 14, 8),
      padding: const EdgeInsets.all(8),
      decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(18), boxShadow: cardShadow),
      child: Row(children: [
        ClipRRect(
          borderRadius: BorderRadius.circular(12),
          child: SizedBox(
            width: 96,
            height: 68,
            child: Image.network(frameUrl,
                fit: BoxFit.cover,
                errorBuilder: (_, _, _) => Container(
                    color: soft, child: const Icon(Icons.image_not_supported_outlined, color: muted))),
          ),
        ),
        const SizedBox(width: 12),
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(formatClock(i.createdAt), style: heading(17)),
            const SizedBox(height: 2),
            Text('Camera: ${i.cameraId}', style: caption),
          ]),
        ),
        Column(crossAxisAlignment: CrossAxisAlignment.end, children: [
          Text(i.fightProb.toStringAsFixed(2), style: heading(16)),
          const SizedBox(height: 4),
          StatusChip(i.status),
        ]),
        const SizedBox(width: 4),
      ]),
    );
  }
}
