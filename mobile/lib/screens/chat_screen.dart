import 'package:flutter/material.dart';

import '../api/client.dart';
import '../api/models.dart';
import '../widgets/result_view.dart';

/// Taranmış bir dosya hakkında asistanla sohbet.
///
/// Asistan yalnızca sunucudaki kanıtı okur; kararı değiştiremez, dosyaya dokunamaz.
class ChatScreen extends StatefulWidget {
  const ChatScreen({super.key, required this.result, required this.createApi});

  final AnalysisResult result;
  final RansomAwareApi Function() createApi;

  static const suggestions = [
    'Bu dosya neden böyle değerlendirildi?',
    'Ne yapmalıyım?',
    'Bulgular ne anlama geliyor?',
  ];

  @override
  State<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends State<ChatScreen> {
  final _messages = <ChatMessage>[];
  final _input = TextEditingController();
  final _scroll = ScrollController();
  bool _busy = false;
  String? _error;
  int? _remaining;

  static const _maxChars = 600;

  @override
  void dispose() {
    _input.dispose();
    _scroll.dispose();
    super.dispose();
  }

  Future<void> _send(String text) async {
    final question = text.trim();
    if (question.isEmpty || _busy || _remaining == 0) return;
    setState(() {
      _messages.add(ChatMessage.user(question));
      _busy = true;
      _error = null;
      _input.clear();
    });
    _scrollToEnd();
    final api = widget.createApi();
    try {
      final reply = await api.chat(
        result: widget.result,
        messages: List.of(_messages),
      );
      if (!mounted) return;
      setState(() {
        _messages.add(ChatMessage.assistant(reply.answer));
        _remaining = reply.remainingQuestions;
      });
    } on ApiException catch (e) {
      if (mounted) {
        setState(() {
          _messages.removeLast(); // yanıtsız soru geçmişte kalmasın
          _input.text = question;
          _error = e.message;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          _messages.removeLast();
          _input.text = question;
          _error = 'Beklenmeyen bir hata oluştu. Tekrar deneyin.';
        });
      }
    } finally {
      api.close();
      if (mounted) setState(() => _busy = false);
      _scrollToEnd();
    }
  }

  void _scrollToEnd() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scroll.hasClients) {
        _scroll.animateTo(
          _scroll.position.maxScrollExtent,
          duration: const Duration(milliseconds: 200),
          curve: Curves.easeOut,
        );
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final style = RiskStyle.of(widget.result.riskLevel);
    final outOfQuestions = _remaining == 0;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Dosyayı sor'),
        bottom: PreferredSize(
          preferredSize: const Size.fromHeight(28),
          child: Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Icon(style.icon, color: style.color, size: 18),
                const SizedBox(width: 6),
                Flexible(
                  child: Text(
                    '${widget.result.riskLevel.label} · ${widget.result.fileName}',
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
      body: SafeArea(
        child: Column(
          children: [
            Expanded(
              child: ListView(
                controller: _scroll,
                padding: const EdgeInsets.all(16),
                children: [
                  Text(
                    'Asistan bu dosyanın tarama kanıtına bakarak cevap verir. '
                    'Kararı değiştiremez; yalnızca açıklar.',
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: theme.hintColor,
                    ),
                  ),
                  const SizedBox(height: 12),
                  if (_messages.isEmpty)
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        for (final s in ChatScreen.suggestions)
                          ActionChip(
                            label: Text(s),
                            onPressed: _busy ? null : () => _send(s),
                          ),
                      ],
                    ),
                  for (final m in _messages) _Bubble(message: m),
                  if (_busy)
                    const Padding(
                      padding: EdgeInsets.symmetric(vertical: 8),
                      child: Text('Asistan yazıyor…'),
                    ),
                  if (_error != null)
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 8),
                      child: Text(
                        _error!,
                        style: TextStyle(color: theme.colorScheme.error),
                      ),
                    ),
                ],
              ),
            ),
            if (_remaining != null)
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 16),
                child: Text(
                  outOfQuestions
                      ? 'Bu dosya için soru hakkınız doldu.'
                      : 'Kalan soru hakkı: $_remaining',
                  style: theme.textTheme.bodySmall,
                ),
              ),
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 8, 8, 8),
              child: Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _input,
                      enabled: !_busy && !outOfQuestions,
                      maxLength: _maxChars,
                      minLines: 1,
                      maxLines: 4,
                      textInputAction: TextInputAction.send,
                      onSubmitted: _send,
                      decoration: const InputDecoration(
                        hintText: 'Sorunuzu yazın',
                        counterText: '',
                        border: OutlineInputBorder(),
                      ),
                    ),
                  ),
                  IconButton(
                    tooltip: 'Gönder',
                    icon: const Icon(Icons.send),
                    onPressed: _busy || outOfQuestions
                        ? null
                        : () => _send(_input.text),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _Bubble extends StatelessWidget {
  const _Bubble({required this.message});

  final ChatMessage message;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final mine = message.fromUser;
    return Align(
      alignment: mine ? Alignment.centerRight : Alignment.centerLeft,
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 4),
        padding: const EdgeInsets.all(12),
        constraints: BoxConstraints(
          maxWidth: MediaQuery.sizeOf(context).width * 0.8,
        ),
        decoration: BoxDecoration(
          color: mine ? scheme.primaryContainer : scheme.surfaceContainerHigh,
          borderRadius: BorderRadius.circular(12),
        ),
        child: SelectableText(message.content),
      ),
    );
  }
}
