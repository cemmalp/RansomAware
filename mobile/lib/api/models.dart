/// RansomAware API yanıt modelleri (sunucudaki `ransomaware.api.AnalysisOut`).
library;

enum RiskLevel {
  safe('guvenli', 'Güvenli'),
  suspicious('supheli', 'Şüpheli'),
  highRisk('yuksek_risk', 'Yüksek Risk'),
  uncertain('belirsiz', 'Belirsiz');

  const RiskLevel(this.wire, this.label);

  final String wire;
  final String label;

  /// Bilinmeyen bir değer gelirse temkinli davranılır: asla "güvenli" sayılmaz.
  static RiskLevel parse(String? value) => RiskLevel.values.firstWhere(
    (r) => r.wire == value,
    orElse: () => RiskLevel.uncertain,
  );
}

enum AnalysisMode {
  model('model', 'Hızlı', 'Yalnızca makine öğrenmesi modeli'),
  dual(
    'dual',
    'Ayrıntılı',
    'Yapay zekâ ajanları kanıtları inceler (daha uzun sürer)',
  );

  const AnalysisMode(this.wire, this.label, this.description);

  final String wire;
  final String label;
  final String description;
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

  final String id;
  final String source;
  final Severity severity;
  final String description;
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
  });

  factory AnalysisResult.fromJson(Map<String, dynamic> json) => AnalysisResult(
    sha256: json['sha256'] as String,
    fileName: json['file_name'] as String? ?? '',
    size: (json['size'] as num?)?.toInt() ?? 0,
    riskLevel: RiskLevel.parse(json['risk_level'] as String?),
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
    mode: json['mode'] as String? ?? '',
    durationS: (json['duration_s'] as num?)?.toDouble() ?? 0,
  );

  final String sha256;
  final String fileName;
  final int size;
  final RiskLevel riskLevel;
  final String explanation;
  final double? modelProbability;
  final List<Finding> findings;
  final List<String> notes;
  final String mode;
  final double durationS;
}
