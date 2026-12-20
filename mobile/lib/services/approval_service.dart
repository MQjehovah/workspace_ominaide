import 'dart:async';

import 'package:flutter/foundation.dart';

import '../models/approval.dart';
import 'api_service.dart';
import 'host_channel_service.dart';

/// Shared pending-approval state for every mobile surface (chat, notifications,
/// run detail). Keeps local state in sync with the server and other devices via
/// the shared host WebSocket plus a low-frequency fallback poll.
class ApprovalService extends ChangeNotifier {
  ApprovalService._();

  static final ApprovalService _instance = ApprovalService._();
  factory ApprovalService() => _instance;

  final List<PendingApproval> _approvals = [];
  final Set<int> _deciding = {};
  StreamSubscription<Map<String, dynamic>>? _sub;
  Timer? _pollTimer;
  bool _started = false;
  bool _refreshing = false;

  List<PendingApproval> get approvals => List.unmodifiable(_approvals);
  int get pendingCount => _approvals.length;
  bool contains(int id) => _approvals.any((item) => item.id == id);
  bool isDeciding(int id) => _deciding.contains(id);

  Future<void> start() async {
    if (_started) {
      await refresh();
      return;
    }
    _started = true;
    final host = HostChannelService();
    _sub = host.stream.listen((msg) {
      final channel = msg['channel']?.toString();
      final type = msg['type']?.toString();
      if (channel == 'approvals' && type == 'approval_decided') {
        final id = _toInt(msg['approval_id']);
        if (id != null) remove(id);
        return;
      }
      if (channel == 'notifications' && type == 'approval_required') {
        final id = _toInt(msg['approval_id']);
        if (id != null) {
          final local = PendingApproval.tryParse(msg);
          if (local != null) upsert(local);
        }
        unawaited(refresh());
      }
    });
    await host.ensureConnected();
    if (!_started) return;
    await refresh();
    if (!_started) return;
    _pollTimer?.cancel();
    _pollTimer = Timer.periodic(const Duration(seconds: 20), (_) {
      refresh();
    });
  }

  void stop() {
    _started = false;
    _sub?.cancel();
    _sub = null;
    _pollTimer?.cancel();
    _pollTimer = null;
    _approvals.clear();
    _deciding.clear();
  }

  Future<void> refresh() async {
    if (_refreshing) return;
    _refreshing = true;
    try {
      final rows = await ApiService().pendingApprovals();
      final parsed = <PendingApproval>[];
      for (final row in rows) {
        final item = PendingApproval.tryParse(row);
        if (item != null) parsed.add(item);
      }
      _approvals
        ..clear()
        ..addAll(parsed);
      notifyListeners();
    } catch (_) {
      // Fetching pending approvals is best-effort; live events still arrive.
    } finally {
      _refreshing = false;
    }
  }

  void upsert(PendingApproval item) {
    final index = _approvals.indexWhere((entry) => entry.id == item.id);
    if (index >= 0) {
      _approvals[index] = item;
    } else {
      _approvals.insert(0, item);
    }
    notifyListeners();
  }

  void remove(int id) {
    final before = _approvals.length;
    _approvals.removeWhere((entry) => entry.id == id);
    if (_approvals.length != before) notifyListeners();
  }

  Future<void> decide(
    PendingApproval approval, {
    required bool approved,
    bool remember = false,
  }) async {
    if (_deciding.contains(approval.id)) return;
    _deciding.add(approval.id);
    notifyListeners();
    try {
      await ApiService().decideApproval(
        approval.id,
        approved: approved,
        remember: remember,
      );
      _approvals.removeWhere((entry) => entry.id == approval.id);
    } finally {
      _deciding.remove(approval.id);
      notifyListeners();
    }
  }

  static int? _toInt(dynamic value) {
    if (value is num) return value.toInt();
    if (value == null) return null;
    return int.tryParse(value.toString());
  }
}
