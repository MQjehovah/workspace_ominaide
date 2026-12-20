import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:omniaide_mobile/utils/note_segments.dart';
import 'package:omniaide_mobile/widgets/notes_canvas_view.dart';

void main() {
  test('splits markdown and canvas segments in order', () {
    final scene = jsonEncode({
      'elements': [
        {
          'type': 'rectangle',
          'x': 10,
          'y': 20,
          'width': 120,
          'height': 60,
          'strokeColor': '#1e293b',
          'backgroundColor': '#eef2ff',
        },
      ],
      'appState': {'viewBackgroundColor': '#ffffff'},
    });
    final markdown =
        '# 标题\n\n正文\n\n```omniaide-canvas\nuri:${Uri.encodeComponent(scene)}\n```\n\n结尾';
    final segments = splitNoteSegments(markdown);
    expect(segments.length, 3);
    expect(segments[0].isCanvas, isFalse);
    expect(segments[0].value, contains('# 标题'));
    expect(segments[1].isCanvas, isTrue);
    expect(segments[1].value, startsWith('uri:'));
    expect(segments[2].isCanvas, isFalse);
    expect(segments[2].value, contains('结尾'));
  });

  test('parses URI-encoded Excalidraw scene and skips deleted elements', () {
    final scene = jsonEncode({
      'elements': [
        {
          'type': 'rectangle',
          'x': 0,
          'y': 0,
          'width': 200,
          'height': 80,
          'strokeColor': '#4338ca',
          'backgroundColor': '#4f46e5',
        },
        {
          'type': 'arrow',
          'x': 200,
          'y': 40,
          'points': [
            [0, 0],
            [100, 40],
          ],
          'endArrowhead': 'arrow',
        },
        {
          'type': 'text',
          'x': 20,
          'y': 20,
          'text': '中心主题',
          'fontSize': 17,
        },
        {
          'type': 'ellipse',
          'x': 0,
          'y': 0,
          'width': 10,
          'height': 10,
          'isDeleted': true
        },
      ],
      'appState': {'viewBackgroundColor': '#f8fafc'},
    });
    final parsed = CanvasScene.tryParse('uri:${Uri.encodeComponent(scene)}');
    expect(parsed, isNotNull);
    expect(parsed!.elements.length, 3);
    expect(parsed.background, const Color(0xFFF8FAFC));
    expect(parsed.bounds.width, greaterThan(300));
    expect(parsed.bounds.height, greaterThan(80));
  });

  test('invalid canvas payload returns null', () {
    expect(CanvasScene.tryParse('uri:%7Bbad'), isNull);
    expect(CanvasScene.tryParse('not json'), isNull);
  });

  testWidgets('renders read-only canvas preview and opens fullscreen',
      (tester) async {
    final scene = jsonEncode({
      'elements': [
        {
          'type': 'rectangle',
          'x': 0,
          'y': 0,
          'width': 160,
          'height': 80,
          'strokeColor': '#1e293b',
          'backgroundColor': '#eef2ff',
        },
      ],
    });
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SizedBox(
            width: 360,
            child: NotesCanvasPreview(
              payload: 'uri:${Uri.encodeComponent(scene)}',
            ),
          ),
        ),
      ),
    );
    expect(find.text('画布 · 1 个元素'), findsOneWidget);
    expect(find.text('只读预览 · 点击全屏'), findsOneWidget);
    await tester.tap(find.text('只读预览 · 点击全屏'));
    await tester.pumpAndSettle();
    expect(find.text('画布预览'), findsOneWidget);
    expect(find.text('只读预览 · 双指缩放 / 拖动平移'), findsOneWidget);
  });
}
