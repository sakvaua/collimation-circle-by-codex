using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

namespace CollimationAssistant.NINAPlugin.Controls;

public partial class ZoomableImageViewer : UserControl {
    public static readonly DependencyProperty SourceProperty = DependencyProperty.Register(
        nameof(Source),
        typeof(BitmapSource),
        typeof(ZoomableImageViewer),
        new PropertyMetadata(null));

    public static readonly DependencyProperty HeatmapSourceProperty = DependencyProperty.Register(
        nameof(HeatmapSource),
        typeof(BitmapSource),
        typeof(ZoomableImageViewer),
        new PropertyMetadata(null));

    public static readonly DependencyProperty AnnotationSourceProperty = DependencyProperty.Register(
        nameof(AnnotationSource),
        typeof(BitmapSource),
        typeof(ZoomableImageViewer),
        new PropertyMetadata(null));

    public static readonly DependencyProperty HeatmapOpacityProperty = DependencyProperty.Register(
        nameof(HeatmapOpacity),
        typeof(double),
        typeof(ZoomableImageViewer),
        new PropertyMetadata(0.42));

    public static readonly DependencyProperty ZoomProperty = DependencyProperty.Register(
        nameof(Zoom),
        typeof(double),
        typeof(ZoomableImageViewer),
        new FrameworkPropertyMetadata(1.0, FrameworkPropertyMetadataOptions.BindsTwoWayByDefault));

    public static readonly DependencyProperty SelectedPointProperty = DependencyProperty.Register(
        nameof(SelectedPoint),
        typeof(Point),
        typeof(ZoomableImageViewer),
        new PropertyMetadata(new Point(double.NaN, double.NaN), OnSelectedPointChanged));

    private Point? lastPanPoint;

    public ZoomableImageViewer() {
        InitializeComponent();
    }

    public BitmapSource? Source {
        get => (BitmapSource?)GetValue(SourceProperty);
        set => SetValue(SourceProperty, value);
    }

    public BitmapSource? HeatmapSource {
        get => (BitmapSource?)GetValue(HeatmapSourceProperty);
        set => SetValue(HeatmapSourceProperty, value);
    }

    public BitmapSource? AnnotationSource {
        get => (BitmapSource?)GetValue(AnnotationSourceProperty);
        set => SetValue(AnnotationSourceProperty, value);
    }

    public double HeatmapOpacity {
        get => (double)GetValue(HeatmapOpacityProperty);
        set => SetValue(HeatmapOpacityProperty, Math.Clamp(value, 0.0, 0.9));
    }

    public double Zoom {
        get => (double)GetValue(ZoomProperty);
        set => SetValue(ZoomProperty, Math.Clamp(value, 0.1, 8.0));
    }

    public Point SelectedPoint {
        get => (Point)GetValue(SelectedPointProperty);
        set => SetValue(SelectedPointProperty, value);
    }

    private static void OnSelectedPointChanged(DependencyObject dependencyObject, DependencyPropertyChangedEventArgs args) {
        if (dependencyObject is ZoomableImageViewer viewer) {
            viewer.CenterSelectedPoint();
        }
    }

    private void OnPreviewMouseWheel(object sender, MouseWheelEventArgs e) {
        if (Source is null) {
            return;
        }

        var oldZoom = Zoom;
        var newZoom = Math.Clamp(oldZoom * (e.Delta > 0 ? 1.18 : 1.0 / 1.18), 0.1, 8.0);
        if (Math.Abs(newZoom - oldZoom) < 0.001) {
            return;
        }

        var pointer = e.GetPosition(ImageSurface);
        var viewportX = pointer.X * oldZoom - Scroller.HorizontalOffset;
        var viewportY = pointer.Y * oldZoom - Scroller.VerticalOffset;
        Zoom = newZoom;

        Dispatcher.BeginInvoke(() => {
            Scroller.ScrollToHorizontalOffset(pointer.X * newZoom - viewportX);
            Scroller.ScrollToVerticalOffset(pointer.Y * newZoom - viewportY);
        }, DispatcherPriority.Loaded);

        e.Handled = true;
    }

    private void OnImageMouseLeftButtonDown(object sender, MouseButtonEventArgs e) {
        lastPanPoint = e.GetPosition(this);
        Cursor = Cursors.SizeAll;
        e.Handled = true;
    }

    private void OnImageMouseMove(object sender, MouseEventArgs e) {
        if (lastPanPoint is null || e.LeftButton != MouseButtonState.Pressed) {
            return;
        }

        var point = e.GetPosition(this);
        var delta = point - lastPanPoint.Value;
        lastPanPoint = point;
        Scroller.ScrollToHorizontalOffset(Scroller.HorizontalOffset - delta.X);
        Scroller.ScrollToVerticalOffset(Scroller.VerticalOffset - delta.Y);
        e.Handled = true;
    }

    private void OnImageMouseLeftButtonUp(object sender, MouseButtonEventArgs e) {
        EndPan();
        e.Handled = true;
    }

    private void OnImageMouseLeave(object sender, MouseEventArgs e) {
        if (e.LeftButton != MouseButtonState.Pressed) {
            EndPan();
        }
    }

    private void EndPan() {
        lastPanPoint = null;
        Cursor = null;
    }

    private void CenterSelectedPoint() {
        if (!double.IsFinite(SelectedPoint.X) || !double.IsFinite(SelectedPoint.Y)) {
            return;
        }

        Dispatcher.BeginInvoke(() => {
            Scroller.ScrollToHorizontalOffset(SelectedPoint.X * Zoom - Scroller.ViewportWidth / 2.0);
            Scroller.ScrollToVerticalOffset(SelectedPoint.Y * Zoom - Scroller.ViewportHeight / 2.0);
        }, DispatcherPriority.Loaded);
    }
}
