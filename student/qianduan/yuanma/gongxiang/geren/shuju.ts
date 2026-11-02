import { useQuery } from "@tanstack/react-query";
import { api } from "../jiekou/qingqiu";
import { preferencesSchema, profileSchema } from "./xieyi";
export function useProfile(userId?: string) {
  return useQuery({
    queryKey: ["profile", userId],
    queryFn: async ({ signal }) =>
      profileSchema.parse(await api<unknown>("/me/profile", { signal })),
    enabled: !!userId,
  });
}
export function usePreferences(userId?: string) {
  return useQuery({
    queryKey: ["preferences", userId],
    queryFn: async ({ signal }) =>
      preferencesSchema.parse(
        await api<unknown>("/me/preferences", { signal }),
      ),
    enabled: !!userId,
    staleTime: 30_000,
    retry: 1,
  });
}
