/// A pending human decision for a risky bot tool call.
class PendingApproval {
  const PendingApproval({
    required this.id,
    this.runId,
    required this.toolName,
    this.reason = '',
    this.riskLevel = '',
    this.arguments,
  });

  final int id;
  final int? runId;
  final String toolName;
  final String reason;
  final String riskLevel;
  final dynamic arguments;

  static int? _toInt(dynamic value) {
    if (value is num) return value.toInt();
    if (value == null) return null;
    return int.tryParse(value.toString());
  }

  static PendingApproval? tryParse(Map<dynamic, dynamic> raw) {
    final id = _toInt(raw['approval_id'] ?? raw['id']);
    if (id == null) return null;
    return PendingApproval(
      id: id,
      runId: _toInt(raw['run_id']),
      toolName: (raw['tool'] ?? raw['tool_name'] ?? '工具').toString(),
      reason: (raw['reason'] ?? '').toString(),
      riskLevel: (raw['risk'] ?? raw['risk_level'] ?? '').toString(),
      arguments: raw['arguments'],
    );
  }

  Map<String, dynamic> toMap() => {
        'id': id,
        'run_id': runId,
        'tool_name': toolName,
        'reason': reason,
        'risk_level': riskLevel,
        'arguments': arguments,
      };
}
