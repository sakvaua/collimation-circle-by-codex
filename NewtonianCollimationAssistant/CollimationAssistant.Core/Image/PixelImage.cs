namespace CollimationAssistant.Core.Image;

public sealed class PixelImage {
    public PixelImage(int width, int height, IReadOnlyList<double> pixels) {
        if (width <= 0) {
            throw new ArgumentOutOfRangeException(nameof(width));
        }

        if (height <= 0) {
            throw new ArgumentOutOfRangeException(nameof(height));
        }

        if (pixels.Count != width * height) {
            throw new ArgumentException("Pixel count must match width * height.", nameof(pixels));
        }

        Width = width;
        Height = height;
        Pixels = pixels as double[] ?? pixels.ToArray();
    }

    public int Width { get; }
    public int Height { get; }
    public double[] Pixels { get; }

    public double this[int x, int y] => Pixels[y * Width + x];

    public (double Min, double Max) GetRange() {
        var min = double.PositiveInfinity;
        var max = double.NegativeInfinity;

        foreach (var value in Pixels) {
            if (double.IsFinite(value)) {
                min = Math.Min(min, value);
                max = Math.Max(max, value);
            }
        }

        if (!double.IsFinite(min) || !double.IsFinite(max)) {
            return (0, 0);
        }

        return (min, max);
    }
}
