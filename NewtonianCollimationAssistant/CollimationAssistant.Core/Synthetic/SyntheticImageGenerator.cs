using CollimationAssistant.Core.Image;

namespace CollimationAssistant.Core.Synthetic;

public sealed class SyntheticImageGenerator {
    public PixelImage GenerateQuadrantField(int width, int height, string roundQuadrant) {
        var pixels = Enumerable.Repeat(100.0, width * height).ToArray();
        var rng = new Random(42);

        for (var y = 32; y < height - 32; y += 42) {
            for (var x = 32; x < width - 32; x += 42) {
                var upper = y < height / 2;
                var left = x < width / 2;
                var quadrant = (upper, left) switch {
                    (true, true) => "upper-left",
                    (true, false) => "upper-right",
                    (false, true) => "lower-left",
                    _ => "lower-right"
                };

                var jitterX = rng.NextDouble() * 5 - 2.5;
                var jitterY = rng.NextDouble() * 5 - 2.5;
                if (quadrant == roundQuadrant) {
                    AddGaussianStar(pixels, width, height, x + jitterX, y + jitterY, 1.7, 1.7, 0, 5000);
                } else {
                    AddGaussianStar(pixels, width, height, x + jitterX, y + jitterY, 1.6, 3.2, Math.PI / 4, 5000);
                }
            }
        }

        return new PixelImage(width, height, pixels);
    }

    public static void AddGaussianStar(double[] pixels, int width, int height, double centerX, double centerY, double sigmaX, double sigmaY, double angleRadians, double amplitude) {
        var radius = (int)Math.Ceiling(Math.Max(sigmaX, sigmaY) * 5);
        var cos = Math.Cos(angleRadians);
        var sin = Math.Sin(angleRadians);

        for (var y = Math.Max(0, (int)centerY - radius); y <= Math.Min(height - 1, (int)centerY + radius); y++) {
            for (var x = Math.Max(0, (int)centerX - radius); x <= Math.Min(width - 1, (int)centerX + radius); x++) {
                var dx = x - centerX;
                var dy = y - centerY;
                var rx = dx * cos + dy * sin;
                var ry = -dx * sin + dy * cos;
                var exponent = -0.5 * ((rx * rx) / (sigmaX * sigmaX) + (ry * ry) / (sigmaY * sigmaY));
                pixels[y * width + x] += amplitude * Math.Exp(exponent);
            }
        }
    }
}
