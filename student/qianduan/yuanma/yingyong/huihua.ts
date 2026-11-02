import type { Environment, User } from "@/gongxiang/jiekou/shenfen";
import { createContext, useContext } from "react";
export const SessionContext = createContext<{
  user: User | null;
  environment: Environment;
  refresh: () => Promise<unknown>;
}>({
  user: null,
  environment: {
    browserNarration: false,
    codeExecution: false,
    registration: false,
  },
  refresh: async () => {},
});
export const useSession = () => useContext(SessionContext);
