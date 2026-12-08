// Fight Cam: вкладка «Camera» пишет клипы ~2.5 с и шлёт их на POST /clips, пока включён мониторинг;
// вкладка «History» — инциденты из GET /incidents.
// Адрес API: --dart-define=API_URL=http://<адрес ПК>:8010, можно поправить в настройках на экране камеры.
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'camera_screen.dart';
import 'history_screen.dart';
import 'theme.dart';

const defaultApiUrl =
    String.fromEnvironment('API_URL', defaultValue: 'http://192.168.0.4:8010');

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
      debugShowCheckedModeBanner: false,
      theme: buildTheme(),
      home: AnnotatedRegion<SystemUiOverlayStyle>(
        value: SystemUiOverlayStyle.dark.copyWith(
          statusBarColor: Colors.transparent,
          systemNavigationBarColor: Colors.white,
          systemNavigationBarIconBrightness: Brightness.dark,
        ),
        child: Scaffold(
          body: SafeArea(
            bottom: false,
            child: IndexedStack(index: tab, children: [
              CameraScreen(apiUrl: apiUrl),
              HistoryScreen(apiUrl: apiUrl, visible: tab == 1),
            ]),
          ),
          bottomNavigationBar: DecoratedBox(
            decoration: const BoxDecoration(border: Border(top: BorderSide(color: Color(0xFFECEEF5)))),
            child: NavigationBar(
              selectedIndex: tab,
              onDestinationSelected: (i) => setState(() => tab = i),
              destinations: const [
                NavigationDestination(icon: Icon(Icons.videocam_rounded), label: 'Camera'),
                NavigationDestination(icon: Icon(Icons.history_rounded), label: 'History'),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
