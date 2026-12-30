import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ransomaware_mobile/api/client.dart';
import 'package:ransomaware_mobile/api/models.dart';
import 'package:ransomaware_mobile/screens/chat_screen.dart';
import 'package:ransomaware_mobile/widgets/chat_avatar.dart';

import 'api_test.dart' show sampleResult;

void main() {
  final result = AnalysisResult.fromJson(sampleResult());

  test('chat sends verdict and history, parses the reply', () async {
    late Map<String, dynamic> sent;
    final api = RansomAwareApi(
      baseUrl: Uri.parse('http://127.0.0.1:8000'),
      apiKey: 'anahtar',
      client: MockClient((req) async {
        expect(req.url.path, '/v1/chat');
        expect(req.headers['X-API-Key'], 'anahtar');
        sent = jsonDecode(req.body) as Map<String, dynamic>;
        return http.Response(
          jsonEncode({'answer': 'Açmayın.', 'remaining_questions': 9}),
          200,
          headers: {'content-type': 'application/json; charset=utf-8'},
        );
      }),
    );
    final reply = await api.chat(
      result: result,
      messages: const [ChatMessage.user('Ne yapmalıyım?')],
    );
    expect(reply.answer, 'Açmayın.');
    expect(reply.remainingQuestions, 9);
    expect(sent['sha256'], 'a' * 64);
    expect(sent['risk_level'], 'yuksek_risk');
    expect(sent['messages'], [
      {'role': 'user', 'content': 'Ne yapmalıyım?'},
    ]);
  });

  Widget app(MockClient client) => MaterialApp(
    home: ChatScreen(
      result: result,
      username: 'mehmet',
      createApi: () => RansomAwareApi(
        baseUrl: Uri.parse('http://127.0.0.1:8000'),
        client: client,
      ),
    ),
  );

  testWidgets('suggestion asks and shows the answer', (tester) async {
    var calls = 0;
    await tester.pumpWidget(
      app(
        MockClient((req) async {
          calls++;
          return http.Response.bytes(
            utf8.encode(
              jsonEncode({
                'answer': 'Yedekleri silen komut var.',
                'remaining_questions': 0,
              }),
            ),
            200,
          );
        }),
      ),
    );
    await tester.tap(find.text(ChatScreen.suggestions.first));
    await tester.pumpAndSettle();

    expect(calls, 1);
    expect(
      find.text(ChatScreen.suggestions.first),
      findsOneWidget,
    ); // soru balonu
    expect(find.text('Yedekleri silen komut var.'), findsOneWidget);
    expect(find.text('Bu dosya için soru hakkınız doldu.'), findsOneWidget);
  });

  testWidgets('each side has its own avatar', (tester) async {
    final answer = Completer<http.Response>();
    await tester.pumpWidget(app(MockClient((_) => answer.future)));
    expect(find.byType(ChatAvatar), findsNothing);

    await tester.tap(find.text(ChatScreen.suggestions.first));
    await tester.pump();
    // Cevap beklenirken asistanın simgesi "yazıyor" balonunun yanındadır.
    expect(find.text('M'), findsOneWidget);
    expect(find.text('Asistan yazıyor…'), findsOneWidget);
    expect(find.byType(ChatAvatar), findsNWidgets(2));

    answer.complete(
      http.Response.bytes(
        utf8.encode(
          jsonEncode({'answer': 'Açmayın.', 'remaining_questions': 9}),
        ),
        200,
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Asistan yazıyor…'), findsNothing);
    expect(find.byType(ChatAvatar), findsNWidgets(2));
  });

  test('initial follows Turkish capital letters', () {
    expect(ChatAvatar.initialOf('mehmet'), 'M');
    expect(ChatAvatar.initialOf('ibrahim'), 'İ');
    expect(ChatAvatar.initialOf(''), '?');
  });

  testWidgets('the answer flows in and a new question completes it', (
    tester,
  ) async {
    final answer = List.generate(60, (i) => 'kelime$i').join(' ');
    var calls = 0;
    await tester.pumpWidget(
      app(
        MockClient(
          (_) async => ++calls == 1
              ? http.Response.bytes(
                  utf8.encode(
                    jsonEncode({'answer': answer, 'remaining_questions': 9}),
                  ),
                  200,
                )
              : throw http.ClientException('kapalı'),
        ),
      ),
    );
    await tester.tap(find.text(ChatScreen.suggestions.first));
    await tester.pump();
    await tester.pump();
    await tester.pump(const Duration(seconds: 2));

    String shown() => tester
        .widgetList<SelectableText>(find.byType(SelectableText))
        .map((t) => t.data!)
        .firstWhere((t) => t.startsWith('kelime'));
    final early = shown();
    expect(early.length, lessThan(answer.length));
    expect('$answer '.startsWith('$early '), isTrue); // kelime bölünmez
    await tester.pump(const Duration(seconds: 1));
    expect(shown().length, greaterThan(early.length));

    await tester.enterText(find.byType(TextField), 'Peki?');
    await tester.tap(find.byTooltip('Gönder'));
    await tester.pump();
    expect(shown(), answer);
    await tester.pumpAndSettle();
    expect(shown(), answer);
  });

  testWidgets('closing the chat without a question is fine', (tester) async {
    await tester.pumpWidget(
      app(MockClient((_) async => http.Response('{}', 500))),
    );
    await tester.pumpWidget(const SizedBox());
    expect(tester.takeException(), isNull);
  });

  testWidgets('failed question is put back into the input', (tester) async {
    await tester.pumpWidget(
      app(
        MockClient(
          (req) async => http.Response.bytes(
            utf8.encode(
              jsonEncode({'detail': 'Asistan şu an yanıt veremedi.'}),
            ),
            502,
          ),
        ),
      ),
    );
    await tester.enterText(find.byType(TextField), 'Neden riskli?');
    await tester.tap(find.byTooltip('Gönder'));
    await tester.pumpAndSettle();

    expect(find.text('Asistan şu an yanıt veremedi.'), findsOneWidget);
    final field = tester.widget<TextField>(find.byType(TextField));
    expect(field.controller!.text, 'Neden riskli?');
  });
}
