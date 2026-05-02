using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using CollimationAssistant.Core.Analysis;
using CollimationAssistant.Core.Field;
using CollimationAssistant.Core.Image;
using CollimationAssistant.Core.Statistics;

namespace CollimationAssistant.NINAPlugin.Imaging;

public static class OverlayRenderer {
    public static BitmapSource Render(PixelImage image, IReadOnlyList<StarMeasurement> stars, FieldQualityResult? field, bool showHeatmap = false, double heatmapOpacity = 0.45) {
        var visual = new DrawingVisual();
        using (var context = visual.RenderOpen()) {
            context.DrawImage(RenderBaseImage(image), new Rect(0, 0, image.Width, image.Height));
            if (showHeatmap && field?.EccentricityMap is not null) {
                DrawEccentricityHeatmap(context, field.EccentricityMap, heatmapOpacity);
            }

            DrawStars(context, stars);
            DrawCenters(context, image, field);
        }

        var bitmap = new RenderTargetBitmap(image.Width, image.Height, 96, 96, PixelFormats.Pbgra32);
        bitmap.Render(visual);
        bitmap.Freeze();
        return bitmap;
    }

    public static BitmapSource RenderBaseImage(PixelImage image) {
        return ToStretchedBitmap(image);
    }

    public static BitmapSource? RenderHeatmapLayer(int imageWidth, int imageHeight, FieldQualityResult? field) {
        if (field?.EccentricityMap is null) {
            return null;
        }

        var visual = new DrawingVisual();
        using (var context = visual.RenderOpen()) {
            DrawEccentricityHeatmap(context, field.EccentricityMap, 1.0);
        }

        var bitmap = new RenderTargetBitmap(imageWidth, imageHeight, 96, 96, PixelFormats.Pbgra32);
        bitmap.Render(visual);
        bitmap.Freeze();
        return bitmap;
    }

    public static BitmapSource RenderAnnotationLayer(PixelImage image, IReadOnlyList<StarMeasurement> stars, FieldQualityResult? field) {
        var visual = new DrawingVisual();
        using (var context = visual.RenderOpen()) {
            DrawStars(context, stars);
            DrawCenters(context, image, field);
        }

        var bitmap = new RenderTargetBitmap(image.Width, image.Height, 96, 96, PixelFormats.Pbgra32);
        bitmap.Render(visual);
        bitmap.Freeze();
        return bitmap;
    }

    private static void DrawEccentricityHeatmap(DrawingContext context, EccentricityMap map, double opacity) {
        var supported = map.Cells
            .Where(cell => cell.IsSupported && double.IsFinite(cell.InterpolatedEccentricity))
            .ToArray();

        if (supported.Length == 0) {
            return;
        }

        var low = Percentile(supported.Select(cell => cell.InterpolatedEccentricity).ToArray(), 0.05);
        var high = Percentile(supported.Select(cell => cell.InterpolatedEccentricity).ToArray(), 0.95);
        if (high <= low) {
            high = low + 0.01;
        }

        opacity = RobustStatistics.Clamp(opacity, 0.0, 0.9);
        foreach (var cell in supported) {
            var normalized = RobustStatistics.Clamp((cell.InterpolatedEccentricity - low) / (high - low), 0, 1);
            var color = HeatColor(normalized);
            color.A = (byte)Math.Round(255 * opacity);
            var brush = new SolidColorBrush(color);
            brush.Freeze();

            var rect = new Rect(
                cell.Column * map.CellWidth,
                cell.Row * map.CellHeight,
                Math.Ceiling(map.CellWidth) + 1,
                Math.Ceiling(map.CellHeight) + 1);
            context.DrawRectangle(brush, null, rect);
        }
    }

    private static Color HeatColor(double value) {
        if (value < 0.5) {
            var t = value / 0.5;
            return Color.FromRgb(
                (byte)Math.Round(255 * t),
                220,
                0);
        }

        var highT = (value - 0.5) / 0.5;
        return Color.FromRgb(
            255,
            (byte)Math.Round(220 * (1 - highT)),
            0);
    }

    public static BitmapSource RenderStarPreview(PixelImage image, StarMeasurement star, int cropRadius = 28) {
        var left = Math.Max(0, (int)Math.Round(star.CentroidX) - cropRadius);
        var top = Math.Max(0, (int)Math.Round(star.CentroidY) - cropRadius);
        var right = Math.Min(image.Width - 1, (int)Math.Round(star.CentroidX) + cropRadius);
        var bottom = Math.Min(image.Height - 1, (int)Math.Round(star.CentroidY) + cropRadius);
        var width = right - left + 1;
        var height = bottom - top + 1;
        var pixels = new double[width * height];

        for (var y = 0; y < height; y++) {
            for (var x = 0; x < width; x++) {
                pixels[y * width + x] = image[left + x, top + y];
            }
        }

        var previewImage = new PixelImage(width, height, pixels);
        var previewStar = star with {
            CentroidX = star.CentroidX - left,
            CentroidY = star.CentroidY - top
        };

        return Render(previewImage, new[] { previewStar }, null);
    }

    private static BitmapSource ToStretchedBitmap(PixelImage image) {
        var low = Percentile(image.Pixels, 0.01);
        var high = Percentile(image.Pixels, 0.995);
        if (high <= low) {
            high = low + 1;
        }

        var pixels = new byte[image.Width * image.Height];
        for (var i = 0; i < pixels.Length; i++) {
            var scaled = (image.Pixels[i] - low) / (high - low);
            pixels[i] = (byte)Math.Round(255 * RobustStatistics.Clamp(scaled, 0, 1));
        }

        var bitmap = BitmapSource.Create(image.Width, image.Height, 96, 96, PixelFormats.Gray8, null, pixels, image.Width);
        bitmap.Freeze();
        return bitmap;
    }

    private static double Percentile(double[] pixels, double percentile) {
        var sorted = pixels.Where(double.IsFinite).Order().ToArray();
        if (sorted.Length == 0) {
            return 0;
        }

        var index = Math.Clamp((int)Math.Round((sorted.Length - 1) * percentile), 0, sorted.Length - 1);
        return sorted[index];
    }

    private static void DrawStars(DrawingContext context, IReadOnlyList<StarMeasurement> stars) {
        foreach (var star in stars) {
            var brush = star.Eccentricity < 0.3
                ? Brushes.LimeGreen
                : star.Eccentricity < 0.55
                    ? Brushes.Gold
                    : Brushes.OrangeRed;
            var pen = new Pen(brush, 1.4);
            pen.Freeze();

            context.PushTransform(new TranslateTransform(star.CentroidX, star.CentroidY));
            context.PushTransform(new RotateTransform(star.OrientationRadians * 180.0 / Math.PI));
            context.DrawEllipse(null, pen, new Point(0, 0), Math.Max(4, star.MajorAxis * 2.2), Math.Max(4, star.MinorAxis * 2.2));
            context.DrawLine(pen, new Point(-5, 0), new Point(5, 0));
            context.DrawLine(pen, new Point(0, -5), new Point(0, 5));
            context.Pop();
            context.Pop();
        }
    }

    private static void DrawCenters(DrawingContext context, PixelImage image, FieldQualityResult? field) {
        var imageCenter = new Point(image.Width / 2.0, image.Height / 2.0);
        var centerPen = new Pen(Brushes.DeepSkyBlue, 2.0);
        centerPen.Freeze();
        context.DrawLine(centerPen, new Point(imageCenter.X - 18, imageCenter.Y), new Point(imageCenter.X + 18, imageCenter.Y));
        context.DrawLine(centerPen, new Point(imageCenter.X, imageCenter.Y - 18), new Point(imageCenter.X, imageCenter.Y + 18));

        if (field is null || !field.HasUsableEstimate) {
            return;
        }

        var best = new Point(field.RoundestCenterX, field.RoundestCenterY);
        var bestPen = new Pen(Brushes.Magenta, 2.5);
        bestPen.Freeze();
        context.DrawEllipse(null, bestPen, best, 14, 14);
        context.DrawLine(bestPen, imageCenter, best);
        DrawArrowHead(context, bestPen, imageCenter, best);
    }

    private static void DrawArrowHead(DrawingContext context, Pen pen, Point start, Point end) {
        var angle = Math.Atan2(end.Y - start.Y, end.X - start.X);
        const double length = 14;
        var left = new Point(end.X - length * Math.Cos(angle - Math.PI / 6), end.Y - length * Math.Sin(angle - Math.PI / 6));
        var right = new Point(end.X - length * Math.Cos(angle + Math.PI / 6), end.Y - length * Math.Sin(angle + Math.PI / 6));
        context.DrawLine(pen, end, left);
        context.DrawLine(pen, end, right);
    }
}
