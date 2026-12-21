import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ransomaware_mobile/widgets/turtle_progress.dart';

void main() {
  final turtle = find.descendant(
    of: find.byType(TurtleProgress),
    matching: find.byWidgetPredicate(
      (w) => w is CustomPaint && w.size == const Size(34, 18),
    ),
  );

  Future<void> show(WidgetTester tester, TurtleProgress progress) =>
      tester.pumpWidget(MaterialApp(home: Scaffold(body: progress)));

  testWidgets('walks from left to right together with the bar', (tester) async {
    await show(tester, const TurtleProgress(value: 0));
    await tester.pump(const Duration(milliseconds: 500));
    expect(tester.getTopLeft(turtle).dx, closeTo(0, 0.1));

    await show(tester, const TurtleProgress(value: 0.5));
    await tester.pump(const Duration(milliseconds: 500));
    expect(tester.getCenter(turtle).dx, closeTo(400, 2));

    // Tarama bitince sağ uçta durur; animasyon kalmadığı için ekran durulur.
    await show(tester, const TurtleProgress(value: 1, walking: false));
    await tester.pumpAndSettle();
    expect(tester.getTopRight(turtle).dx, closeTo(800, 2));
  });

  testWidgets('keeps walking when the duration is unknown', (tester) async {
    await show(tester, const TurtleProgress());
    await tester.pump(const Duration(seconds: 1));
    final before = tester.getTopLeft(turtle).dx;
    await tester.pump(const Duration(seconds: 1));
    expect(tester.getTopLeft(turtle).dx, greaterThan(before));
  });
}
