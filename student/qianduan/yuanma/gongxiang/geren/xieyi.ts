import { z } from "zod";
export const avatarSchema = z.enum(["ye", "shan", "hai", "xing"]);
export const profileSchema = z.object({
  id: z.string(),
  name: z.string().trim().min(1).max(20),
  email: z.string().default(""),
  phone: z.string().optional(),
  role: z.enum(["student", "teacher"]),
  avatar: avatarSchema,
});
export const preferencesSchema = z.object({
  narrationRate: z.union([
    z.literal(0.75),
    z.literal(1),
    z.literal(1.25),
    z.literal(1.5),
  ]),
  textSize: z.enum(["standard", "comfortable", "large"]),
  reduceMotion: z.boolean(),
});
export type Profile = z.infer<typeof profileSchema>;
export type Preferences = z.infer<typeof preferencesSchema>;
export type AvatarKind = z.infer<typeof avatarSchema>;
export const defaultPreferences: Preferences = {
  narrationRate: 1,
  textSize: "standard",
  reduceMotion: false,
};
