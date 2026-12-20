import 'dart:convert';
import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../theme/app_theme.dart';

/// Parses the fenced canvas payload (either URI-encoded or raw JSON) and draws
/// a read-only Excalidraw scene with Flutter's CustomPainter.
class CanvasScene {
  const CanvasScene({
    required this.elements,
    required this.bounds,
    required this.background,
  });

  final List<Map<String, dynamic>> elements;
  final Rect bounds;
  final Color background;

  static String decodePayload(String raw) {
    final content = raw.trim();
    if (content.startsWith('uri:')) {
      try {
        return Uri.decodeComponent(content.substring(4));
      } catch (_) {
        return '';
      }
    }
    return content;
  }

  static CanvasScene? tryParse(String raw) {
    final text = decodePayload(raw);
    if (text.isEmpty) return null;
    dynamic decoded;
    try {
      decoded = jsonDecode(text);
    } catch (_) {
      return null;
    }
    if (decoded is! Map) return null;
    final rawElements = decoded['elements'];
    final elements = <Map<String, dynamic>>[];
    if (rawElements is List) {
      for (final item in rawElements) {
        if (item is! Map) continue;
        if (item['isDeleted'] == true) continue;
        elements.add(item.map((key, value) => MapEntry(key.toString(), value)));
      }
    }
    var background = const Color(0xFFFFFFFF);
    final appState = decoded['appState'];
    if (appState is Map) {
      final parsed = parseCanvasColor(appState['viewBackgroundColor']);
      if (parsed != null) background = parsed;
    }
    if (elements.isEmpty) {
      return CanvasScene(
        elements: elements,
        bounds: const Rect.fromLTWH(0, 0, 320, 200),
        background: background,
      );
    }

    Rect? total;
    for (final element in elements) {
      final rect = _elementBounds(element);
      total = total == null ? rect : total.expandToInclude(rect);
    }
    if (total == null || total.width <= 0 || total.height <= 0) {
      total = const Rect.fromLTWH(0, 0, 320, 200);
    }
    total = total.inflate(28);
    return CanvasScene(
        elements: elements, bounds: total, background: background);
  }

  static Rect _elementBounds(Map<String, dynamic> element) {
    final type = (element['type'] ?? '').toString();
    final x = _num(element['x'], 0);
    final y = _num(element['y'], 0);
    var width = _num(element['width'], 0).abs();
    var height = _num(element['height'], 0).abs();
    final strokeWidth = math.max(1.0, _num(element['strokeWidth'], 1));

    if (type == 'line' || type == 'arrow' || type == 'freedraw') {
      final points = _pointsOf(element);
      if (points.isNotEmpty) {
        var minX = double.infinity, minY = double.infinity;
        var maxX = -double.infinity, maxY = -double.infinity;
        for (final p in points) {
          minX = math.min(minX, p.dx);
          minY = math.min(minY, p.dy);
          maxX = math.max(maxX, p.dx);
          maxY = math.max(maxY, p.dy);
        }
        final pad = strokeWidth / 2;
        return Rect.fromLTRB(minX - pad, minY - pad, maxX + pad, maxY + pad);
      }
    }
    if (type == 'text') {
      final text = (element['text'] ?? '').toString();
      final fontSize = _num(element['fontSize'], 20);
      if (width <= 0) {
        final maxLen = text
            .split('\n')
            .fold<int>(0, (value, line) => math.max(value, line.length));
        width = math.max(fontSize, maxLen * fontSize * 0.62);
      }
      if (height <= 0) {
        final lines = math.max(1, text.split('\n').length);
        height = lines * fontSize * 1.25;
      }
    }
    if (width <= 0) width = 20;
    if (height <= 0) height = 20;
    var rect = Rect.fromLTWH(x, y, width, height);
    final angle = _num(element['angle'], 0);
    if (angle.abs() > 0.0001) {
      final center = rect.center;
      final corners = <Offset>[
        Offset(rect.left, rect.top),
        Offset(rect.right, rect.top),
        Offset(rect.right, rect.bottom),
        Offset(rect.left, rect.bottom),
      ];
      var minX = double.infinity, minY = double.infinity;
      var maxX = -double.infinity, maxY = -double.infinity;
      for (final corner in corners) {
        final v = corner - center;
        final rotated = Offset(
          v.dx * math.cos(angle) - v.dy * math.sin(angle) + center.dx,
          v.dx * math.sin(angle) + v.dy * math.cos(angle) + center.dy,
        );
        minX = math.min(minX, rotated.dx);
        minY = math.min(minY, rotated.dy);
        maxX = math.max(maxX, rotated.dx);
        maxY = math.max(maxY, rotated.dy);
      }
      rect = Rect.fromLTRB(minX, minY, maxX, maxY);
    }
    final pad = strokeWidth / 2;
    return rect.inflate(pad);
  }
}

double _num(dynamic value, double fallback) {
  if (value is num) return value.toDouble();
  if (value is String) return double.tryParse(value) ?? fallback;
  return fallback;
}

List<Offset> _pointsOf(Map<String, dynamic> element) {
  final x = _num(element['x'], 0);
  final y = _num(element['y'], 0);
  final raw = element['points'];
  final out = <Offset>[];
  if (raw is List) {
    for (final point in raw) {
      if (point is List && point.length >= 2) {
        out.add(Offset(x + _num(point[0], 0), y + _num(point[1], 0)));
      }
    }
  }
  return out;
}

Color? parseCanvasColor(dynamic value) {
  if (value is! String) return null;
  final text = value.trim();
  if (text.isEmpty) return null;
  final lower = text.toLowerCase();
  if (lower == 'transparent' || lower == 'none') return null;
  if (lower.startsWith('#')) {
    var hex = lower.substring(1);
    if (hex.length == 3 || hex.length == 4) {
      hex = hex.split('').map((c) => '$c$c').join();
    }
    if (hex.length == 6) {
      final rgb = int.tryParse(hex, radix: 16);
      if (rgb != null) return Color(0xFF000000 | rgb);
    }
    if (hex.length == 8) {
      final rgba = int.tryParse(hex, radix: 16);
      if (rgba != null) {
        final r = (rgba >> 24) & 0xFF;
        final g = (rgba >> 16) & 0xFF;
        final b = (rgba >> 8) & 0xFF;
        final a = rgba & 0xFF;
        return Color.fromARGB(a, r, g, b);
      }
    }
  }
  if (lower.startsWith('rgb')) {
    final match = RegExp(r'[\d.]+').allMatches(text).toList();
    if (match.length >= 3) {
      final r = double.tryParse(match[0].group(0)!)?.round() ?? 0;
      final g = double.tryParse(match[1].group(0)!)?.round() ?? 0;
      final b = double.tryParse(match[2].group(0)!)?.round() ?? 0;
      final a = match.length >= 4
          ? ((double.tryParse(match[3].group(0)!) ?? 1) * 255).round()
          : 255;
      return Color.fromARGB(
          a.clamp(0, 255), r.clamp(0, 255), g.clamp(0, 255), b.clamp(0, 255));
    }
  }
  const names = <String, Color>{
    'white': Color(0xFFFFFFFF),
    'black': Color(0xFF000000),
    'red': Color(0xFFFF0000),
    'green': Color(0xFF008000),
    'blue': Color(0xFF0000FF),
    'yellow': Color(0xFFFFFF00),
    'orange': Color(0xFFFFA500),
    'purple': Color(0xFF800080),
    'grey': Color(0xFF808080),
    'gray': Color(0xFF808080),
  };
  return names[lower];
}

class NotesCanvasPainter extends CustomPainter {
  NotesCanvasPainter(this.scene);

  final CanvasScene scene;

  @override
  void paint(Canvas canvas, Size size) {
    canvas.save();
    final scale = math.min(
      size.width / scene.bounds.width,
      size.height / scene.bounds.height,
    );
    final dx = (size.width - scene.bounds.width * scale) / 2 -
        scene.bounds.left * scale;
    final dy = (size.height - scene.bounds.height * scale) / 2 -
        scene.bounds.top * scale;
    canvas.translate(dx, dy);
    canvas.scale(scale);
    for (final element in scene.elements) {
      _drawElement(canvas, element);
    }
    canvas.restore();
  }

  void _drawElement(Canvas canvas, Map<String, dynamic> element) {
    final type = (element['type'] ?? '').toString();
    final x = _num(element['x'], 0);
    final y = _num(element['y'], 0);
    final w = _num(element['width'], 0);
    final h = _num(element['height'], 0);
    final angle = _num(element['angle'], 0);
    final opacity = (_num(element['opacity'], 100) / 100).clamp(0.0, 1.0);
    final strokeWidth = math.max(1.0, _num(element['strokeWidth'], 1));
    final strokeColor =
        parseCanvasColor(element['strokeColor']) ?? const Color(0xFF1E1E1E);
    final background = parseCanvasColor(element['backgroundColor']);
    final strokeStyle = (element['strokeStyle'] ?? 'solid').toString();

    canvas.save();
    if (angle.abs() > 0.0001) {
      final cx = x + w / 2;
      final cy = y + h / 2;
      canvas.translate(cx, cy);
      canvas.rotate(angle);
      canvas.translate(-cx, -cy);
    }
    final strokePaint = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = strokeWidth
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round
      ..color = _fade(strokeColor, opacity);
    final fillPaint = Paint()
      ..style = PaintingStyle.fill
      ..color = _fade(background ?? Colors.transparent, opacity);

    switch (type) {
      case 'rectangle':
        final radius = element['roundness'] != null
            ? math.min(w.abs(), h.abs()) * 0.18
            : 0.0;
        final rect = Rect.fromLTWH(x, y, w, h);
        final path = radius > 0
            ? (Path()
              ..addRRect(
                  RRect.fromRectAndRadius(rect, Radius.circular(radius))))
            : (Path()..addRect(rect));
        if (background != null) canvas.drawPath(path, fillPaint);
        _strokePath(canvas, path, strokePaint, strokeStyle, strokeWidth);
        break;
      case 'ellipse':
        final oval = Rect.fromLTWH(x, y, w, h);
        final path = Path()..addOval(oval);
        if (background != null) canvas.drawPath(path, fillPaint);
        _strokePath(canvas, path, strokePaint, strokeStyle, strokeWidth);
        break;
      case 'diamond':
        final path = Path()
          ..moveTo(x + w / 2, y)
          ..lineTo(x + w, y + h / 2)
          ..lineTo(x + w / 2, y + h)
          ..lineTo(x, y + h / 2)
          ..close();
        if (background != null) canvas.drawPath(path, fillPaint);
        _strokePath(canvas, path, strokePaint, strokeStyle, strokeWidth);
        break;
      case 'line':
      case 'arrow':
        final points = _pointsOf(element);
        if (points.isEmpty) break;
        final path = Path()..moveTo(points.first.dx, points.first.dy);
        for (var i = 1; i < points.length; i++) {
          path.lineTo(points[i].dx, points[i].dy);
        }
        _strokePath(canvas, path, strokePaint, strokeStyle, strokeWidth);
        final arrowSize = math.max(10.0, strokeWidth * 4);
        if ((element['endArrowhead'] ?? (type == 'arrow' ? 'arrow' : null)) !=
                null &&
            points.length >= 2) {
          _drawArrowHead(canvas, points.last, points[points.length - 2],
              strokePaint, arrowSize);
        }
        if ((element['startArrowhead']) != null && points.length >= 2) {
          _drawArrowHead(
              canvas, points.first, points[1], strokePaint, arrowSize);
        }
        break;
      case 'freedraw':
        final points = _pointsOf(element);
        if (points.isEmpty) break;
        if (points.length == 1) {
          canvas.drawCircle(points.first, strokeWidth / 2, strokePaint);
          break;
        }
        final path = Path()..moveTo(points.first.dx, points.first.dy);
        for (var i = 1; i < points.length - 1; i++) {
          final mid = Offset(
            (points[i].dx + points[i + 1].dx) / 2,
            (points[i].dy + points[i + 1].dy) / 2,
          );
          path.quadraticBezierTo(points[i].dx, points[i].dy, mid.dx, mid.dy);
        }
        path.lineTo(points.last.dx, points.last.dy);
        canvas.drawPath(path, strokePaint);
        break;
      case 'text':
        _drawText(canvas, element, x, y, w, h, opacity);
        break;
      case 'image':
        final rect = RRect.fromRectAndRadius(
          Rect.fromLTWH(x, y, w, h),
          const Radius.circular(10),
        );
        final placeholder = Paint()
          ..color = const Color(0xFFF1F5F9).withValues(alpha: opacity);
        canvas.drawRRect(rect, placeholder);
        final border = Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = strokeWidth
          ..color = const Color(0xFFCBD5E1).withValues(alpha: opacity);
        canvas.drawRRect(rect, border);
        _drawCenteredLabel(
          canvas,
          '图片',
          Offset(x + w / 2, y + h / 2),
          13,
          const Color(0xFF64748B).withValues(alpha: opacity),
        );
        break;
      case 'frame':
      case 'embeddable':
        final path = Path()..addRect(Rect.fromLTWH(x, y, w, h));
        final border = Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = strokeWidth
          ..color = strokeColor.withValues(alpha: opacity * 0.5);
        _strokePath(canvas, path, border, 'dashed', strokeWidth);
        break;
      default:
        break;
    }
    canvas.restore();
  }

  void _drawText(
    Canvas canvas,
    Map<String, dynamic> element,
    double x,
    double y,
    double w,
    double h,
    double opacity,
  ) {
    final text = (element['text'] ?? '').toString();
    if (text.isEmpty) return;
    final fontSize = math.max(6.0, _num(element['fontSize'], 20));
    final color = _fade(
      parseCanvasColor(element['strokeColor']) ?? const Color(0xFF1E1E1E),
      opacity,
    );
    final align = (element['textAlign'] ?? 'left').toString();
    final verticalAlign = (element['verticalAlign'] ?? 'top').toString();
    final lines = text.split('\n');
    final painters = <TextPainter>[];
    var totalHeight = 0.0;
    for (final line in lines) {
      final painter = TextPainter(
        text: TextSpan(
          text: line.isEmpty ? ' ' : line,
          style: TextStyle(
            fontSize: fontSize,
            height: 1.25,
            color: color,
            fontWeight: FontWeight.w400,
            fontFamily:
                _num(element['fontFamily'], 1) == 3 ? 'monospace' : null,
          ),
        ),
        textDirection: TextDirection.ltr,
        maxLines: 1,
      )..layout();
      painters.add(painter);
      totalHeight += painter.height;
    }
    var cursorY = y;
    if (h > 0 && totalHeight < h) {
      if (verticalAlign == 'middle') {
        cursorY = y + (h - totalHeight) / 2;
      } else if (verticalAlign == 'bottom') {
        cursorY = y + (h - totalHeight);
      }
    }
    for (final painter in painters) {
      var dx = x;
      if (w > 0) {
        if (align == 'center') {
          dx = x + (w - painter.width) / 2;
        } else if (align == 'right') {
          dx = x + (w - painter.width);
        }
      }
      painter.paint(canvas, Offset(dx, cursorY));
      cursorY += painter.height;
    }
  }

  void _drawCenteredLabel(
    Canvas canvas,
    String text,
    Offset center,
    double fontSize,
    Color color,
  ) {
    final painter = TextPainter(
      text: TextSpan(
        text: text,
        style: TextStyle(
          fontSize: fontSize,
          color: color,
          fontWeight: FontWeight.w600,
        ),
      ),
      textDirection: TextDirection.ltr,
    )..layout();
    painter.paint(
      canvas,
      Offset(center.dx - painter.width / 2, center.dy - painter.height / 2),
    );
  }

  void _drawArrowHead(
    Canvas canvas,
    Offset tip,
    Offset from,
    Paint paint,
    double size,
  ) {
    final angle = math.atan2(tip.dy - from.dy, tip.dx - from.dx);
    final a1 = angle + math.pi * 0.85;
    final a2 = angle - math.pi * 0.85;
    canvas.drawLine(
      tip,
      tip + Offset(math.cos(a1), math.sin(a1)) * size,
      paint,
    );
    canvas.drawLine(
      tip,
      tip + Offset(math.cos(a2), math.sin(a2)) * size,
      paint,
    );
  }

  void _strokePath(
    Canvas canvas,
    Path path,
    Paint paint,
    String style,
    double strokeWidth,
  ) {
    if (style != 'dashed' && style != 'dotted') {
      canvas.drawPath(path, paint);
      return;
    }
    final dash = style == 'dotted' ? strokeWidth : strokeWidth * 4;
    final gap = style == 'dotted' ? strokeWidth * 2 : strokeWidth * 3;
    final dashed = Path();
    for (final metric in path.computeMetrics()) {
      var distance = 0.0;
      while (distance < metric.length) {
        final next = math.min(distance + dash, metric.length);
        dashed.addPath(metric.extractPath(distance, next), Offset.zero);
        distance = next + gap;
      }
    }
    canvas.drawPath(dashed, paint);
  }

  Color _fade(Color color, double opacity) =>
      color.withValues(alpha: color.a * opacity);

  @override
  bool shouldRepaint(covariant NotesCanvasPainter oldDelegate) =>
      oldDelegate.scene != scene;
}

/// Inline read-only canvas preview shown in the mobile note preview.
class NotesCanvasPreview extends StatelessWidget {
  const NotesCanvasPreview({super.key, required this.payload, this.height});

  final String payload;
  final double? height;

  @override
  Widget build(BuildContext context) {
    final palette = AppPalette.of(context);
    final scene = CanvasScene.tryParse(payload);
    if (scene == null) {
      return _placeholder(
        palette,
        Icons.error_outline_rounded,
        '画布数据解析失败',
      );
    }
    if (scene.elements.isEmpty) {
      return _placeholder(
        palette,
        Icons.dashboard_customize_outlined,
        '空白画布',
      );
    }
    return LayoutBuilder(builder: (context, constraints) {
      final width =
          constraints.maxWidth.isFinite ? constraints.maxWidth : 320.0;
      final aspect = scene.bounds.height / scene.bounds.width;
      final computedHeight = (width * aspect).clamp(180.0, 360.0).toDouble();
      final boxHeight = height ?? computedHeight;
      return Container(
        margin: const EdgeInsets.symmetric(vertical: 10),
        decoration: BoxDecoration(
          color: scene.background,
          borderRadius: BorderRadius.circular(12),
          border: Border.all(color: palette.line),
        ),
        clipBehavior: Clip.antiAlias,
        child: GestureDetector(
          behavior: HitTestBehavior.opaque,
          onTap: () {
            Navigator.of(context).push(
              MaterialPageRoute(
                builder: (_) => NotesCanvasFullscreen(scene: scene),
              ),
            );
          },
          child: SizedBox(
            height: boxHeight,
            child: Stack(
              children: [
                Positioned.fill(
                  child: CustomPaint(painter: NotesCanvasPainter(scene)),
                ),
                Positioned(
                  left: 8,
                  top: 8,
                  child: _badge(
                    palette,
                    '画布 · ${scene.elements.length} 个元素',
                  ),
                ),
                Positioned(
                  right: 8,
                  bottom: 8,
                  child: _badge(palette, '只读预览 · 点击全屏'),
                ),
              ],
            ),
          ),
        ),
      );
    });
  }

  Widget _placeholder(AppPalette palette, IconData icon, String text) {
    return Container(
      margin: const EdgeInsets.symmetric(vertical: 10),
      padding: const EdgeInsets.symmetric(vertical: 26),
      decoration: BoxDecoration(
        color: palette.card,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: palette.line),
      ),
      child: Column(
        children: [
          Icon(icon, size: 24, color: palette.muted),
          const SizedBox(height: 6),
          Text(text, style: TextStyle(fontSize: 12, color: palette.muted)),
        ],
      ),
    );
  }

  Widget _badge(AppPalette palette, String text) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
      decoration: BoxDecoration(
        color: palette.card.withValues(alpha: 0.88),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: palette.line.withValues(alpha: 0.8)),
      ),
      child: Text(
        text,
        style: TextStyle(
          fontSize: 9.5,
          fontWeight: FontWeight.w700,
          color: palette.muted,
        ),
      ),
    );
  }
}

/// Full-screen read-only canvas with pinch zoom and pan.
class NotesCanvasFullscreen extends StatefulWidget {
  const NotesCanvasFullscreen({super.key, required this.scene});

  final CanvasScene scene;

  @override
  State<NotesCanvasFullscreen> createState() => _NotesCanvasFullscreenState();
}

class _NotesCanvasFullscreenState extends State<NotesCanvasFullscreen> {
  final TransformationController _controller = TransformationController();

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _reset() {
    _controller.value = Matrix4.identity();
  }

  @override
  Widget build(BuildContext context) {
    final palette = AppPalette.of(context);
    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        title: const Text('画布预览'),
        actions: [
          IconButton(
            tooltip: '适应屏幕',
            onPressed: _reset,
            icon: const Icon(Icons.fit_screen_rounded),
          ),
        ],
      ),
      body: SafeArea(
        child: Stack(
          children: [
            Positioned.fill(
              child: InteractiveViewer(
                transformationController: _controller,
                minScale: 0.5,
                maxScale: 8,
                boundaryMargin: const EdgeInsets.all(400),
                child: SizedBox.expand(
                  child: ColoredBox(
                    color: widget.scene.background,
                    child: CustomPaint(
                      painter: NotesCanvasPainter(widget.scene),
                      child: const SizedBox.expand(),
                    ),
                  ),
                ),
              ),
            ),
            Positioned(
              left: 0,
              right: 0,
              bottom: 12,
              child: Center(
                child: Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                  decoration: BoxDecoration(
                    color: palette.card.withValues(alpha: 0.9),
                    borderRadius: BorderRadius.circular(10),
                    border: Border.all(color: palette.line),
                  ),
                  child: Text(
                    '只读预览 · 双指缩放 / 拖动平移',
                    style: TextStyle(fontSize: 10.5, color: palette.muted),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
