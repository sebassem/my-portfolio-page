import { defineCollection, z } from 'astro:content';
import { glob } from 'astro/loaders';

const portfolio = defineCollection({
  loader: glob({ pattern: "**/*.{md,markdown}", base: "./src/content/portfolio" }),
  schema: z.object({
    name: z.string(),
    category: z.array(z.enum(['The Garage', 'AI', 'Architecture', 'Community', 'Public speaking'])),
    cover: z.string(),
    link: z.string().url(),
    order: z.number().optional(),
    featured: z.boolean().optional(),
    hidden: z.boolean().optional(),
    labBadge: z.string().optional(),
    labLive: z.boolean().optional(),
    labType: z.string().optional(),
    labSummary: z.string().optional(),
    labTags: z.array(z.string()).optional(),
    labCta: z.string().optional(),
    labCommand: z.string().optional(),
  }),
});

export const collections = { portfolio };
