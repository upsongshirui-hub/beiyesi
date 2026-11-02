import { createContext, useContext, type ReactNode } from "react";

type TutorConfiguration = { accountScope: string };
const TutorContext = createContext<TutorConfiguration>({ accountScope: JSON.stringify([null, null]) });

export function TutorProvider({ value, children }: { value: TutorConfiguration; children: ReactNode }) {
  return <TutorContext.Provider value={value}>{children}</TutorContext.Provider>;
}

export function useTutorConfiguration() {
  return useContext(TutorContext);
}
