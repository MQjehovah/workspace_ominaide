// Web implementation of SSE streaming using fetch + ReadableStream.
import 'dart:convert';
import 'dart:html' as html;
import 'dart:typed_data';

/// Stream chat SSE on web using fetch ReadableStream (true incremental).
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
) {
  return _streamEvents(uri, headers, body);
}

/// Stream persisted run SSE events (used to resume after an approval).
Stream<Map<String, dynamic>> streamRunEvents(
  Uri uri,
  Map<String, String> headers,
) {
  return _streamEvents(uri, headers, null);
}

Stream<Map<String, dynamic>> _streamEvents(
  Uri uri,
  Map<String, String> headers,
  String? body,
) async* {
  final request = <String, dynamic>{
    'method': body == null ? 'GET' : 'POST',
    'headers': headers,
    if (body != null) 'body': body,
  };
  final response = await html.window.fetch(uri.toString(), request);
  if (response.status != 200) {
    throw Exception('Chat stream failed: ${response.status}');
  }
  final reader = response.body?.getReader();
  if (reader == null) throw Exception('No response body');

  final decoder = const Utf8Decoder(allowMalformed: true);
  var buffer = '';
  try {
    while (true) {
      final chunk = await reader.read().timeout(const Duration(minutes: 5));
      if (chunk.done) break;
      final value = chunk.value;
      final List<int> bytes = value is Uint8List
          ? value
          : (value is List ? value.cast<int>() : const []);
      buffer += decoder.convert(bytes);
      final lines = buffer.split('\n');
      buffer = lines.removeLast();
      for (final line in lines) {
        final payload = _payloadFromLine(line);
        if (payload == null) continue;
        if (payload == '[DONE]') return;
        final event = _decodePayload(payload);
        if (event != null) yield event;
      }
    }
    if (buffer.isNotEmpty) {
      final payload = _payloadFromLine(buffer);
      if (payload != null && payload != '[DONE]') {
        final event = _decodePayload(payload);
        if (event != null) yield event;
      }
    }
  } finally {
    reader.releaseLock();
  }
}

String? _payloadFromLine(String line) {
  final t = line.trim();
  if (!t.startsWith('data: ')) return null;
  return t.substring(6).trim();
}

Map<String, dynamic>? _decodePayload(String payload) {
  dynamic obj;
  try {
    obj = jsonDecode(payload);
  } on FormatException {
    return null;
  }
  if (obj is! Map) return null;
  return obj.map((key, value) => MapEntry(key.toString(), value));
}
