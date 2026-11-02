export type User = {
  id: string;
  name: string;
  role: "student" | "teacher" | "admin";
  email: string;
  loginName?: string;
  memberId?: string;
  tenantId?: string;
  portalPath?: string;
  phone?: string;
  studentNumber?: string;
  avatar?: "ye" | "shan" | "hai" | "xing";
};

/** The canonical identity returned by the shared backend. */
export type PlatformIdentity = {
  user_id: string;
  member_id: string;
  tenant_id: string;
  display_name: string;
  role: "student" | "teacher" | "admin";
  login_name: string;
  phone?: string | null;
  student_number?: string | null;
  portal_path: string;
  csrf_token: string;
};

export type Environment = {
  browserNarration: boolean;
  codeExecution: boolean;
  registration: boolean;
};
