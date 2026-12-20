import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omniaide_mobile/models/approval.dart';
import 'package:omniaide_mobile/widgets/approval_card.dart';

void main() {
  test('parses approval event and REST payload shapes', () {
    final fromEvent = PendingApproval.tryParse({
      'approval_id': 12,
      'run_id': 7,
      'tool': 'share_file',
      'reason': '需要确认',
      'risk': 'external',
      'arguments': {'file_id': 237},
    });
    expect(fromEvent, isNotNull);
    expect(fromEvent!.id, 12);
    expect(fromEvent.runId, 7);
    expect(fromEvent.toolName, 'share_file');
    expect(fromEvent.riskLevel, 'external');

    final fromRest = PendingApproval.tryParse({
      'id': 13,
      'run_id': 8,
      'tool_name': 'send_mail',
      'reason': '外部发送',
      'risk_level': 'exec',
    });
    expect(fromRest!.id, 13);
    expect(fromRest.toolName, 'send_mail');
    expect(PendingApproval.tryParse({'tool': 'x'}), isNull);
  });

  testWidgets('approval card exposes allow, always and reject actions',
      (tester) async {
    var approved = 0;
    var always = 0;
    var rejected = 0;
    final approval = PendingApproval.tryParse({
      'approval_id': 1,
      'run_id': 2,
      'tool': 'shell',
      'reason': '执行命令',
      'risk': 'exec',
      'arguments': {'command': 'ls'},
    })!;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: ApprovalCard(
            approval: approval,
            deciding: false,
            onApprove: () => approved++,
            onAlwaysApprove: () => always++,
            onReject: () => rejected++,
          ),
        ),
      ),
    );
    expect(find.text('需要审批 · shell'), findsOneWidget);
    expect(find.textContaining('"command": "ls"'), findsOneWidget);
    await tester.tap(find.text('允许'));
    await tester.tap(find.text('总是允许'));
    await tester.tap(find.text('拒绝'));
    expect(approved, 1);
    expect(always, 1);
    expect(rejected, 1);
  });
}
