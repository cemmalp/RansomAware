import 'package:flutter/material.dart';

import '../api/models.dart';
import 'layout.dart';

/// "Hızlı" ve "Ayrıntılı" tarama seçimi.
class ModePicker extends StatelessWidget {
  const ModePicker({
    super.key,
    required this.mode,
    required this.enabled,
    required this.onChanged,
  });

  final AnalysisMode mode;
  final bool enabled;
  final ValueChanged<AnalysisMode> onChanged;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Text('Tarama türü', style: Theme.of(context).textTheme.titleSmall),
      const SizedBox(height: 8),
      RadioGroup<AnalysisMode>(
        groupValue: mode,
        onChanged: (mode) {
          if (mode != null && enabled) onChanged(mode);
        },
        child: PanelList(
          children: [
            for (final mode in AnalysisMode.values)
              RadioListTile<AnalysisMode>(
                value: mode,
                enabled: enabled,
                dense: true,
                contentPadding: const EdgeInsets.only(left: 4, right: 12),
                title: Text(mode.label),
                subtitle: Text(mode.description),
              ),
          ],
        ),
      ),
    ],
  );
}
