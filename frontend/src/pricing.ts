// Model prices: input_cost and output_cost in USD per 1 million tokens (null = unknown).
import { MODEL_TYPES, type ModelInfo, type ModelType } from './api.ts'

/** All prices are known and zero. */
export function isFree(model: ModelInfo): boolean {
  return model.input_cost === 0 && model.output_cost === 0 && model.text_reason_output_cost === 0
}

/** One price per 1M tokens, e.g. "$0.15"; "—" if unknown. */
export function formatPrice(cost: number | null): string {
  if (cost === null) return '—'
  return `$${cost.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 6 })}`
}

/** The prices in one line, e.g. "$0.15 in / $0.60 out per 1M tokens"; reasoning only if it has a price. */
export function formatCosts(model: ModelInfo): string {
  if (model.input_cost === null && model.output_cost === null && !model.text_reason_output_cost) return 'price unknown'
  if (isFree(model)) return 'free'
  const reasoning = model.text_reason_output_cost > 0 ? ` / ${formatPrice(model.text_reason_output_cost)} reasoning` : ''
  return `${formatPrice(model.input_cost)} in / ${formatPrice(model.output_cost)} out${reasoning} per 1M tokens`
}

export interface ModelGroup {
  type: ModelType
  models: ModelInfo[]
}

// Unknown prices sort after known ones.
function compareCost(a: number | null, b: number | null): number {
  if (a === null || b === null) return (a === null ? 1 : 0) - (b === null ? 1 : 0)
  return a - b
}

/**
 * Models grouped by type, cheapest first within each group: by input cost, then output cost.
 * A model with several types is in each of their groups.
 */
export function groupCheapestFirst(models: ModelInfo[]): ModelGroup[] {
  return MODEL_TYPES.map((type) => ({
    type,
    models: models
      .filter((model) => model.model_types.includes(type))
      .sort(
        (a, b) =>
          compareCost(a.input_cost, b.input_cost) ||
          compareCost(a.output_cost, b.output_cost) ||
          a.model_name.localeCompare(b.model_name),
      ),
  })).filter((group) => group.models.length > 0)
}
