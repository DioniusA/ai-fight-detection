// Fight Cam: камера пишет клипы ~2.5 с и шлёт их на POST /clips, пока включена запись;
// вкладка «History» — инциденты из GET /incidents.
// Адрес API: --dart-define=API_URL=http://<IP ПК в Wi-Fi>:8000, можно поправить в поле на экране камеры.
import 'dart:async';
import 'dart:io';

import 'package:camera/camera.dart';
import 'package:flutter/material.dart';

import 'api.dart';

const defaultApiUrl =
    String.fromEnvironment('API_URL', defaultValue: 'http://192.168.0.4:8000');
const clipDuration = Duration(milliseconds: 2500);
const maxPendingUploads = 3; // сеть не успевает — лишние клипы выбрасываем, а не копим

void main() => runApp(const FightCamApp());

class FightCamApp extends StatefulWidget {
  const FightCamApp({super.key});

  @override
  State<FightCamApp> createState() => _FightCamAppState();
}

class _FightCamAppState extends State<FightCamApp> {
  final apiUrl = ValueNotifier(defaultApiUrl);
  int tab = 0;

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Fight Cam',
      theme: ThemeData(colorSchemeSeed: Colors.red, useMaterial3: true),
      home: Scaffold(
        body: SafeArea(
          child: IndexedStack(index: tab, children: [
            CameraScreen(apiUrl: apiUrl),
            HistoryScreen(apiUrl: apiUrl, visible: tab == 1),
          ]),
        ),
        bottomNavigationBar: NavigationBar(
          selectedIndex: tab,
          onDestinationSelected: (i) => setState(() => tab = i),
          destinations: const [
            NavigationDestination(icon: Icon(Icons.videocam), label: 'Camera'),
            NavigationDestination(icon: Icon(Icons.history), label: 'History'),
          ],
        ),
      ),
    );
  }
}

class CameraScreen extends StatefulWidget {
  const CameraScreen({super.key, required this.apiUrl});

  final ValueNotifier<String> apiUrl;

  @override
  State<CameraScreen> createState() => _CameraScreenState();
}

class _CameraScreenState extends State<CameraScreen> {
  CameraController? controller;
  String? error;
  bool recording = false;
  int pending = 0;
  int sent = 0;
  int dropped = 0;
  String lastResult = '—';
  late final urlField = TextEditingController(text: widget.apiUrl.value);

  @override
  void initState() {
    super.initState();
    _initCamera();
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
      setState(() => error = 'Camera: $e');
    }
  }

  @override
  void dispose() {
    recording = false;
    controller?.dispose();
    urlField.dispose();
    super.dispose();
  }

  Future<void> _toggle() async {
    if (recording) {
      setState(() => recording = false);
      return;
    }
    widget.apiUrl.value = urlField.text.trim();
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
        setState(() {
          recording = false;
          error = 'Recording: $e';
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
        lastResult = 'p = ${result.fightProb.toStringAsFixed(2)}, '
            'streak ${result.streak}';
      });
      if (result.incident != null) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          backgroundColor: Colors.red,
          content: Text('Fight detected, p = '
              '${result.incident!.fightProb.toStringAsFixed(2)}'),
        ));
      }
    } catch (e) {
      if (mounted) setState(() => lastResult = 'Error: $e');
    } finally {
      File(path).delete().ignore();
      if (mounted) setState(() => pending--);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = controller;
    return Column(children: [
      Padding(
        padding: const EdgeInsets.all(8),
        child: TextField(
          controller: urlField,
          enabled: !recording,
          decoration: const InputDecoration(
              labelText: 'API URL', border: OutlineInputBorder(), isDense: true),
          keyboardType: TextInputType.url,
        ),
      ),
      Expanded(
        child: c != null && c.value.isInitialized
            ? Center(child: CameraPreview(c))
            : Center(child: Text(error ?? 'Starting camera…')),
      ),
      Padding(
        padding: const EdgeInsets.all(8),
        child: Column(children: [
          Text('Last clip: $lastResult', maxLines: 3, overflow: TextOverflow.ellipsis),
          Text('Sent $sent · uploading $pending · dropped $dropped'),
          if (error != null && c != null) Text(error!, style: const TextStyle(color: Colors.red)),
          const SizedBox(height: 8),
          FilledButton.icon(
            onPressed: c == null ? null : _toggle,
            icon: Icon(recording ? Icons.stop : Icons.fiber_manual_record),
            label: Text(recording ? 'Stop' : 'Start recording'),
            style: FilledButton.styleFrom(
                backgroundColor: recording ? Colors.grey : Colors.red),
          ),
        ]),
      ),
    ]);
  }
}

class HistoryScreen extends StatefulWidget {
  const HistoryScreen({super.key, required this.apiUrl, required this.visible});

  final ValueNotifier<String> apiUrl;
  final bool visible;

  @override
  State<HistoryScreen> createState() => _HistoryScreenState();
}

class _HistoryScreenState extends State<HistoryScreen> {
  List<Incident> incidents = [];
  String? error;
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
          error = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => error = '$e');
    }
  }

  Color _statusColor(String status) => switch (status) {
        'confirmed' => Colors.red,
        'false_alarm' => Colors.grey,
        _ => Colors.orange,
      };

  @override
  Widget build(BuildContext context) {
    final api = FightApi(widget.apiUrl.value);
    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(children: [
        if (error != null)
          Padding(
            padding: const EdgeInsets.all(8),
            child: Text(error!, style: const TextStyle(color: Colors.red)),
          ),
        if (incidents.isEmpty && error == null)
          const Padding(
              padding: EdgeInsets.all(24),
              child: Center(child: Text('No incidents yet'))),
        for (final i in incidents)
          Card(
            margin: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
            child: Row(children: [
              SizedBox(
                width: 140,
                height: 100,
                child: Image.network(api.frameUrl(i.id),
                    fit: BoxFit.cover,
                    errorBuilder: (_, _, _) => const Icon(Icons.broken_image)),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(formatLocalTime(i.createdAt),
                      style: const TextStyle(fontWeight: FontWeight.bold)),
                  Text('Camera: ${i.cameraId}'),
                  Text('p = ${i.fightProb.toStringAsFixed(2)}'),
                  Text(statusLabels[i.status] ?? i.status,
                      style: TextStyle(color: _statusColor(i.status))),
                ]),
              ),
            ]),
          ),
      ]),
    );
  }
}
