// IO (mobile/desktop) implementation of SSE streaming using http package.
import 'dart:convert';
import 'package:http/http.dart' as http;

/// Stream chat SSE on native platforms.
Stream<String> streamChatSse(
  Uri uri,
  Map<String, String> headers,
  String body,
) async* {
  await for (final event in streamChatEvents(uri, headers, body)) {
    if (event['type'] == 'error') {
      final message = (event['content'] ?? '生成失败').toString();
      throw Exception(message);
    }
    if (event['type'] == 'token') {
      final content = event['content'] as String?;
      if (content != null && content.isNotEmpty) yield content;
    }
  }
}

/// Stream all chat SSE events (tokens, tools, approvals, done, error).
Stream<Map<String, dynamic>> streamChatEvents(
  Uri uri,
  Map<String, String> headers,
  String body,
) async* {
  // Use a dedicated client so cancelling the subscription (stop generating)
  // closes the connection instead of leaving a half-open request behind.
  final client = http.Client();
  try {
    final request = http.Request('POST', uri)
      ..headers.addAll(headers)
      ..body = body;
    final streamed =
        await client.send(request).timeout(const Duration(seconds: 20));
    if (streamed.statusCode != 200) {
      final bytes = await streamed.stream.toBytes();
      throw Exception(_extractError(bytes));
    }
    yield* _decodeSse(streamed);
  } finally {
    client.close();
  }
}

/// Stream persisted run SSE events (used to resume after an approval).
Stream<Map<String, dynamic>> streamRunEvents(
  Uri uri,
  Map<String, String> headers,
) async* {
  final client = http.Client();
  try {
    final request = http.Request('GET', uri)..headers.addAll(headers);
    final streamed =
        await client.send(request).timeout(const Duration(seconds: 20));
    if (streamed.statusCode != 200) {
      final bytes = await streamed.stream.toBytes();
      throw Exception(_extractError(bytes));
    }
    yield* _decodeSse(streamed);
  } finally {
    client.close();
  }
}

Stream<Map<String, dynamic>> _decodeSse(http.StreamedResponse streamed) async* {
  final lines = streamed.stream
      .timeout(const Duration(minutes: 5))
      .transform(utf8.decoder)
      .transform(const LineSplitter());
  await for (final line in lines) {
    final t = line.trim();
    if (!t.startsWith('data: ')) continue;
    final payload = t.substring(6).trim();
    if (payload == '[DONE]') break;

    dynamic obj;
    try {
      obj = jsonDecode(payload);
    } on FormatException {
      continue;
    }
    if (obj is Map) {
      yield obj.map((key, value) => MapEntry(key.toString(), value));
    }
  }
}

String _extractError(List<int> bytes) {
  try {
    final d = jsonDecode(utf8.decode(bytes));
    final detail = d['detail'];
    if (detail is String) return detail;
    if (d['message'] is String) return d['message'] as String;
  } catch (_) {}
  return 'Request failed';
}
