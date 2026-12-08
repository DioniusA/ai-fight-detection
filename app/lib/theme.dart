// Светлая тема Fight Cam: цвета, шрифты (Manrope — заголовки, Inter — текст) и общие мелкие виджеты.
import 'package:flutter/material.dart';

const bg = Color(0xFFF6F7FB);
const ink = Color(0xFF0F1633);
const muted = Color(0xFF6B7499);
const soft = Color(0xFFE6E9F3);
const indigo = Color(0xFF4338CA);
const indigoSoft = Color(0xFFE0E7FF);
const barColor = Color(0xFFC7D2FE);
const danger = Color(0xFFDC2626);
const dangerSoft = Color(0xFFFEE2E2);
const amber = Color(0xFFF59E0B);
const ok = Color(0xFF16A34A);

/// Порог backend'а: клип с p >= 0.5 считается дракой (только для отображения).
const fightThreshold = 0.5;

/// Manrope — variable-шрифт: толщину задаём осью wght, а не FontWeight.
TextStyle heading(double size, {double weight = 800, Color color = ink}) => TextStyle(
      fontFamily: 'Manrope',
      fontSize: size,
      color: color,
      fontWeight: FontWeight.w700,
      fontVariations: [FontVariation.weight(weight)],
    );

const caption = TextStyle(fontSize: 12, color: muted);

final cardShadow = [
  BoxShadow(color: ink.withValues(alpha: 0.06), blurRadius: 10, offset: const Offset(0, 2)),
];

ThemeData buildTheme() => ThemeData(
      useMaterial3: true,
      fontFamily: 'Inter',
      scaffoldBackgroundColor: bg,
      colorScheme: ColorScheme.fromSeed(
          seedColor: indigo, surface: bg, primary: indigo, error: danger),
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: Colors.white,
        indicatorColor: indigoSoft,
        surfaceTintColor: Colors.transparent,
        height: 68,
        iconTheme: WidgetStateProperty.resolveWith((s) => IconThemeData(
            color: s.contains(WidgetState.selected) ? indigo : const Color(0xFF8A93B4))),
        labelTextStyle: WidgetStateProperty.resolveWith((s) => TextStyle(
            fontSize: 12,
            fontWeight: s.contains(WidgetState.selected) ? FontWeight.w600 : FontWeight.w400,
            color: s.contains(WidgetState.selected) ? ink : const Color(0xFF8A93B4))),
      ),
    );

/// Белая квадратная кнопка в шапке экрана (настройки, обновить).
class HeaderButton extends StatelessWidget {
  const HeaderButton({super.key, required this.icon, required this.onTap, this.tooltip});

  final IconData icon;
  final VoidCallback? onTap;
  final String? tooltip;

  @override
  Widget build(BuildContext context) {
    return Tooltip(
      message: tooltip ?? '',
      child: Material(
        color: Colors.white,
        borderRadius: BorderRadius.circular(12),
        elevation: 0,
        child: InkWell(
          borderRadius: BorderRadius.circular(12),
          onTap: onTap,
          child: Container(
            width: 42,
            height: 42,
            decoration: BoxDecoration(borderRadius: BorderRadius.circular(12), boxShadow: cardShadow),
            child: Icon(icon, size: 20, color: onTap == null ? soft : const Color(0xFF4B5578)),
          ),
        ),
      ),
    );
  }
}

/// Шапка экрана: крупный заголовок, строка статуса и кнопка справа.
class ScreenHeader extends StatelessWidget {
  const ScreenHeader({super.key, required this.title, required this.subtitle, required this.action});

  final String title;
  final Widget subtitle;
  final Widget action;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(20, 12, 16, 14),
      child: Row(children: [
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(title, style: heading(26)),
            const SizedBox(height: 2),
            subtitle,
          ]),
        ),
        action,
      ]),
    );
  }
}

/// Плашка статуса инцидента: new / confirmed / false alarm.
class StatusChip extends StatelessWidget {
  const StatusChip(this.status, {super.key});

  final String status;

  @override
  Widget build(BuildContext context) {
    final (label, fg, bgc) = switch (status) {
      'confirmed' => ('Confirmed', const Color(0xFFB91C1C), dangerSoft),
      'false_alarm' => ('False alarm', const Color(0xFF4B5563), const Color(0xFFE5E7EB)),
      _ => ('New', const Color(0xFFB45309), const Color(0xFFFEF3C7)),
    };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 3),
      decoration: BoxDecoration(color: bgc, borderRadius: BorderRadius.circular(10)),
      child: Text(label, style: TextStyle(fontSize: 11, fontWeight: FontWeight.w600, color: fg)),
    );
  }
}
