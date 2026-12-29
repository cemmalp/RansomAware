import 'package:flutter/material.dart';

/// Sunucudaki alt sınırla aynıdır; son denetimi sunucu yapar.
const minPasswordLength = 8;

/// Yeni parolada sunucuya gitmeden görülebilecek hata; yoksa `null`.
String? newPasswordProblem(String password, String again) {
  if (password.length < minPasswordLength) {
    return 'Parola en az $minPasswordLength karakter olmalı.';
  }
  return password == again ? null : 'Yazdığınız iki parola aynı değil.';
}

/// Üstünde adı yazan metin kutusu.
class LabeledField extends StatelessWidget {
  const LabeledField({super.key, required this.label, required this.child});

  final String label;
  final Widget child;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Text(label, style: Theme.of(context).textTheme.labelMedium),
      const SizedBox(height: 6),
      Semantics(label: label, child: child),
    ],
  );
}

/// Gizli yazılan, istenirse gösterilebilen parola kutusu.
class PasswordField extends StatefulWidget {
  const PasswordField({
    super.key,
    required this.label,
    required this.controller,
    this.enabled = true,
    this.autofocus = false,
    this.isNew = false,
    this.onSubmitted,
  });

  final String label;
  final TextEditingController controller;
  final bool enabled;
  final bool autofocus;

  /// Parola yöneticisi yeni parola önersin.
  final bool isNew;

  /// Boşsa Enter sonraki kutuya geçer.
  final VoidCallback? onSubmitted;

  @override
  State<PasswordField> createState() => _PasswordFieldState();
}

class _PasswordFieldState extends State<PasswordField> {
  bool _hidden = true;

  @override
  Widget build(BuildContext context) => LabeledField(
    label: widget.label,
    child: TextField(
      controller: widget.controller,
      enabled: widget.enabled,
      autofocus: widget.autofocus,
      obscureText: _hidden,
      autofillHints: [
        widget.isNew ? AutofillHints.newPassword : AutofillHints.password,
      ],
      textInputAction: widget.onSubmitted == null
          ? TextInputAction.next
          : TextInputAction.done,
      onSubmitted: widget.onSubmitted == null
          ? null
          : (_) => widget.onSubmitted!(),
      decoration: InputDecoration(
        suffixIcon: IconButton(
          tooltip: _hidden ? 'Parolayı göster' : 'Parolayı gizle',
          icon: Icon(
            _hidden ? Icons.visibility_outlined : Icons.visibility_off_outlined,
          ),
          onPressed: () => setState(() => _hidden = !_hidden),
        ),
      ),
    ),
  );
}
