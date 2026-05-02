using System.Buffers.Binary;
using System.Globalization;
using System.Text;

namespace CollimationAssistant.Core.Image;

public static class FitsImageReader {
    private const int FitsBlockSize = 2880;
    private const int CardSize = 80;

    public static PixelImage Read(string path) {
        using var stream = File.OpenRead(path);
        var header = ReadHeader(stream);

        var width = GetRequiredInt(header, "NAXIS1");
        var height = GetRequiredInt(header, "NAXIS2");
        var bitPix = GetRequiredInt(header, "BITPIX");
        var bScale = GetDouble(header, "BSCALE", 1.0);
        var bZero = GetDouble(header, "BZERO", 0.0);

        var dataOffset = ((stream.Position + FitsBlockSize - 1) / FitsBlockSize) * FitsBlockSize;
        stream.Position = dataOffset;

        var pixels = new double[width * height];
        for (var i = 0; i < pixels.Length; i++) {
            pixels[i] = ReadPixelValue(stream, bitPix) * bScale + bZero;
        }

        return new PixelImage(width, height, pixels);
    }

    private static Dictionary<string, string> ReadHeader(Stream stream) {
        var header = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        var buffer = new byte[CardSize];

        while (true) {
            stream.ReadExactly(buffer);
            var card = Encoding.ASCII.GetString(buffer);
            var key = card[..8].Trim();

            if (key.Equals("END", StringComparison.OrdinalIgnoreCase)) {
                return header;
            }

            if (card.Length > 10 && card[8] == '=') {
                var rawValue = card[10..];
                var slashIndex = rawValue.IndexOf('/');
                if (slashIndex >= 0) {
                    rawValue = rawValue[..slashIndex];
                }

                header[key] = rawValue.Trim().Trim('\'');
            }
        }
    }

    private static int GetRequiredInt(Dictionary<string, string> header, string key) {
        if (!header.TryGetValue(key, out var raw) || !int.TryParse(raw, NumberStyles.Integer, CultureInfo.InvariantCulture, out var value)) {
            throw new InvalidDataException($"FITS header is missing a valid {key} value.");
        }

        return value;
    }

    private static double GetDouble(Dictionary<string, string> header, string key, double fallback) {
        if (!header.TryGetValue(key, out var raw)) {
            return fallback;
        }

        raw = raw.Replace('D', 'E');
        return double.TryParse(raw, NumberStyles.Float, CultureInfo.InvariantCulture, out var value) ? value : fallback;
    }

    private static double ReadPixelValue(Stream stream, int bitPix) {
        Span<byte> two = stackalloc byte[2];
        Span<byte> four = stackalloc byte[4];
        Span<byte> eight = stackalloc byte[8];

        return bitPix switch {
            8 => stream.ReadByte(),
            16 => ReadInt16(stream, two),
            32 => ReadInt32(stream, four),
            -32 => ReadSingle(stream, four),
            -64 => ReadDouble(stream, eight),
            _ => throw new NotSupportedException($"Unsupported FITS BITPIX value {bitPix}.")
        };
    }

    private static short ReadInt16(Stream stream, Span<byte> buffer) {
        stream.ReadExactly(buffer);
        return BinaryPrimitives.ReadInt16BigEndian(buffer);
    }

    private static int ReadInt32(Stream stream, Span<byte> buffer) {
        stream.ReadExactly(buffer);
        return BinaryPrimitives.ReadInt32BigEndian(buffer);
    }

    private static float ReadSingle(Stream stream, Span<byte> buffer) {
        stream.ReadExactly(buffer);
        var bits = BinaryPrimitives.ReadInt32BigEndian(buffer);
        return BitConverter.Int32BitsToSingle(bits);
    }

    private static double ReadDouble(Stream stream, Span<byte> buffer) {
        stream.ReadExactly(buffer);
        var bits = BinaryPrimitives.ReadInt64BigEndian(buffer);
        return BitConverter.Int64BitsToDouble(bits);
    }
}
