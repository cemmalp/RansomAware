import 'package:flutter/material.dart';

import '../api/client.dart';
import '../api/models.dart';
import '../widgets/chat_avatar.dart';
import '../widgets/layout.dart';
import '../widgets/risk_style.dart';

/// Taranmış bir dosya hakkında asistanla sohbet.
///
/// Asistan yalnızca sunucudaki kanıtı okur; kararı değiştiremez, dosyaya dokunamaz.
class ChatScreen extends StatefulWidget {
  const ChatScreen({
    super.key,
    required this.result,
    required this.username,
    required this.createApi,
  });

  final AnalysisResult result;

  /// Kullanıcının balonlarında baş harfi gösterilir.
  final String username;
  final RansomAwareApi Function() createApi;

  static const suggestions = [
    'Bu dosya neden böyle değerlendirildi?',
    'Ne yapmalıyım?',
    'Bulgular ne anlama geliyor?',
  ];

  @override
  State<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends State<ChatScreen>
    with SingleTickerProviderStateMixin {
  final _messages = <ChatMessage>[];
  final _input = TextEditingController();
  final _scroll = ScrollController();
  bool _busy = false;
  String? _error;
  int? _remaining;

  /// Son cevabın ne kadarının ekrana yazıldığı (0-1).
  late final AnimationController _typing;

  static const _maxChars = 600;

  /// Cevabın akış hızı: harf başına geçen süre.
  static const _perChar = Duration(milliseconds: 12);

  @override
  void initState() {
    super.initState();
    _typing = AnimationController(vsync: this, value: 1)
      ..addListener(_followText);
  }

  @override
  void dispose() {
    _typing.dispose();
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
    _typing.value = 1; // yarım kalan önceki cevap tamamlanır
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
      _startTyping(reply.answer);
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

  /// Sunucu cevabı tek parça gönderir; ekranda okunabilir hızda akıtılır.
  void _startTyping(String answer) {
    if (MediaQuery.disableAnimationsOf(context)) return;
    _typing
      ..duration = _perChar * answer.length
      ..forward(from: 0);
  }

  /// Cevabın yazılmış kısmı; kelimeler ortadan bölünmez.
  String _typed(String text) {
    if (_typing.value == 1) return text;
    final end = (text.length * _typing.value).floor();
    final cut = text.substring(0, end).lastIndexOf(RegExp(r'\s'));
    return cut < 0 ? '' : text.substring(0, cut);
  }

  /// Metin uzadıkça ekran aşağı kayar; kullanıcı yukarı çıktıysa yeri değişmez.
  void _followText() {
    if (!_scroll.hasClients || _scroll.position.extentAfter > 80) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scroll.hasClients) {
        _scroll.jumpTo(_scroll.position.maxScrollExtent);
      }
    });
  }

  Widget _message(ChatMessage message) {
    if (message.fromUser || message != _messages.last) {
      return _Bubble(message: message, username: widget.username);
    }
    return AnimatedBuilder(
      animation: _typing,
      builder: (_, _) => _Bubble(
        message: ChatMessage.assistant(_typed(message.content)),
        username: widget.username,
      ),
    );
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
    final outOfQuestions = _remaining == 0;

    return Scaffold(
      appBar: AppBar(
        title: Row(
          children: [
            Flexible(
              child: Text(
                widget.result.fileName,
                overflow: TextOverflow.ellipsis,
              ),
            ),
            const SizedBox(width: 10),
            Tag.risk(context, widget.result.riskLevel),
          ],
        ),
      ),
      body: PageWidth(
        maxWidth: 720,
        child: SafeArea(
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
                            OutlinedButton(
                              onPressed: _busy ? null : () => _send(s),
                              child: Text(s),
                            ),
                        ],
                      ),
                    for (final m in _messages) _message(m),
                    if (_busy)
                      _Bubble(
                        message: const ChatMessage.assistant(
                          'Asistan yazıyor…',
                        ),
                        username: widget.username,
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
                padding: const EdgeInsets.fromLTRB(16, 8, 12, 16),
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
                        ),
                      ),
                    ),
                    const SizedBox(width: 4),
                    IconButton(
                      tooltip: 'Gönder',
                      icon: const Icon(Icons.arrow_upward),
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
      ),
    );
  }
}

class _Bubble extends StatelessWidget {
  const _Bubble({required this.message, required this.username});

  final ChatMessage message;
  final String username;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final mine = message.fromUser;
    final bubble = Flexible(
      child: Container(
        padding: const EdgeInsets.all(12),
        constraints: const BoxConstraints(maxWidth: 560),
        decoration: BoxDecoration(
          color: mine
              ? scheme.surfaceContainerHighest
              : scheme.surfaceContainerLowest,
          border: Border.all(
            color: mine ? Colors.transparent : scheme.outlineVariant,
          ),
          borderRadius: BorderRadius.circular(8),
        ),
        child: SelectableText(message.content),
      ),
    );
    const gap = SizedBox(width: 8);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Row(
        mainAxisAlignment: mine
            ? MainAxisAlignment.end
            : MainAxisAlignment.start,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: mine
            ? [bubble, gap, ChatAvatar.user(username)]
            : [const ChatAvatar.assistant(), gap, bubble],
      ),
    );
  }
}
