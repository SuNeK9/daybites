export const providerNames = {
  paratera: "并行智算云 Paratera",
  openai: "OpenAI",
  deepseek: "DeepSeek",
} as const;

export type ModelProvider = keyof typeof providerNames;

export type SiteModelInfo = {
  source: "none" | "environment" | "saved";
  model: string;
  invalidEnvironment?: boolean;
} & ({ enabled: true; provider: ModelProvider } | { enabled: false; provider: null });
