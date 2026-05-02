using System.Windows.Media;
using System.Windows.Media.Imaging;
using CollimationAssistant.Core.Image;

namespace CollimationAssistant.NINAPlugin.Imaging;

public static class BitmapSourceImageAdapter {
    public static PixelImage FromBitmapSource(BitmapSource source) {
        var converted = new FormatConvertedBitmap();
        converted.BeginInit();
        converted.Source = source;
        converted.DestinationFormat = PixelFormats.Gray32Float;
        converted.EndInit();
        converted.Freeze();

        var width = converted.PixelWidth;
        var height = converted.PixelHeight;
        var floatPixels = new float[width * height];
        converted.CopyPixels(floatPixels, width * sizeof(float), 0);

        var pixels = new double[floatPixels.Length];
        for (var i = 0; i < floatPixels.Length; i++) {
            pixels[i] = floatPixels[i];
        }

        return new PixelImage(width, height, pixels);
    }

    public static BitmapSource LoadBitmap(string path) {
        var bitmap = new BitmapImage();
        bitmap.BeginInit();
        bitmap.CacheOption = BitmapCacheOption.OnLoad;
        bitmap.UriSource = new Uri(path);
        bitmap.EndInit();
        bitmap.Freeze();
        return bitmap;
    }
}
