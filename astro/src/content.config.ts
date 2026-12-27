import { defineCollection, z } from 'astro:content';
import { glob } from 'astro/loaders';

const portfolio = defineCollection({
  loader: glob({ pattern: "**/*.{md,markdown}", base: "./src/content/portfolio" }),
  schema: z.object({
    name: z.string(),
    category: z.array(z.enum(['AI Lab', 'AI', 'Architecture', 'Community', 'Public speaking'])),
    cover: z.string(),
    link: z.string().url(),
    order: z.number().optional(),
    featured: z.boolean().optional(),
    hidden: z.boolean().optional(),
  }),
});

export const collections = { portfolio };
