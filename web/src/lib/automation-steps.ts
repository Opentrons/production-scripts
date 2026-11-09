export const STEPS = ["robots", "run", "when", "parameters", "review"] as const;
export type Step = (typeof STEPS)[number];

export function isStep(value: unknown): value is Step {
  return STEPS.includes(value as Step);
}
