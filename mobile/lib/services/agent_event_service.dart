import 'dart:async';

import 'package:flutter/foundation.dart';

import 'api_service.dart';
import 'host_channel_service.dart';

/// Unified pending agent actions: approvals, permission prompts, forms and
/// task completion notices from bots and desktop coding agents.
class AgentEventService extends ChangeNotifier {
  AgentEventService._();

  static final AgentEventService _instance = AgentEventService._();
  factory AgentEventService() => _instance;

  final List<Map<String, dynamic>> _events = [];
  final Set<int> _acting = {};
  StreamSubscription<Map<String, dynamic>>? _sub;
  Timer? _pollTimer;
  bool _started = false;
  bool _refreshing = false;

  List<Map<String, dynamic>> get events => List.unmodifiable(_events);
  int get pendingCount => _events.length;
  bool isActing(int id) => _acting.contains(id);

  List<Map<String, dynamic>> ofType(String type) =>
      _events.where((event) => event['event_type'] == type).toList();

  List<Map<String, dynamic>> get nonApprovalEvents =>
      _events.where((event) => event['event_type'] != 'approval').toList();

  Future<void> start() async {
    if (_started) {
      await refresh();
      return;
    }
    _started = true;
    final host = HostChannelService();
    _sub = host.stream.listen((msg) {
      if (msg['channel'] != 'agent_events') return;
      final type = msg['type']?.toString();
      final event = msg['event'];
      if (event is! Map) return;
      final item = event.map((key, value) => MapEntry(key.toString(), value));
      final id = (item['id'] as num?)?.toInt();
      if (id == null) return;
      if (type == 'agent_event_resolved') {
        _events.removeWhere((entry) => (entry['id'] as num?)?.toInt() == id);
        notifyListeners();
      } else if (type == 'agent_event' && item['status'] == 'pending') {
        final index =
            _events.indexWhere((entry) => (entry['id'] as num?)?.toInt() == id);
        if (index >= 0) {
          _events[index] = item;
        } else {
          _events.insert(0, item);
        }
        notifyListeners();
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
    _events.clear();
    _acting.clear();
  }

  Future<void> refresh() async {
    if (_refreshing) return;
    _refreshing = true;
    try {
      final rows = await ApiService().listAgentEvents();
      _events
        ..clear()
        ..addAll(rows);
      notifyListeners();
    } catch (_) {
      // Keep current events when offline.
    } finally {
      _refreshing = false;
    }
  }

  Future<void> act(
    int id,
    String action, {
    Map<String, dynamic>? data,
  }) async {
    if (_acting.contains(id)) return;
    _acting.add(id);
    notifyListeners();
    try {
      await ApiService().actAgentEvent(id, action, data: data);
      _events.removeWhere((entry) => (entry['id'] as num?)?.toInt() == id);
    } finally {
      _acting.remove(id);
      notifyListeners();
    }
  }
}
