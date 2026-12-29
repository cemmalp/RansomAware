/// RansomAware API yanıt modelleri (sunucudaki `ransomaware.api.schemas.AnalysisOut`).
library;

enum RiskLevel {
  safe('guvenli', 'Güvenli', 1, 45),
  suspicious('supheli', 'Şüpheli', 66, 80),
  highRisk('yuksek_risk', 'Yüksek Risk', 81, 100),
  uncertain('belirsiz', 'Belirsiz', 46, 65);

  const RiskLevel(this.wire, this.label, this.minScore, this.maxScore);

  final String wire;
  final String label;

  /// Şüphe puanının bu karardaki aralığı; sunucudaki `SHOWN_BANDS` ile aynıdır.
  final int minScore;
  final int maxScore;

  /// Karantina yalnızca riskli sonuçlarda önerilir; "Belirsiz" riskli sayılmaz.
  bool get risky => this == highRisk || this == suspicious;

  /// Bilinmeyen bir değer gelirse temkinli davranılır: asla "güvenli" sayılmaz.
  static RiskLevel parse(String? value) => RiskLevel.values.firstWhere(
    (r) => r.wire == value,
    orElse: () => RiskLevel.uncertain,
  );
}

enum AnalysisMode {
  model('model', 'Hızlı', 'Kurallar ve makine öğrenmesi modeli'),
  dual(
    'dual',
    'Ayrıntılı',
    'Teknik ayrıntılar ve sunucuda açıksa yapay zekâ ajanları',
  );

  const AnalysisMode(this.wire, this.label, this.description);

  final String wire;
  final String label;
  final String description;
}

/// Sunucudaki link kontrolü makinesinin durumu.
enum LinkMachine {
  missing,
  off,
  starting,
  ready,
  busy;

  static LinkMachine fromJson(Map<String, dynamic> json) =>
      json['available'] == true
      ? LinkMachine.values.asNameMap()[json['state']] ?? LinkMachine.off
      : LinkMachine.missing;
}

class LinkResult {
  const LinkResult({
    required this.finalHost,
    required this.warnings,
    required this.analysis,
  });

  factory LinkResult.fromJson(Map<String, dynamic> json) => LinkResult(
    finalHost: json['final_host'] as String? ?? '',
    warnings: [
      for (final w in (json['warnings'] as List<dynamic>? ?? const []))
        w as String,
    ],
    analysis: switch (json['analysis']) {
      final Map<String, dynamic> a => AnalysisResult.fromJson(a),
      _ => null,
    },
  );

  /// Yönlendirmelerden sonra ulaşılan site.
  final String finalHost;
  final List<String> warnings;

  /// Boşsa bağlantı bir dosya değil, web sayfası açıyordur.
  final AnalysisResult? analysis;
}

enum Severity {
  info,
  low,
  medium,
  high;

  static Severity parse(String? value) => Severity.values.firstWhere(
    (s) => s.name == value,
    orElse: () => Severity.info,
  );
}

class Finding {
  const Finding({
    required this.id,
    required this.source,
    required this.severity,
    required this.description,
  });

  factory Finding.fromJson(Map<String, dynamic> json) => Finding(
    id: json['id'] as String,
    source: json['source'] as String? ?? '',
    severity: Severity.parse(json['severity'] as String?),
    description: json['description'] as String? ?? '',
  );

  Map<String, dynamic> toJson() => {
    'id': id,
    'source': source,
    'severity': severity.name,
    'description': description,
  };

  final String id;
  final String source;
  final Severity severity;
  final String description;
}

/// Ayrıntılı taramada gösterilen teknik özet satırı.
class Detail {
  const Detail({required this.label, required this.value});

  factory Detail.fromJson(Map<String, dynamic> json) => Detail(
    label: json['label'] as String? ?? '',
    value: json['value'] as String? ?? '',
  );

  Map<String, dynamic> toJson() => {'label': label, 'value': value};

  final String label;
  final String value;
}

class AnalysisResult {
  const AnalysisResult({
    required this.sha256,
    required this.fileName,
    required this.size,
    required this.riskLevel,
    required this.explanation,
    required this.modelProbability,
    required this.findings,
    required this.notes,
    required this.mode,
    required this.durationS,
    this.riskScore,
    this.details = const [],
    this.analyzedAt,
  });

  factory AnalysisResult.fromJson(Map<String, dynamic> json) => AnalysisResult(
    sha256: json['sha256'] as String,
    fileName: json['file_name'] as String? ?? '',
    size: (json['size'] as num?)?.toInt() ?? 0,
    riskLevel: RiskLevel.parse(json['risk_level'] as String?),
    riskScore: _scoreOf(json),
    explanation: json['explanation'] as String? ?? '',
    modelProbability: (json['model_probability'] as num?)?.toDouble(),
    findings: [
      for (final f in (json['findings'] as List<dynamic>? ?? const []))
        Finding.fromJson(f as Map<String, dynamic>),
    ],
    notes: [
      for (final n in (json['notes'] as List<dynamic>? ?? const []))
        n as String,
    ],
    details: [
      for (final d in (json['details'] as List<dynamic>? ?? const []))
        Detail.fromJson(d as Map<String, dynamic>),
    ],
    mode: json['mode'] as String? ?? '',
    durationS: (json['duration_s'] as num?)?.toDouble() ?? 0,
    analyzedAt: DateTime.tryParse(json['analyzed_at'] as String? ?? ''),
  );

  /// Geçmişte eski aralıklarla kaydedilmiş puanlar da kararın bugünkü aralığında gösterilir.
  static int? _scoreOf(Map<String, dynamic> json) {
    final level = RiskLevel.parse(json['risk_level'] as String?);
    return (json['risk_score'] as num?)?.round().clamp(
      level.minScore,
      level.maxScore,
    );
  }

  /// Geçmiş kaydı için; [AnalysisResult.fromJson] ile aynı alan adları.
  Map<String, dynamic> toJson() => {
    'sha256': sha256,
    'file_name': fileName,
    'size': size,
    'risk_level': riskLevel.wire,
    'risk_score': riskScore,
    'explanation': explanation,
    'model_probability': modelProbability,
    'findings': [for (final f in findings) f.toJson()],
    'notes': notes,
    'details': [for (final d in details) d.toJson()],
    'mode': mode,
    'duration_s': durationS,
    'analyzed_at': analyzedAt?.toIso8601String(),
  };

  final String sha256;
  final String fileName;
  final int size;
  final RiskLevel riskLevel;

  /// 1-100 arası şüphe puanı; puan eklenmeden önceki geçmiş kayıtlarında yoktur.
  final int? riskScore;
  final String explanation;
  final double? modelProbability;
  final List<Finding> findings;
  final List<String> notes;
  final List<Detail> details;
  final String mode;
  final double durationS;
  final DateTime? analyzedAt;
}

/// Sohbet mesajı (sunucudaki `ransomaware.api.schemas.ChatMessageIn`).
class ChatMessage {
  const ChatMessage.user(this.content) : fromUser = true;
  const ChatMessage.assistant(this.content) : fromUser = false;

  final bool fromUser;
  final String content;

  Map<String, dynamic> toJson() => {
    'role': fromUser ? 'user' : 'assistant',
    'content': content,
  };
}

/// Asistanın yanıtı ve bu dosya için kalan soru hakkı.
class ChatReply {
  const ChatReply({required this.answer, required this.remainingQuestions});

  factory ChatReply.fromJson(Map<String, dynamic> json) => ChatReply(
    answer: json['answer'] as String? ?? '',
    remainingQuestions: json['remaining_questions'] as int? ?? 0,
  );

  final String answer;
  final int remainingQuestions;
}

/// Açık oturum. [token] cihazın güvenli deposunda saklanır; parola hiç saklanmaz.
class Session {
  const Session({required this.token, required this.username});

  factory Session.fromJson(Map<String, dynamic> json) => Session(
    token: json['token'] as String,
    username: json['username'] as String,
  );

  final String token;
  final String username;
}

/// Auto Watch durumu (sunucudaki `DownloadGuardOut`).
class AutoWatchStatus {
  const AutoWatchStatus({required this.available, required this.enabled});

  factory AutoWatchStatus.fromJson(Map<String, dynamic> json) =>
      AutoWatchStatus(
        available: json['available'] as bool? ?? false,
        enabled: json['enabled'] as bool? ?? false,
      );

  final bool available;
  final bool enabled;
}
