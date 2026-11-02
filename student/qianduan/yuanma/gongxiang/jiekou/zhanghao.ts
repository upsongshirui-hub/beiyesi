import { z } from "zod";

export const passwordHint = "至少 8 位，必须包含英文字母和数字，最多 128 位。";
export const passwordSchema = z
  .string()
  .min(8, passwordHint)
  .max(128, passwordHint)
  .regex(/[A-Za-z]/, passwordHint)
  .regex(/[0-9]/, passwordHint);
export const phoneSchema = z
  .string()
  .trim()
  .regex(/^(?:\+86)?1[3-9]\d{9}$/, "请输入有效的中国大陆手机号。")
  .transform((phone) => (phone.startsWith("+86") ? phone : "+86" + phone));
export const emailSchema = z
  .email("请输入有效的邮箱地址。")
  .transform((email) => email.toLowerCase());
