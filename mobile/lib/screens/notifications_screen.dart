import 'dart:async';

import 'package:flutter/material.dart';

import '../models/approval.dart';
import '../models/opencode_models.dart';
import '../services/agent_event_service.dart';
import '../services/api_service.dart';
import '../services/approval_service.dart';
import '../services/host_channel_service.dart';
import '../widgets/approval_card.dart';
import '../widgets/opencode_form_sheet.dart';
import 'agent_run_screen.dart';
import 'goals_screen.dart';
import 'opencode_session_screen.dart';

class NotificationsScreen extends StatefulWidget {
  const NotificationsScreen({super.key});
  @override
  State<NotificationsScreen> createState() => _NotificationsScreenState();
}

class _NotificationsScreenState extends State<NotificationsScreen> {
  final ApprovalService _approvalService = ApprovalService();
  final AgentEventService _eventService = AgentEventService();
  List<Map<String, dynamic>> _items = [];
  bool _loading = true;
  StreamSubscription<Map<String, dynamic>>? _notifSub;

  @override
  void initState() {
    super.initState();
    _approvalService.addListener(_onApprovalsChanged);
    _eventService.addListener(_onApprovalsChanged);
    unawaited(_approvalService.refresh());
    unawaited(_eventService.refresh());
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
    _eventService.removeListener(_onApprovalsChanged);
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
      await Future.wait([_approvalService.refresh(), _eventService.refresh()]);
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

  Future<void> _actEvent(
    Map<String, dynamic> event,
    String action, {
    Map<String, dynamic>? data,
  }) async {
    final id = (event['id'] as num?)?.toInt();
    if (id == null) return;
    try {
      await _eventService.act(id, action, data: data);
      if (!mounted) return;
      final labels = {
        'once': '已允许',
        'always': '已允许并记住',
        'reject': '已拒绝',
        'ack': '已确认',
        'open': '已打开',
        'cancel': '已取消',
        'submit': '已提交',
      };
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(labels[action] ?? '已处理')),
      );
      await _load(silent: true);
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            '处理失败：${e.toString().replaceFirst('Exception: ', '')}',
          ),
        ),
      );
    }
  }

  Future<void> _openFormEvent(Map<String, dynamic> event) async {
    final payload = event['payload'] is Map
        ? Map<String, dynamic>.from(event['payload'] as Map)
        : <String, dynamic>{};
    final formData = <String, dynamic>{
      ...(payload['form'] is Map
          ? Map<String, dynamic>.from(payload['form'] as Map)
          : <String, dynamic>{}),
      'form_id': payload['form_id'] ?? '',
      'title': payload['title'] ?? '需要你的选择',
      'fields': payload['fields'] ?? payload['form']?['fields'] ?? const [],
    };
    final form = OpenCodeForm.fromJson({'form': formData});
    final answer = await showModalBottomSheet<Map<String, dynamic>>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => OpenCodeFormSheet(form: form),
    );
    if (answer == null || !mounted) return;
    await _actEvent(event, 'submit', data: {'answer': answer});
  }

  Future<void> _openEvent(Map<String, dynamic> event) async {
    final payload = event['payload'] is Map
        ? Map<String, dynamic>.from(event['payload'] as Map)
        : <String, dynamic>{};
    final runId = (payload['run_id'] as num?)?.toInt();
    final sessionId = (payload['session_id'] ?? '').toString();
    final machineId =
        (payload['machine_id'] ?? event['machine_id'] ?? '').toString();
    await _actEvent(event, 'open');
    if (!mounted) return;
    if (sessionId.isNotEmpty && machineId.isNotEmpty) {
      await Navigator.of(context).push(
        MaterialPageRoute(
          builder: (_) => OpenCodeSessionScreen(
            machineId: machineId,
            session: OpenCodeSession(
              id: sessionId,
              title: (event['title'] ?? 'OpenCode 会话').toString(),
              busy: true,
            ),
          ),
        ),
      );
    } else if (runId != null) {
      await Navigator.of(context).push(
        MaterialPageRoute(
          builder: (_) => AgentRunScreen(
            runId: runId,
            title: (event['title'] ?? '运行详情').toString(),
          ),
        ),
      );
    }
  }

  Widget _agentEventCard(
    Map<String, dynamic> event,
    Map<String, dynamic> palette,
  ) {
    final type = (event['event_type'] ?? '').toString();
    final id = (event['id'] as num?)?.toInt() ?? 0;
    final title = (event['title'] ?? '智能体事件').toString();
    final body = (event['body'] ?? '').toString();
    final payload = event['payload'] is Map
        ? Map<String, dynamic>.from(event['payload'] as Map)
        : <String, dynamic>{};
    final acting = _eventService.isActing(id);
    final typeLabel = {
          'permission': '权限确认',
          'form': '表单选择',
          'task_completed': '任务完成',
          'task_failed': '任务失败',
        }[type] ??
        type;
    final typeColor = type == 'task_failed'
        ? Colors.red
        : type == 'task_completed'
            ? Colors.green
            : Colors.orange;
    return Card(
      margin: const EdgeInsets.only(bottom: 8),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(12, 10, 12, 10),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(Icons.bolt_rounded, size: 16, color: typeColor),
                const SizedBox(width: 6),
                Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                  decoration: BoxDecoration(
                    color: typeColor.withValues(alpha: 0.12),
                    borderRadius: BorderRadius.circular(6),
                  ),
                  child: Text(
                    typeLabel,
                    style: TextStyle(
                      fontSize: 10,
                      fontWeight: FontWeight.w700,
                      color: typeColor,
                    ),
                  ),
                ),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    title,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontSize: 13,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
              ],
            ),
            if (body.isNotEmpty) ...[
              const SizedBox(height: 6),
              Text(body, style: const TextStyle(fontSize: 12, height: 1.5)),
            ],
            if (type == 'permission' &&
                payload['resources'] is List &&
                (payload['resources'] as List).isNotEmpty) ...[
              const SizedBox(height: 6),
              Text(
                (payload['resources'] as List).take(4).join('\n'),
                maxLines: 4,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  fontSize: 10.5,
                  fontFamily: 'monospace',
                  color: Colors.grey,
                ),
              ),
            ],
            const SizedBox(height: 8),
            if (type == 'permission')
              Row(
                children: [
                  Expanded(
                    child: OutlinedButton(
                      onPressed:
                          acting ? null : () => _actEvent(event, 'reject'),
                      child: const Text('拒绝'),
                    ),
                  ),
                  const SizedBox(width: 6),
                  Expanded(
                    child: OutlinedButton(
                      onPressed:
                          acting ? null : () => _actEvent(event, 'always'),
                      child: const Text('总是允许'),
                    ),
                  ),
                  const SizedBox(width: 6),
                  Expanded(
                    child: FilledButton(
                      onPressed: acting ? null : () => _actEvent(event, 'once'),
                      child: const Text('允许一次'),
                    ),
                  ),
                ],
              )
            else if (type == 'form')
              Row(
                children: [
                  Expanded(
                    child: OutlinedButton(
                      onPressed:
                          acting ? null : () => _actEvent(event, 'cancel'),
                      child: const Text('取消'),
                    ),
                  ),
                  const SizedBox(width: 6),
                  Expanded(
                    child: FilledButton(
                      onPressed: acting ? null : () => _openFormEvent(event),
                      child: const Text('填写选择'),
                    ),
                  ),
                ],
              )
            else
              Row(
                children: [
                  if ((payload['run_id'] != null ||
                      (payload['session_id'] ?? '').toString().isNotEmpty))
                    Expanded(
                      child: OutlinedButton(
                        onPressed: acting ? null : () => _openEvent(event),
                        child: const Text('查看'),
                      ),
                    ),
                  if (payload['run_id'] != null ||
                      (payload['session_id'] ?? '').toString().isNotEmpty)
                    const SizedBox(width: 6),
                  Expanded(
                    child: FilledButton(
                      onPressed: acting ? null : () => _actEvent(event, 'ack'),
                      child: const Text('知道了'),
                    ),
                  ),
                ],
              ),
          ],
        ),
      ),
    );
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
    final agentEvents = _eventService.nonApprovalEvents;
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
          : (_items.isEmpty && approvals.isEmpty && agentEvents.isEmpty)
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
                      if (agentEvents.isNotEmpty) ...[
                        Padding(
                          padding: const EdgeInsets.only(bottom: 6, left: 2),
                          child: Text(
                            '智能体事件 (${agentEvents.length})',
                            style: const TextStyle(
                              fontSize: 12,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                        ),
                        for (final event in agentEvents)
                          _agentEventCard(event, const {}),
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
