using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;

// elf2nro needs a 256x256 JPEG. This tool does the bicubic scale the PowerShell
// build used to do inline, so the hbmenu icon stays the same: black background,
// high-quality bicubic resampling, quality 95. It is a build-time tool only.
internal static class Program
{
    private static int Main(string[] args)
    {
        if (args.Length != 2)
        {
            Console.Error.WriteLine("usage: Cmz.IconConverter <input image> <output.jpg>");
            return 2;
        }

        try
        {
            if (!OperatingSystem.IsWindows())
                throw new PlatformNotSupportedException("System.Drawing icon conversion requires Windows.");

            string source = Path.GetFullPath(args[0]);
            string destination = Path.GetFullPath(args[1]);
            if (source.Equals(destination, StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException("Source and output must be different files.");

            using Image image = Image.FromFile(source);
            using Bitmap bitmap = new(256, 256);
            using (Graphics graphics = Graphics.FromImage(bitmap))
            {
                graphics.Clear(Color.Black);
                graphics.InterpolationMode = InterpolationMode.HighQualityBicubic;
                graphics.PixelOffsetMode = PixelOffsetMode.HighQuality;
                graphics.CompositingQuality = CompositingQuality.HighQuality;
                using ImageAttributes attributes = new();
                attributes.SetWrapMode(WrapMode.TileFlipXY);
                graphics.DrawImage(
                    image,
                    new Rectangle(0, 0, 256, 256),
                    0, 0, image.Width, image.Height,
                    GraphicsUnit.Pixel,
                    attributes);
            }

            ImageCodecInfo jpeg = ImageCodecInfo.GetImageEncoders()
                .First(codec => codec.FormatID == ImageFormat.Jpeg.Guid);
            using EncoderParameters parameters = new(1);
            parameters.Param[0] = new EncoderParameter(Encoder.Quality, 95L);
            Directory.CreateDirectory(Path.GetDirectoryName(destination)!);
            bitmap.Save(destination, jpeg, parameters);
            Console.WriteLine($"Converted {Path.GetFileName(source)} to {Path.GetFileName(destination)}");
            return 0;
        }
        catch (Exception exception)
        {
            Console.Error.WriteLine(exception.Message);
            return 1;
        }
    }
}
