import { ColumnPreview } from "../types/workspace";

const ID_EXACT_TOKENS = new Set(["id", "uuid", "guid", "key", "index"]);
const ID_COMPOSITE_NAMES = new Set([
  "row_id",
  "player_id",
  "user_id",
  "match_id",
  "transaction_id",
  "customer_id",
  "session_id",
]);
const ENTITY_TOKENS = new Set(["player", "user", "customer", "school", "team", "match", "session", "season", "account", "member"]);

export function analyzeColumn(name: string, values: string[]): ColumnPreview {
  const distinctValues = new Set(values).size;
  const sampleUniqueRatio = distinctValues / Math.max(1, values.length);
  const sampleDistinctCount = distinctValues;
  
  let inferredType: ColumnPreview["inferredType"] = "unknown";
  
  // Basic inference
  const numericCount = values.filter(v => !isNaN(Number(v)) && v.trim() !== "").length;
  if (numericCount > values.length * 0.8) {
    inferredType = "numeric";
  } else if (values.every(v => v.toLowerCase() === "true" || v.toLowerCase() === "false" || v === "1" || v === "0" || v.toLowerCase() === "yes" || v.toLowerCase() === "no")) {
    inferredType = "boolean";
  } else if (values.some(v => !isNaN(Date.parse(v)))) {
    inferredType = "datetime";
  } else if (distinctValues < values.length * 0.2) {
    inferredType = "categorical";
  } else {
    inferredType = "text";
  }

  const badges: ColumnPreview["badges"] = [];
  const lowerName = name.toLowerCase();
  const nameTokens = lowerName.match(/[a-z0-9]+/g) ?? [];
  const normalizedName = nameTokens.join("_");
  const numericValues = values.filter((v) => v.trim() !== "" && !Number.isNaN(Number(v))).map((v) => Number(v));
  const numericCoverage = numericValues.length / Math.max(1, values.length);
  const integerLike = numericCoverage >= 0.95 && numericValues.every((value) => Number.isInteger(value));
  const monotonic = isMonotonic(numericValues) && numericCoverage >= 0.95;
  const nameLooksLikeId = nameTokens.some((token) => ID_EXACT_TOKENS.has(token)) || ID_COMPOSITE_NAMES.has(normalizedName);
  const entityLike = nameTokens.some((token) => ENTITY_TOKENS.has(token));
  const shouldMarkIdLike =
    (nameLooksLikeId && (integerLike || monotonic || sampleUniqueRatio >= 0.2)) ||
    (integerLike && sampleUniqueRatio >= 0.98 && monotonic) ||
    (entityLike && integerLike && sampleUniqueRatio >= 0.95);

  if (shouldMarkIdLike) {
    badges.push("id-like");
    badges.push("avoid");
  }

  if (inferredType === "categorical" && sampleUniqueRatio > 0.5) {
    badges.push("high-cardinality");
  }

  if (
    sampleUniqueRatio > 0.98 &&
    !badges.includes("id-like") &&
    (inferredType === "text" || inferredType === "categorical")
  ) {
    badges.push("suspicious");
  }

  if (lowerName.includes("date") || lowerName.includes("time") || inferredType === "datetime") {
    badges.push("time-like");
  }

  const recommendationKeywords = [
    "drafted",
    "churned",
    "approved",
    "defaulted",
    "clicked",
    "fraud",
    "target",
    "label",
    "result",
    "status",
    "gender",
    "class",
    "outcome",
  ];
  if (recommendationKeywords.some((kw) => lowerName.includes(kw)) || inferredType === "boolean") {
    badges.push("recommended");
  }

  return {
    name,
    inferredType,
    badges,
    sampleUniqueRatio,
    sampleDistinctCount,
  };
}

function isMonotonic(values: number[]) {
  if (values.length < 5) return false;
  let nonDecreasing = true;
  let nonIncreasing = true;
  for (let index = 1; index < values.length; index += 1) {
    if (values[index] < values[index - 1]) nonDecreasing = false;
    if (values[index] > values[index - 1]) nonIncreasing = false;
  }
  return nonDecreasing || nonIncreasing;
}

export function parseCsvLine(line: string) {
  const values: string[] = [];
  let current = "";
  let inQuotes = false;

  for (let index = 0; index < line.length; index += 1) {
    const char = line[index];
    if (char === '"') {
      if (inQuotes && line[index + 1] === '"') {
        current += '"';
        index += 1;
      } else {
        inQuotes = !inQuotes;
      }
      continue;
    }
    if (char === "," && !inQuotes) {
      values.push(current.trim());
      current = "";
      continue;
    }
    current += char;
  }

  values.push(current.trim());
  return values;
}

export function pickDefaultTargetColumn(
  columns: string[],
  previews: Record<string, ColumnPreview>
): string {
  if (!columns.length) return "";

  const recommended = columns.find((col) => previews[col]?.badges.includes("recommended"));
  if (recommended) return recommended;

  const nonId = columns.filter((col) => !previews[col]?.badges.includes("id-like"));
  if (nonId.length) return nonId[nonId.length - 1];

  return columns[columns.length - 1];
}
