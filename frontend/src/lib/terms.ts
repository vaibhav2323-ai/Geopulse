/** Interface labels (plain language) with the scientific term kept for tooltips / Advanced details. */
export const TERMS = {
  roi: { label: "Selected Area", tech: "Region of interest (ROI)" },
  observations: { label: "Satellite Images Available", tech: "Observations found (unique catalogue items after de-duplication)" },
  acquisition: { label: "Image Capture Date", tech: "Acquisition date (UTC)" },
  cloud: { label: "Cloud Coverage", tech: "Scene cloud cover (eo:cloud_cover, % of the whole tile)" },
  resolution: { label: "Image Resolution", tech: "Native ground sample distance" },
  compare: { label: "Compare Dates", tech: "Temporal comparison" },
  affected: { label: "Area That Changed", tech: "Area affected (|Δ index| ≥ threshold)" },
  ndvi: { label: "Vegetation Health (NDVI)", tech: "Normalized Difference Vegetation Index (NIR − Red) / (NIR + Red)" },
  ndwi: { label: "Water Index (NDWI)", tech: "Normalized Difference Water Index, McFeeters (Green − NIR) / (Green + NIR)" },
  mndwi: { label: "Modified Water Index (MNDWI)", tech: "Modified NDWI (Green − SWIR1) / (Green + SWIR1)" },
  ndbi: { label: "Built-up Index (NDBI)", tech: "Normalized Difference Built-up Index (SWIR1 − NIR) / (SWIR1 + NIR)" },
  threshold: { label: "Significant change level", tech: "Change threshold on |Δ index|" },
  moderate: { label: "Moderate change level", tech: "Moderate class: moderate ≤ |Δ| < threshold" },
  coverage: { label: "Area covered", tech: "ROI coverage of the image footprint (%)" },
} as const;

export function indexLabel(key: string): string {
  return (TERMS as Record<string, { label: string }>)[key]?.label ?? key.toUpperCase();
}
