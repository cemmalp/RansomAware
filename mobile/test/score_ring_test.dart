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

  testWidgets('shows the four score ranges', (tester) async {
    await show(tester, sampleResult());
    for (final range in ['1-45', '46-65', '66-80', '81-100']) {
      expect(find.textContaining('\n$range'), findsOneWidget);
    }
  });

  test('scores saved with the old ranges still match their verdict', () {
    int? score(String risk, int saved) => AnalysisResult.fromJson({
      ...sampleResult(risk: risk),
      'risk_score': saved,
    }).riskScore;
    expect(score('belirsiz', 40), 46);
    expect(score('supheli', 59), 66);
    expect(score('yuksek_risk', 80), 81);
    expect(score('guvenli', 5), 5);
  });

  testWidgets('old history records without a score still open', (tester) async {
    await show(tester, sampleResult()..remove('risk_score'));
    expect(find.byType(ScoreRing), findsNothing);
    expect(find.text('Yüksek Risk'), findsOneWidget);
  });
}
