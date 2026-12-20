// Default stub — replaced by conditional import on web/io.
import 'dart:async';

Stream<String> streamChatSse(
    Uri uri, Map<String, String> headers, String body) {
  return const Stream.empty();
}

Stream<Map<String, dynamic>> streamChatEvents(
  Uri uri,
  Map<String, String> headers,
  String body,
) {
  return const Stream.empty();
}

Stream<Map<String, dynamic>> streamRunEvents(
  Uri uri,
  Map<String, String> headers,
) {
  return const Stream.empty();
}
