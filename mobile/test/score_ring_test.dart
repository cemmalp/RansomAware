import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:ransomaware_mobile/api/models.dart';
import 'package:ransomaware_mobile/widgets/result_view.dart';
import 'package:ransomaware_mobile/widgets/score_ring.dart';

import 'api_test.dart' show sampleResult;

void main() {
  Future<void> show(WidgetTester tester, Map<String, dynamic> json) async {
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: ResultView(result: AnalysisResult.fromJson(json)),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
  }

  testWidgets('shows the score inside the ring', (tester) async {
    await show(tester, sampleResult());
    expect(
      find.descendant(of: find.byType(ScoreRing), matching: find.text('93')),
      findsOneWidget,
    );
    expect(find.bySemanticsLabel(RegExp('üzerinden 93')), findsOneWidget);
  });

  testWidgets('old history records without a score still open', (tester) async {
    await show(tester, sampleResult()..remove('risk_score'));
    expect(find.byType(ScoreRing), findsNothing);
    expect(find.text('Yüksek Risk'), findsOneWidget);
  });
}
