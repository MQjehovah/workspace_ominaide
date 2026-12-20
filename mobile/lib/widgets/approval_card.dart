import 'dart:convert';

import 'package:flutter/material.dart';

import '../models/approval.dart';
import '../theme/app_theme.dart';

/// Shared approval card used by chat, notifications and run detail.
class ApprovalCard extends StatelessWidget {
  const ApprovalCard({
    super.key,
    required this.approval,
    required this.deciding,
    required this.onApprove,
    required this.onAlwaysApprove,
    required this.onReject,
    this.margin = const EdgeInsets.only(bottom: 8),
    this.maxArgumentsLines = 4,
  });

  final PendingApproval approval;
  final bool deciding;
  final VoidCallback onApprove;
  final VoidCallback onAlwaysApprove;
  final VoidCallback onReject;
  final EdgeInsetsGeometry margin;
  final int maxArgumentsLines;

  @override
  Widget build(BuildContext context) {
    final palette = AppPalette.of(context);
    const amber = Color(0xFFD97706);
    final reason = approval.reason.trim();
    final risk = approval.riskLevel.trim();
    var argsText = '';
    final arguments = approval.arguments;
    if (arguments is Map && arguments.isNotEmpty) {
      try {
        argsText = const JsonEncoder.withIndent('  ').convert(arguments);
      } catch (_) {
        argsText = arguments.toString();
      }
      if (argsText.length > 800) {
        argsText = '${argsText.substring(0, 800)}…';
      }
    }
    return Container(
      margin: margin,
      padding: const EdgeInsets.fromLTRB(12, 10, 12, 10),
      decoration: BoxDecoration(
        color: palette.card,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: amber.withValues(alpha: 0.45)),
        boxShadow: [
          BoxShadow(
            color: palette.ink.withValues(alpha: 0.06),
            blurRadius: 12,
            offset: const Offset(0, 4),
          ),
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Icon(Icons.lock_outline_rounded, size: 16, color: amber),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  '需要审批 · ${approval.toolName}',
                  style: TextStyle(
                    fontSize: 12.5,
                    fontWeight: FontWeight.w800,
                    color: palette.ink,
                  ),
                ),
              ),
              if (risk.isNotEmpty)
                Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                  decoration: BoxDecoration(
                    color: amber.withValues(alpha: 0.12),
                    borderRadius: BorderRadius.circular(6),
                  ),
                  child: Text(
                    risk,
                    style: const TextStyle(
                      fontSize: 10,
                      fontWeight: FontWeight.w700,
                      color: amber,
                    ),
                  ),
                ),
            ],
          ),
          if (reason.isNotEmpty) ...[
            const SizedBox(height: 4),
            Text(
              reason,
              style:
                  TextStyle(fontSize: 11.5, height: 1.4, color: palette.muted),
            ),
          ],
          if (argsText.isNotEmpty) ...[
            const SizedBox(height: 6),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
              decoration: BoxDecoration(
                color: palette.background.withValues(alpha: 0.75),
                borderRadius: BorderRadius.circular(8),
                border: Border.all(color: palette.line.withValues(alpha: 0.7)),
              ),
              child: Text(
                argsText,
                maxLines: maxArgumentsLines,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  fontSize: 10.5,
                  height: 1.35,
                  fontFamily: 'monospace',
                  color: palette.muted,
                ),
              ),
            ),
          ],
          const SizedBox(height: 8),
          Row(
            children: [
              Expanded(
                child: OutlinedButton(
                  onPressed: deciding ? null : onReject,
                  style: OutlinedButton.styleFrom(
                    minimumSize: const Size(0, 36),
                    padding: const EdgeInsets.symmetric(horizontal: 4),
                    foregroundColor: const Color(0xFFDC2626),
                    side: const BorderSide(color: Color(0xFFFECACA)),
                    textStyle: const TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  child: const Text('拒绝'),
                ),
              ),
              const SizedBox(width: 6),
              Expanded(
                child: OutlinedButton(
                  onPressed: deciding ? null : onAlwaysApprove,
                  style: OutlinedButton.styleFrom(
                    minimumSize: const Size(0, 36),
                    padding: const EdgeInsets.symmetric(horizontal: 4),
                    foregroundColor: palette.primary,
                    side: BorderSide(
                      color: palette.primary.withValues(alpha: 0.35),
                    ),
                    textStyle: const TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  child: const Text('总是允许'),
                ),
              ),
              const SizedBox(width: 6),
              Expanded(
                child: FilledButton(
                  onPressed: deciding ? null : onApprove,
                  style: FilledButton.styleFrom(
                    minimumSize: const Size(0, 36),
                    padding: const EdgeInsets.symmetric(horizontal: 4),
                    backgroundColor: palette.primary,
                    textStyle: const TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  child: deciding
                      ? const SizedBox(
                          width: 14,
                          height: 14,
                          child: CircularProgressIndicator(
                            strokeWidth: 2,
                            color: Colors.white,
                          ),
                        )
                      : const Text('允许'),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
