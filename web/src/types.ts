export interface User {
  id: number;
  email: string;
  name: string;
  role: "student" | "teacher" | "admin";
  reg_no: string | null;
  /** Teacher employee ID (100xxx); null for students. */
  emp_id: string | null;
}

export interface DemoAccount {
  email: string;
  role: "teacher" | "student";
  label: string;
}

export interface PublicConfig {
  google_client_id: string;
  dev_auth: boolean;
  allowed_domain: string;
  step_seconds: number;
  valid_steps: number;
  late_after_minutes: number;
  demo_accounts: DemoAccount[];
}

export interface AccountLists {
  teachers: User[];
  students: User[];
}

export interface Course {
  id: number;
  code: string;
  title: string;
  teacher_id: number;
  enrolled: number;
}

export interface SessionSummary {
  id: string;
  course_id: number;
  course_code: string;
  course_title: string;
  status: "live" | "ended";
  started_at: string | null;
  ended_at: string | null;
  late_after_minutes: number;
  enrolled: number;
  /** True when `enrolled` is the uploaded slot list rather than the course. */
  slot_roster: boolean;
  present: number;
  late: number;
  marked: number;
  flagged: number;
}

export interface StudentImport {
  added: number;
  already_known: number;
  enrolled: number;
  total_on_roster: number;
  invalid: string[];
  conflicts: string[];
}

export interface AttendanceRow {
  id: number;
  reg_no: string;
  name: string;
  email: string;
  status: "present" | "late";
  method: "qr" | "manual";
  marked_at: string;
  flagged: boolean;
}

export interface SessionDetail extends SessionSummary {
  attendance: AttendanceRow[];
}

export interface QrPayload {
  token: string;
  /** Deep link the QR encodes so a phone camera app can open it directly. */
  scan_url: string;
  step: number;
  step_seconds: number;
  expires_in_ms: number;
  valid_steps: number;
  server_time: string;
  session_id: string;
}

export interface ScanResult {
  status: "present" | "late" | "already_marked";
  reg_no: string;
  session_id: string;
  marked_at: string | null;
  late_after_minutes: number;
  flagged: boolean;
}

export interface CourseAttendance {
  course_id: number;
  code: string;
  title: string;
  total_sessions: number;
  attended: number;
  percentage: number | null;
}

export interface MyAttendance {
  reg_no: string | null;
  courses: CourseAttendance[];
  recent: {
    session_id: string;
    course_code: string;
    course_title: string;
    status: "present" | "late";
    method: string;
    marked_at: string;
  }[];
}

export interface LivePayload {
  status: "live" | "ended";
  enrolled: number;
  present: number;
  late: number;
  marked: number;
  flagged: number;
  attendance: AttendanceRow[];
}
