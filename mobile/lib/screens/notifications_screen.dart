import 'dart:async';

import 'package:flutter/material.dart';

import '../models/approval.dart';
import '../services/api_service.dart';
import '../services/approval_service.dart';
import '../services/host_channel_service.dart';
import '../widgets/approval_card.dart';
import 'agent_run_screen.dart';
import 'goals_screen.dart';

class NotificationsScreen extends StatefulWidget {
  const NotificationsScreen({super.key});
  @override
  State<NotificationsScreen> createState() => _NotificationsScreenState();
}

class _NotificationsScreenState extends State<NotificationsScreen> {
  final ApprovalService _approvalService = ApprovalService();
  List<Map<String, dynamic>> _items = [];
  bool _loading = true;
  StreamSubscription<Map<String, dynamic>>? _notifSub;

  @override
  void initState() {
    super.initState();
    _approvalService.addListener(_onApprovalsChanged);
    unawaited(_approvalService.refresh());
    _notifSub = HostChannelService().stream.listen((msg) {
      if (msg['channel'] == 'notifications' &&
          msg['type'] != 'approval_required' &&
          mounted) {
        _load(silent: true);
      }
    });
    _load();
  }

  @override
  void dispose() {
    _approvalService.removeListener(_onApprovalsChanged);
    _notifSub?.cancel();
    super.dispose();
  }

  void _onApprovalsChanged() {
    if (mounted) setState(() {});
  }

  Future<void> _load({bool silent = false}) async {
    if (!silent) setState(() => _loading = true);
    try {
      final notifications = await ApiService().listNotifications();
      await _approvalService.refresh();
      if (!mounted) return;
      setState(() {
        _items = notifications;
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        if (!silent) _items = [];
        _loading = false;
      });
    }
  }

  Future<void> _decideApproval(
    PendingApproval approval, {
    required bool approved,
    bool remember = false,
  }) async {
    try {
      await _approvalService.decide(
        approval,
        approved: approved,
        remember: remember,
      );
      if (!mounted) return;
      final label = approved ? (remember ? '已允许并记住' : '已允许') : '已拒绝';
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('$label，任务继续执行中')),
      );
      if (approval.runId != null) {
        await Navigator.of(context).push(
          MaterialPageRoute(
            builder: (_) => AgentRunScreen(
              runId: approval.runId!,
              title: '$label · ${approval.toolName}',
            ),
          ),
        );
        if (mounted) await _load(silent: true);
      }
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            '审批失败：${e.toString().replaceFirst('Exception: ', '')}',
          ),
        ),
      );
      unawaited(_approvalService.refresh());
    }
  }

  Future<void> _markRead() async {
    await ApiService().markNotificationsRead();
    _load();
  }

  Future<void> _open(Map<String, dynamic> n) async {
    final id = n['id'];
    if (id is! int) return;
    final api = ApiService();
    if (n['read'] == false) {
      await api.markNotificationRead(id);
    }
    final actions = (n['actions'] as List?)?.whereType<Map>().toList() ?? [];
    if (actions.isNotEmpty && mounted) {
      await showModalBottomSheet<void>(
        context: context,
        builder: (c) => SafeArea(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              ListTile(
                title: Text(n['title'] ?? '通知',
                    style: const TextStyle(fontWeight: FontWeight.bold)),
                subtitle: Text(n['body'] ?? ''),
              ),
              const Divider(height: 1),
              for (final a in actions)
                ListTile(
                  leading: const Icon(Icons.bolt_outlined),
                  title: Text((a['label'] ?? a['key'] ?? '执行').toString()),
                  onTap: () async {
                    Navigator.pop(c);
                    final result = await api.actOnNotification(
                        id, (a['key'] ?? a['kind']).toString());
                    if (!mounted) return;
                    if (result['proposal'] != null) {
                      ScaffoldMessenger.of(context)
                          .showSnackBar(const SnackBar(content: Text('已处理提案')));
                      Navigator.of(context).push(
                        MaterialPageRoute(builder: (_) => const GoalsScreen()),
                      );
                    } else if (result['todo_id'] != null) {
                      ScaffoldMessenger.of(context)
                          .showSnackBar(const SnackBar(content: Text('已完成待办')));
                    } else if (result['scheduled_at'] != null) {
                      ScaffoldMessenger.of(context)
                          .showSnackBar(const SnackBar(content: Text('已稍后提醒')));
                    }
                    _load();
                  },
                ),
            ],
          ),
        ),
      );
    }
    await _load();
  }

  @override
  Widget build(BuildContext context) {
    final approvals = _approvalService.approvals;
    return Scaffold(
      appBar: AppBar(
        title: const Text('通知'),
        actions: [
          IconButton(
            onPressed: _markRead,
            icon: const Icon(Icons.done_all),
            tooltip: '全部已读',
          ),
        ],
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : (_items.isEmpty && approvals.isEmpty)
              ? const Center(child: Text('暂无通知'))
              : RefreshIndicator(
                  onRefresh: _load,
                  child: ListView(
                    padding:
                        const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
                    children: [
                      if (approvals.isNotEmpty) ...[
                        Padding(
                          padding: const EdgeInsets.only(bottom: 6, left: 2),
                          child: Text(
                            '待审批 (${approvals.length})',
                            style: const TextStyle(
                              fontSize: 12,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                        ),
                        for (final approval in approvals)
                          ApprovalCard(
                            approval: approval,
                            deciding: _approvalService.isDeciding(approval.id),
                            onApprove: () =>
                                _decideApproval(approval, approved: true),
                            onAlwaysApprove: () => _decideApproval(
                              approval,
                              approved: true,
                              remember: true,
                            ),
                            onReject: () =>
                                _decideApproval(approval, approved: false),
                            maxArgumentsLines: 6,
                          ),
                        const SizedBox(height: 10),
                      ],
                      for (final n in _items)
                        Card(
                          margin: const EdgeInsets.only(bottom: 8),
                          child: ListTile(
                            leading: Icon(
                              n['read'] == false
                                  ? Icons.notifications_active
                                  : Icons.notifications,
                              color: n['read'] == false
                                  ? Colors.blue
                                  : Colors.grey,
                            ),
                            title: Text(
                              n['title'] ?? '通知',
                              style: TextStyle(
                                fontWeight: n['read'] == false
                                    ? FontWeight.bold
                                    : FontWeight.normal,
                              ),
                            ),
                            subtitle: Text(n['body'] ?? ''),
                            isThreeLine:
                                (n['body'] ?? '').toString().length > 40,
                            onTap: () => _open(n),
                          ),
                        ),
                    ],
                  ),
                ),
    );
  }
}
