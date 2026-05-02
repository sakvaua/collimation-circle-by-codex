namespace CollimationAssistant.Core.Field;

public sealed record EccentricityMap(
    int Columns,
    int Rows,
    double CellWidth,
    double CellHeight,
    double SmoothingRadius,
    IReadOnlyList<EccentricityMapCell> Cells);
