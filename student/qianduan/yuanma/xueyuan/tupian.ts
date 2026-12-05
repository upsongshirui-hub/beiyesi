import placeholder from "./tupian/portrait-placeholder.svg";
import { academyAssetUrl, type Scholar } from "./shuju";

export const portraits: Record<string, string> = { smith: placeholder, keynes: placeholder, coase: placeholder, woodford: placeholder };

export function portraitSource(person: Pick<Scholar, "portrait" | "portrait_asset_id">) {
  return person.portrait_asset_id ? academyAssetUrl(person.portrait_asset_id) : portraits[person.portrait ?? ""];
}
