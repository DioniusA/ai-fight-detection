// Экран Camera: задняя камера пишет клипы ~2.5 с и шлёт их на POST /clips, пока включён мониторинг.
import 'dart:async';
import 'dart:io';

import 'package:camera/camera.dart';
import 'package:flutter/material.dart';

import 'api.dart';
import 'theme.dart';

const clipDuration = Duration(milliseconds: 2500);
const maxPendingUploads = 3; // сеть не успевает — лишние клипы выбрасываем, а не копим
const recentClips = 10; // столбиков p на графике
const alertVisibleFor = Duration(seconds: 10);

class CameraScreen extends StatefulWidget {
  const CameraScreen({super.key, required this.apiUrl});

  final ValueNotifier<String> apiUrl;

  @override
  State<CameraScreen> createState() => _CameraScreenState();
}

class _CameraScreenState extends State<CameraScreen> {
  CameraController? controller;
  String? cameraError;
  bool recording = false;
  int pending = 0;
  int sent = 0;
  int dropped = 0;
  final probs = <double>[];
  String? lastError;
  bool? apiOnline; // null — ещё не проверяли
  final stopwatch = Stopwatch();
  Timer? ticker;
  Incident? alert;
  Timer? alertTimer;

  @override
  void initState() {
    super.initState();
    _initCamera();
    _checkApi();
  }

  Future<void> _initCamera() async {
    try {
      final cameras = await availableCameras();
      final back = cameras.firstWhere(
          (c) => c.lensDirection == CameraLensDirection.back,
          orElse: () => cameras.first);
      final c = CameraController(back, ResolutionPreset.medium, enableAudio: false);
      await c.initialize();
      setState(() => controller = c);
    } catch (e) {
      setState(() => cameraError = 'Camera: $e');
    }
  }

  /// Доступность API до начала записи: лёгкий GET /incidents?limit=1.
  Future<void> _checkApi() async {
    try {
      await FightApi(widget.apiUrl.value).incidents(limit: 1);
      if (mounted) setState(() => apiOnline = true);
    } catch (_) {
      if (mounted) setState(() => apiOnline = false);
    }
  }

  @override
  void dispose() {
    recording = false;
    ticker?.cancel();
    alertTimer?.cancel();
    controller?.dispose();
    super.dispose();
  }

  Future<void> _toggle() async {
    if (recording) {
      ticker?.cancel();
      stopwatch.stop();
      setState(() => recording = false);
      return;
    }
    stopwatch
      ..reset()
      ..start();
    ticker = Timer.periodic(const Duration(seconds: 1), (_) => setState(() {}));
    setState(() => recording = true);
    _recordLoop();
  }

  /// Клип за клипом, пока recording: запись clipDuration -> стоп -> отправка в фоне -> следующий клип.
  Future<void> _recordLoop() async {
    final c = controller!;
    while (recording && mounted) {
      try {
        await c.startVideoRecording();
        await Future.delayed(clipDuration);
        final file = await c.stopVideoRecording();
        _upload(file.path);
      } catch (e) {
        ticker?.cancel();
        stopwatch.stop();
        setState(() {
          recording = false;
          lastError = 'Recording: $e';
        });
      }
    }
  }

  Future<void> _upload(String path) async {
    if (pending >= maxPendingUploads) {
      setState(() => dropped++);
      File(path).delete().ignore();
      return;
    }
    setState(() => pending++);
    try {
      final result = await FightApi(widget.apiUrl.value).postClip(path);
      if (!mounted) return;
      setState(() {
        sent++;
        pushRecent(probs, result.fightProb, recentClips);
        lastError = null;
        apiOnline = true;
      });
      if (result.incident != null) _showAlert(result.incident!);
    } catch (e) {
      if (mounted) {
        setState(() {
          lastError = '$e';
          apiOnline = false;
        });
      }
    } finally {
      File(path).delete().ignore();
      if (mounted) setState(() => pending--);
    }
  }

  void _showAlert(Incident incident) {
    alertTimer?.cancel();
    setState(() => alert = incident);
    alertTimer = Timer(alertVisibleFor, _hideAlert);
  }

  void _hideAlert() {
    alertTimer?.cancel();
    if (mounted) setState(() => alert = null);
  }

  Future<void> _openSettings() async {
    final field = TextEditingController(text: widget.apiUrl.value);
    final url = await showModalBottomSheet<String>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.white,
      shape: const RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(28))),
      builder: (ctx) => Padding(
        padding: EdgeInsets.fromLTRB(20, 20, 20, 20 + MediaQuery.of(ctx).viewInsets.bottom),
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('Settings', style: heading(20)),
          const SizedBox(height: 4),
          Text(recording ? 'Stop monitoring to change the API address.' : 'Backend address, e.g. http://100.101.134.98:8010',
              style: caption),
          const SizedBox(height: 16),
          TextField(
            controller: field,
            enabled: !recording,
            keyboardType: TextInputType.url,
            decoration: InputDecoration(
              labelText: 'API URL',
              filled: true,
              fillColor: bg,
              border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
            ),
          ),
          const SizedBox(height: 16),
          SizedBox(
            width: double.infinity,
            height: 50,
            child: FilledButton(
              style: FilledButton.styleFrom(backgroundColor: ink, shape: const StadiumBorder()),
              onPressed: recording ? null : () => Navigator.pop(ctx, field.text.trim()),
              child: const Text('Save', style: TextStyle(fontWeight: FontWeight.w600)),
            ),
          ),
        ]),
      ),
    );
    field.dispose();
    if (url != null && url.isNotEmpty && url != widget.apiUrl.value) {
      widget.apiUrl.value = url;
      setState(() => apiOnline = null);
      _checkApi();
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = controller;
    final (dotColor, apiText) = switch (apiOnline) {
      true => (ok, 'API online'),
      false => (danger, 'API offline'),
      null => (muted, 'API …'),
    };
    return Stack(children: [
      Column(children: [
        ScreenHeader(
          title: 'Fight Cam',
          subtitle: Row(children: [
            Container(width: 8, height: 8, decoration: BoxDecoration(color: dotColor, shape: BoxShape.circle)),
            const SizedBox(width: 6),
            Text('${recording ? 'Monitoring' : 'Idle'} · $apiText', style: caption.copyWith(fontSize: 13)),
          ]),
          action: HeaderButton(icon: Icons.settings_outlined, onTap: _openSettings, tooltip: 'Settings'),
        ),
        Expanded(child: _preview(c)),
        _statsCard(),
        Padding(
          padding: const EdgeInsets.fromLTRB(14, 14, 14, 14),
          child: SizedBox(
            width: double.infinity,
            height: 56,
            child: FilledButton(
              onPressed: c == null ? null : _toggle,
              style: FilledButton.styleFrom(
                  backgroundColor: recording ? ink : danger, shape: const StadiumBorder()),
              child: Row(mainAxisAlignment: MainAxisAlignment.center, children: [
                Container(
                  width: 14,
                  height: 14,
                  decoration: BoxDecoration(
                    color: recording ? danger : Colors.white,
                    borderRadius: BorderRadius.circular(recording ? 3 : 7),
                  ),
                ),
                const SizedBox(width: 10),
                Text(recording ? 'Stop monitoring' : 'Start monitoring',
                    style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600)),
              ]),
            ),
          ),
        ),
      ]),
      _alertSheet(),
    ]);
  }

  Widget _preview(CameraController? c) {
    final ready = c != null && c.value.isInitialized;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 14),
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 250),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(28),
          border: Border.all(color: alert != null ? danger : Colors.transparent, width: 4),
          boxShadow: [BoxShadow(color: ink.withValues(alpha: 0.18), blurRadius: 30, offset: const Offset(0, 10))],
        ),
        child: ClipRRect(
          borderRadius: BorderRadius.circular(24),
          child: Container(
            color: ink,
            child: Stack(fit: StackFit.expand, children: [
              if (ready)
                FittedBox(
                  fit: BoxFit.cover,
                  clipBehavior: Clip.hardEdge,
                  child: SizedBox(
                    // previewSize — в альбомной ориентации, экран — портрет
                    width: c.value.previewSize!.height,
                    height: c.value.previewSize!.width,
                    child: CameraPreview(c),
                  ),
                )
              else
                Center(
                  child: Text(cameraError ?? 'Starting camera…',
                      textAlign: TextAlign.center, style: const TextStyle(color: Colors.white70)),
                ),
              const Padding(padding: EdgeInsets.all(14), child: CustomPaint(painter: _ViewfinderPainter())),
              Align(
                alignment: Alignment.topCenter,
                child: Padding(padding: const EdgeInsets.only(top: 18), child: _recPill()),
              ),
            ]),
          ),
        ),
      ),
    );
  }

  Widget _recPill() {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 5),
      decoration: BoxDecoration(color: Colors.black.withValues(alpha: 0.55), borderRadius: BorderRadius.circular(12)),
      child: Row(mainAxisSize: MainAxisSize.min, children: [
        Container(
          width: 8,
          height: 8,
          decoration: BoxDecoration(color: recording ? const Color(0xFFEF4444) : Colors.white54, shape: BoxShape.circle),
        ),
        const SizedBox(width: 6),
        Text(recording ? 'REC ${formatElapsed(stopwatch.elapsed)}' : 'Ready',
            style: const TextStyle(color: Colors.white, fontSize: 12, fontWeight: FontWeight.w600)),
      ]),
    );
  }

  Widget _statsCard() {
    final last = probs.isEmpty ? null : probs.last;
    return Container(
      margin: const EdgeInsets.fromLTRB(14, 14, 14, 0),
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 14),
      decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(22), boxShadow: cardShadow),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          const Expanded(child: Text('Last clips · p(fight)', style: caption)),
          Text(last == null ? '—' : last.toStringAsFixed(2),
              style: heading(15, color: last != null && last >= fightThreshold ? danger : ink)),
        ]),
        const SizedBox(height: 10),
        SizedBox(height: 52, child: CustomPaint(size: Size.infinite, painter: _ProbBarsPainter(probs))),
        const SizedBox(height: 10),
        Row(children: [
          _num(sent, 'sent'),
          const SizedBox(width: 8),
          _num(pending, 'uploading'),
          const SizedBox(width: 8),
          _num(dropped, 'dropped'),
        ]),
        if (lastError != null) ...[
          const SizedBox(height: 8),
          Text(lastError!, maxLines: 2, overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontSize: 11, color: danger)),
        ],
      ]),
    );
  }

  Widget _num(int value, String label) => Expanded(
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
          decoration: BoxDecoration(color: bg, borderRadius: BorderRadius.circular(14)),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('$value', style: heading(18)),
            Text(label.toUpperCase(), style: caption.copyWith(fontSize: 10, letterSpacing: 0.5)),
          ]),
        ),
      );

  Widget _alertSheet() {
    final a = alert;
    return Positioned(
      left: 0,
      right: 0,
      bottom: 0,
      child: AnimatedSlide(
        offset: a == null ? const Offset(0, 1.2) : Offset.zero,
        duration: const Duration(milliseconds: 300),
        curve: Curves.easeOutCubic,
        child: GestureDetector(
          onTap: _hideAlert,
          child: Container(
            padding: const EdgeInsets.fromLTRB(20, 10, 20, 20),
            decoration: BoxDecoration(
              color: Colors.white,
              borderRadius: const BorderRadius.vertical(top: Radius.circular(28)),
              boxShadow: [BoxShadow(color: ink.withValues(alpha: 0.3), blurRadius: 40, offset: const Offset(0, -10))],
            ),
            child: a == null
                ? const SizedBox(height: 150)
                : Column(mainAxisSize: MainAxisSize.min, children: [
                    Container(width: 40, height: 4, decoration: BoxDecoration(color: soft, borderRadius: BorderRadius.circular(2))),
                    const SizedBox(height: 14),
                    Row(children: [
                      Container(
                        width: 52,
                        height: 52,
                        decoration: BoxDecoration(color: dangerSoft, borderRadius: BorderRadius.circular(16)),
                        child: const Icon(Icons.warning_rounded, color: danger, size: 30),
                      ),
                      const SizedBox(width: 14),
                      Expanded(
                        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                          Text('Fight detected', style: heading(20)),
                          Text('${formatClock(a.createdAt)} · camera: ${a.cameraId}', style: caption),
                        ]),
                      ),
                      Text(a.fightProb.toStringAsFixed(2), style: heading(34, color: danger)),
                    ]),
                    const SizedBox(height: 14),
                    Container(
                      width: double.infinity,
                      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
                      decoration: BoxDecoration(color: bg, borderRadius: BorderRadius.circular(14)),
                      child: const Row(children: [
                        Icon(Icons.check_circle_rounded, size: 16, color: ok),
                        SizedBox(width: 8),
                        Expanded(
                          child: Text('Alert video sent to Telegram. Confirm or dismiss it there.',
                              style: TextStyle(fontSize: 12, color: Color(0xFF4B5578))),
                        ),
                      ]),
                    ),
                  ]),
          ),
        ),
      ),
    );
  }
}

/// Уголки видоискателя поверх превью.
class _ViewfinderPainter extends CustomPainter {
  const _ViewfinderPainter();

  @override
  void paint(Canvas canvas, Size size) {
    const l = 26.0, r = 8.0;
    final p = Paint()
      ..color = Colors.white.withValues(alpha: 0.9)
      ..style = PaintingStyle.stroke
      ..strokeWidth = 3
      ..strokeCap = StrokeCap.round;
    void corner(double x, double y, double dx, double dy) {
      canvas.drawPath(
        Path()
          ..moveTo(x, y + dy * l)
          ..lineTo(x, y + dy * r)
          ..quadraticBezierTo(x, y, x + dx * r, y)
          ..lineTo(x + dx * l, y),
        p,
      );
    }

    corner(0, 0, 1, 1);
    corner(size.width, 0, -1, 1);
    corner(0, size.height, 1, -1);
    corner(size.width, size.height, -1, -1);
  }

  @override
  bool shouldRepaint(_ViewfinderPainter old) => false;
}

/// Столбики p последних клипов и пунктир порога; клипы выше порога — красные.
class _ProbBarsPainter extends CustomPainter {
  _ProbBarsPainter(List<double> probs) : probs = List.of(probs);

  final List<double> probs;

  @override
  void paint(Canvas canvas, Size size) {
    const gap = 5.0;
    final w = (size.width - gap * (recentClips - 1)) / recentClips;
    for (var i = 0; i < recentClips; i++) {
      final slot = i - (recentClips - probs.length); // новые клипы — справа
      final p = slot >= 0 ? probs[slot].clamp(0.0, 1.0) : 0.0;
      final h = slot >= 0 ? (size.height * p).clamp(4.0, size.height) : 4.0;
      final paint = Paint()
        ..color = slot < 0 ? soft : (p >= fightThreshold ? danger : barColor);
      final x = i * (w + gap);
      canvas.drawRRect(
        RRect.fromRectAndCorners(Rect.fromLTWH(x, size.height - h, w, h),
            topLeft: const Radius.circular(4), topRight: const Radius.circular(4),
            bottomLeft: const Radius.circular(2), bottomRight: const Radius.circular(2)),
        paint,
      );
    }
    final y = size.height * (1 - fightThreshold);
    final dash = Paint()
      ..color = amber
      ..strokeWidth = 1.5;
    for (double x = 0; x < size.width; x += 8) {
      canvas.drawLine(Offset(x, y), Offset(x + 4, y), dash);
    }
  }

  @override
  bool shouldRepaint(_ProbBarsPainter old) => true;
}
