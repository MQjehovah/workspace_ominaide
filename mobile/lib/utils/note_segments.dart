/// A piece of a note: either Markdown text or an inline Excalidraw canvas.
class NoteSegment {
  const NoteSegment.markdown(this.value) : isCanvas = false;
  const NoteSegment.canvas(this.value) : isCanvas = true;

  final bool isCanvas;
  final String value;
}

final RegExp _canvasFence = RegExp(
  r'```omniaide-canvas[ \t]*\r?\n([\s\S]*?)\r?\n```',
);

/// Splits note Markdown into ordered Markdown/canvas segments, matching the
/// Web shared-note parser so mobile renders the same document structure.
List<NoteSegment> splitNoteSegments(String markdown) {
  final source = markdown;
  final out = <NoteSegment>[];
  var cursor = 0;
  for (final match in _canvasFence.allMatches(source)) {
    if (match.start > cursor) {
      final before = source.substring(cursor, match.start);
      if (before.trim().isNotEmpty) out.add(NoteSegment.markdown(before));
    }
    out.add(NoteSegment.canvas((match.group(1) ?? '').trim()));
    cursor = match.end;
  }
  if (cursor < source.length) {
    final rest = source.substring(cursor);
    if (rest.trim().isNotEmpty) out.add(NoteSegment.markdown(rest));
  }
  if (out.isEmpty && source.trim().isNotEmpty) {
    out.add(NoteSegment.markdown(source));
  }
  return out;
}
